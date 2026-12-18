"""Email delivery, expiry reminders, message notices and the database upgrade."""
import os
import socketserver
import sqlite3
import threading
from datetime import timedelta
from email import message_from_string

import pytest
from conftest import ADMIN_PASSWORD, ASAAD, USMAN, Client, listing_form, png_bytes, sql, user_id, with_images
from werkzeug.security import generate_password_hash

from backend import create_app, jobs, mailer
from backend import db as dbmod
from backend.utils import iso, utcnow


class FakeSMTP(socketserver.StreamRequestHandler):
    """Just enough SMTP for smtplib; server.refuse makes it reject recipients."""

    def handle(self):
        def say(line):
            self.wfile.write(line.encode() + b"\r\n")
        say("220 test")
        while line := self.rfile.readline().decode().strip():
            verb = line.split(" ")[0].upper()
            if verb == "DATA":
                say("354 go")
                data = b""
                while not data.endswith(b"\r\n.\r\n"):
                    data += self.rfile.readline()
                self.server.mail.append(message_from_string(data[:-5].decode()))
                say("250 ok")
            elif verb == "RCPT" and self.server.refuse:
                say("451 later")
            elif verb == "QUIT":
                say("221 bye")
                return
            else:
                say("250 ok")


@pytest.fixture
def smtp(app):
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), FakeSMTP) as server:
        server.mail, server.refuse = [], False
        threading.Thread(target=server.serve_forever, daemon=True).start()
        app.config.update(SMTP_HOST="127.0.0.1", SMTP_PORT=server.server_address[1], SMTP_SECURITY="none",
                          MAIL_FROM="market@example.com", PUBLIC_URL="https://market.example.com")
        yield server
        server.shutdown()


def text(message):
    return message.get_payload(decode=True).decode()


def run(app, fn):
    with app.app_context():
        db = dbmod.connect(app.config["DB_PATH"])
        try:
            return fn(app, db)
        finally:
            db.close()


def outbox(app):
    return sql(app, "SELECT recipient, subject, body FROM outbox ORDER BY id")


def real_accounts(app):
    """Treat the seeded people as real ones: demo accounts never get email."""
    sql(app, "UPDATE users SET is_demo = 0")


def test_verification_code_is_emailed(app, client, smtp):
    r = client.post("/api/auth/register", {
        "name": "New Student", "email": "new.student@giki.edu.pk", "dept": "EE", "year": 2, "password": "secret123",
        "accept_terms": True}).get_json()
    assert r["email_sent"] is True
    assert run(app, mailer.deliver) == 1
    assert r["dev_code"] in text(smtp.mail[0]) and smtp.mail[0]["To"] == "new.student@giki.edu.pk"
    assert outbox(app) == [] and run(app, mailer.deliver) == 0


def test_failed_email_is_retried(app, client, smtp):
    real_accounts(app)
    client.post("/api/auth/forgot", {"email": ASAAD})
    smtp.refuse = True
    assert run(app, mailer.deliver) == 0
    assert sql(app, "SELECT attempts FROM outbox") == [(1,)]
    smtp.refuse = False
    assert run(app, mailer.deliver) == 0  # not due yet
    sql(app, "UPDATE outbox SET next_attempt_at = '2020-01-01T00:00:00Z'")
    assert run(app, mailer.deliver) == 1
    assert "Your password reset code is " in text(smtp.mail[0]) and "15 minutes" in text(smtp.mail[0])


def test_expired_email_is_dropped(app, client, smtp):
    real_accounts(app)
    client.post("/api/auth/forgot", {"email": ASAAD})
    sql(app, "UPDATE outbox SET expires_at = '2020-01-01T00:00:00Z'")
    assert run(app, mailer.deliver) == 0 and outbox(app) == [] and smtp.mail == []


