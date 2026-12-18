"""Background work: sending queued email, expiry reminders and clean-up.

run.py starts one worker thread per server process (there is exactly one process).
"""
import threading
import time
from datetime import timedelta

from . import mailer
from .db import connect
from .utils import iso, now_iso, pk_date, utcnow

MAIL_SECONDS = 15            # longest wait before a retry that has become due is noticed
HOUSEKEEPING_SECONDS = 3600


def send_expiry_reminders(app, db):
    """Email each seller once, three days before a listing expires (FR-39)."""
    now = utcnow()
    rows = db.execute(
        """SELECT l.id, l.title, l.expires_at, u.email, u.name, u.status, u.is_demo
           FROM listings l JOIN users u ON u.id = l.seller_id
           WHERE l.status = 'active' AND l.expiry_reminder_at IS NULL AND u.status = 'active' AND u.is_demo = 0
             AND l.expires_at > ? AND l.expires_at <= ?""",
        (iso(now), iso(now + timedelta(days=app.config["EXPIRY_REMINDER_DAYS"])))).fetchall()
    for r in rows:
        # The mark and the email are saved together, so there is exactly one reminder.
        db.execute("UPDATE listings SET expiry_reminder_at = ? WHERE id = ?", (iso(now), r["id"]))
        page = mailer.link("profile.html#listings")
        mailer.queue(db, r, "Your listing expires soon", [
            f"Hi {r['name']},",
            f"Your listing \"{r['title']}\" expires on {pk_date(r['expires_at'])}. After that, buyers no longer see it.",
            f"If it's still for sale, renew it in My Listings: it stays up for another {app.config['LISTING_DAYS']} "
            "days. If it's gone, please mark it as sold.",
            page])
        db.commit()
    return len(rows)


def housekeeping(app, db):
    send_expiry_reminders(app, db)
    day_ago = iso(utcnow() - timedelta(days=1))
    db.execute("DELETE FROM pending_registrations WHERE created_at <= ?", (day_ago,))
    db.execute("DELETE FROM password_resets WHERE expires_at <= ?", (day_ago,))
    db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now_iso(),))
    # Audit events are kept for 12 months (NFR-11); a trigger refuses anything newer.
    db.execute("DELETE FROM audit_events WHERE created_at <= strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '-12 months')")
    db.commit()


def _loop(app):
    next_housekeeping = 0
    while True:
        mailer.wake.clear()
        try:
            with app.app_context():
                db = connect(app.config["DB_PATH"])
                try:
                    if time.monotonic() >= next_housekeeping:
                        next_housekeeping = time.monotonic() + HOUSEKEEPING_SECONDS
                        housekeeping(app, db)
                    mailer.deliver(app, db)
                finally:
                    db.close()
        except Exception:  # one bad run must not end the worker
            app.logger.exception("Background worker error")
        mailer.wake.wait(MAIL_SECONDS)


def start(app):
    threading.Thread(target=_loop, args=(app,), name="giki-worker", daemon=True).start()
