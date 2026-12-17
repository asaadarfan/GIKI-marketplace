"""Outgoing email.

Routes call queue() inside their transaction; the background worker (jobs.py) sends what is
in the `outbox` table and retries failures. A slow or broken mail server therefore never
delays a request, and an email is only sent if the change it belongs to was saved.

Without GIKI_SMTP_HOST, emails are written to the app log instead of being sent.
"""
import smtplib
import ssl
import threading
from datetime import timedelta
from email.message import EmailMessage

from flask import current_app, g

from .utils import iso, now_iso, utcnow

RETRY_MINUTES = [1, 5, 15, 60, 240]   # wait after each failed attempt; then give up
wake = threading.Event()              # set when there is new mail, so the worker doesn't wait


def check_config(app):
    cfg = app.config
    if not cfg["SMTP_HOST"]:
        return
    if cfg["SMTP_SECURITY"] not in ("starttls", "ssl", "none"):
        raise RuntimeError("GIKI_SMTP_SECURITY must be starttls, ssl or none.")
    if not cfg["PUBLIC_URL"].startswith(("http://", "https://")):
        raise RuntimeError("GIKI_SMTP_HOST is set, so set GIKI_PUBLIC_URL too: the site's address for links in "
                           "emails, e.g. https://market.example.com")
    if not (cfg["MAIL_FROM"] or cfg["SMTP_USER"]):
        raise RuntimeError("GIKI_SMTP_HOST is set, so set GIKI_MAIL_FROM (the sender address).")


def can_send():
    return bool(current_app.config["SMTP_HOST"])


def link(path, fallback_base=""):
    """Absolute link to a page of this site, or "" if the address isn't known."""
    base = current_app.config["PUBLIC_URL"] or fallback_base.rstrip("/")
    return f"{base}/{path}" if base else ""


def queue(db, user, subject, lines, expires_minutes=None):
    """Add an email to the outbox. `user` is a users row, or an address not registered yet.

    Demo accounts are skipped: their made-up addresses may belong to real people.
    """
    if isinstance(user, str):
        recipient = user
    elif user["is_demo"] or user["status"] != "active":
        return
    else:
        recipient = user["email"]
    body = "\n\n".join(line for line in lines if line) + "\n\n-- \nGIKI Marketplace\n"
    now = utcnow()
    db.execute("INSERT INTO outbox (recipient, subject, body, created_at, next_attempt_at, expires_at) "
               "VALUES (?,?,?,?,?,?)",
               (recipient, subject, body, iso(now), iso(now),
                iso(now + timedelta(minutes=expires_minutes)) if expires_minutes else None))
    g.mail_queued = True


def _connect(cfg):
    context = ssl.create_default_context()
    if cfg["SMTP_SECURITY"] == "ssl":
        server = smtplib.SMTP_SSL(cfg["SMTP_HOST"], cfg["SMTP_PORT"], timeout=20, context=context)
    else:
        server = smtplib.SMTP(cfg["SMTP_HOST"], cfg["SMTP_PORT"], timeout=20)
        if cfg["SMTP_SECURITY"] == "starttls":
            server.starttls(context=context)
    if cfg["SMTP_USER"]:
        server.login(cfg["SMTP_USER"], cfg["SMTP_PASSWORD"])
    return server


def _send(cfg, row):
    msg = EmailMessage()
    msg["From"] = f"GIKI Marketplace <{cfg['MAIL_FROM'] or cfg['SMTP_USER']}>"
    msg["To"] = row["recipient"]
    msg["Subject"] = row["subject"]
    msg.set_content(row["body"])
    with _connect(cfg) as server:
        server.send_message(msg)


def deliver(app, db):
    """Send everything that is due. Returns how many emails were sent (or logged)."""
    cfg, done = app.config, 0
    db.execute("DELETE FROM outbox WHERE expires_at <= ?", (now_iso(),))
    db.commit()
    for row in db.execute("SELECT * FROM outbox WHERE next_attempt_at <= ? ORDER BY id LIMIT 50",
                          (now_iso(),)).fetchall():
        if not cfg["SMTP_HOST"]:
            app.logger.warning("EMAIL NOT SENT (no mail server set up) to %s: %s | %s", row["recipient"],
                               row["subject"], " ".join(row["body"].split()))
        else:
            try:
                _send(cfg, row)
            except (OSError, smtplib.SMTPException) as err:
                attempts = row["attempts"] + 1
                # Log the cause only; the body may hold a sign-up code or a reset link.
                app.logger.error("Email %s failed (attempt %s): %s: %s", row["id"], attempts,
                                 type(err).__name__, err)
                if attempts > len(RETRY_MINUTES):
                    db.execute("DELETE FROM outbox WHERE id = ?", (row["id"],))
                else:
                    retry = iso(utcnow() + timedelta(minutes=RETRY_MINUTES[attempts - 1]))
                    db.execute("UPDATE outbox SET attempts = ?, next_attempt_at = ? WHERE id = ?",
                               (attempts, retry, row["id"]))
                db.commit()
                continue
        db.execute("DELETE FROM outbox WHERE id = ?", (row["id"],))
        db.commit()
        done += 1
    return done