def test_expiry_reminder_is_sent_exactly_once(app, login_as):
    c = login_as(ASAAD)
    lid = c.post("/api/listings", data=with_images(listing_form(), png_bytes())).get_json()["listing"]["id"]
    real_accounts(app)

    def reminders_when_expiring_in(**delta):
        sql(app, "UPDATE listings SET expires_at = ? WHERE id = ?", (iso(utcnow() + timedelta(**delta)), lid))
        run(app, jobs.send_expiry_reminders)
        return [m for m in outbox(app) if "Test Headphones" in m[2]]

    assert reminders_when_expiring_in(days=3, minutes=5) == []
    first = reminders_when_expiring_in(days=2, hours=23)
    assert len(first) == 1 and first[0][0] == ASAAD and first[0][1] == "Your listing expires soon"
    assert len(reminders_when_expiring_in(days=1)) == 1
    # a renewed listing gets its own reminder next time
    reminders_when_expiring_in(days=-1)
    assert c.post(f"/api/listings/{lid}/renew").status_code == 200
    assert len(reminders_when_expiring_in(days=2)) == 2


def test_message_email_only_when_offline(app, login_as):
    real_accounts(app)
    asaad = login_as(ASAAD)
    cid = [x for x in asaad.get("/api/conversations").get_json()["conversations"]
           if x["other"]["id"] == user_id(app, USMAN)][0]["id"]
    usman = login_as(USMAN)
    usman.get(f"/api/conversations/{cid}")
    asaad.post(f"/api/conversations/{cid}/messages", {"body": "secret text one"})
    assert outbox(app) == []  # online
    usman.get(f"/api/conversations/{cid}")
    sql(app, "UPDATE sessions SET last_seen_at = '2020-01-01T00:00:00Z' WHERE user_id = ?", (user_id(app, USMAN),))
    asaad.post(f"/api/conversations/{cid}/messages", {"body": "secret text two"})
    asaad.post(f"/api/conversations/{cid}/messages", {"body": "secret text three"})
    mails = outbox(app)
    assert len(mails) == 1 and mails[0][0] == USMAN  # one, however many messages are waiting
    assert "secret" not in str(mails) and f"messages.html?c={cid}" in mails[0][2]


def test_demo_accounts_get_no_email(app, client):
    client.post("/api/auth/forgot", {"email": ASAAD})
    assert outbox(app) == []


def test_mail_settings_are_checked_at_start(tmp_path):
    base = {"DB_PATH": str(tmp_path / "x.db"), "UPLOAD_DIR": str(tmp_path / "up"), "SMTP_HOST": "mail.example.com"}
    with pytest.raises(RuntimeError, match="GIKI_PUBLIC_URL"):
        create_app(dict(base, PUBLIC_URL="", MAIL_FROM="a@example.com"))
    with pytest.raises(RuntimeError, match="GIKI_MAIL_FROM"):
        create_app(dict(base, PUBLIC_URL="http://x.example", MAIL_FROM="", SMTP_USER=""))


# ------------------------------------------------------------ upgrade of a version 1 database

@pytest.fixture
def v1(tmp_path):
    """A database as the first release left it (schema_v1.sql is that release's schema)."""
    path = str(tmp_path / "live.db")
    db = sqlite3.connect(path)
    with open(os.path.join(os.path.dirname(__file__), "schema_v1.sql"), encoding="utf-8") as fh:
        db.executescript(fh.read())
    pw, now, later = generate_password_hash(ADMIN_PASSWORD), iso(utcnow()), iso(utcnow() + timedelta(days=9))
    for uid, email, name, role in ((1, ASAAD, "Asaad Arfan", "user"), (2, "real@giki.edu.pk", "Real Student", "user"),
                                   (9, "admin@giki.edu.pk", "Admin", "admin")):
        db.execute("INSERT INTO users (id, email, name, dept, year, password_hash, role, created_at) "
                   "VALUES (?,?,?,'CS',3,?,?,?)", (uid, email, name, pw, role, now))
    for lid, status, category in ((1, "active", "Electronics"), (2, "sold", "Books"), (3, "removed", "Other")):
        db.execute("""INSERT INTO listings (id, seller_id, title, description, price, category, condition, icon, spots,
                      status, duration_days, created_at, updated_at, expires_at)
                      VALUES (?,2,?,'d',100,?,'Good','x','["Cafe"]',?,30,?,?,?)""",
                   (lid, f"Item {lid}", category, status, now, now, later))
        db.execute("INSERT INTO listing_images (listing_id, url, position) VALUES (?,?,0)", (lid, f"/images/{lid}.jpg"))
    db.execute("INSERT INTO conversations (id, listing_id, listing_title, listing_icon, buyer_id, seller_id, "
               "created_at, last_message_at) VALUES (5,1,'Item 1','x',1,2,?,?)", (now, now))
    db.execute("INSERT INTO messages (conversation_id, sender_id, kind, body, created_at) VALUES (5,1,'text','hi',?)",
               (now,))
    for rid, lid, status in ((1, 1, "open"), (2, 3, "resolved"), (3, 2, "dismissed")):
        db.execute("INSERT INTO reports (id, listing_id, reporter_id, reason, details, status, created_at) "
                   "VALUES (?,?,1,'Other','',?,?)", (rid, lid, status, now))
    db.execute("INSERT INTO saved_listings (user_id, listing_id, created_at) VALUES (1,1,?)", (now,))
    db.commit()
    db.close()
    return path


def test_upgrade_keeps_every_row(v1, tmp_path):
    before = sqlite3.connect(v1)
    tables = [t for t, in before.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
              if not t.startswith("sqlite_") and t != "reviews"]  # reviews became ratings in version 3
    counts = {t: before.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}
    before.close()
    config = {"DB_PATH": v1, "UPLOAD_DIR": str(tmp_path / "up"), "TESTING": True}
    app = create_app(config)
    assert counts == {t: sql(app, f"SELECT COUNT(*) FROM {t}")[0][0] for t in tables}
    assert sql(app, "SELECT id, listing_title, subject_user_id, status FROM reports ORDER BY id") == [
        (1, "Item 1", 2, "open"), (2, "Item 3", 2, "upheld"), (3, "Item 2", 2, "dismissed")]
    assert sql(app, "SELECT email FROM users WHERE is_demo = 1") == [(ASAAD,)]
    assert sql(app, "PRAGMA foreign_key_check") == [] and sql(app, "PRAGMA integrity_check") == [("ok",)]
    assert sql(app, "PRAGMA user_version") == [(3,)]
    # the copy of the old data is there
    old = sqlite3.connect(v1 + ".before-v3")
    assert old.execute("SELECT COUNT(*) FROM users").fetchone() == (3,)
    old.close()
    # a second start works, and the structure is the same as that of a brand-new database
    app = create_app(config)
    fresh = create_app(dict(config, DB_PATH=str(tmp_path / "fresh.db")))
    for table, in sql(fresh, "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"):
        columns = [{c[1:] for c in sql(a, f"PRAGMA table_info({table})")} for a in (app, fresh)]
        assert columns[0] == columns[1], table
        keys = [{c[2:] for c in sql(a, f"PRAGMA foreign_key_list({table})")} for a in (app, fresh)]
        assert keys[0] == keys[1], table
    extras = "SELECT name FROM sqlite_master WHERE type IN ('index', 'trigger') AND name NOT LIKE 'sqlite_%' ORDER BY 1"
    assert sql(app, extras) == sql(fresh, extras)
    # and it works
    admin = Client(app)
    admin.login("admin@giki.edu.pk", ADMIN_PASSWORD)
    assert admin.post("/api/admin/listings/3/restore").get_json()["status"] == "active"
    assert len(admin.get("/api/admin/reports?status=all").get_json()["reports"]) == 3
    student = Client(app)
    student.login("real@giki.edu.pk", ADMIN_PASSWORD)
    assert student.post("/api/listings/1/reserve").status_code == 200


def test_failed_upgrade_changes_nothing(v1, tmp_path, monkeypatch):
    original = dbmod._rebuild
    config = {"DB_PATH": v1, "UPLOAD_DIR": str(tmp_path / "up"), "TESTING": True}

    def fail_on_listings(conn, schema, table, select=None):
        if table == "listings":
            raise RuntimeError("boom")
        original(conn, schema, table, select)

    monkeypatch.setattr(dbmod, "_rebuild", fail_on_listings)
    with pytest.raises(RuntimeError, match="boom"):
        create_app(config)
    db = sqlite3.connect(v1)
    assert db.execute("PRAGMA user_version").fetchone() == (0,)
    assert db.execute("SELECT status FROM reports WHERE id = 2").fetchone() == ("resolved",)
    assert db.execute("SELECT 1 FROM sqlite_master WHERE name = 'categories'").fetchone() is None
    db.close()
    monkeypatch.undo()
    create_app(config)  # the next start succeeds
