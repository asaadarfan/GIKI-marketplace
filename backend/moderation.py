"""Rules shared by the report endpoints: filing, repeat offenders and completing deletions."""
from datetime import timedelta

from flask import current_app

from . import audit
from .utils import iso, now_iso, utcnow

DELETED_NAME = "Deleted user"


def report_reference(report_id):
    return f"R-{report_id:04d}"


def upheld_reports(db, user_id):
    """Upheld reports against a user within the repeat-offender period (BR-07)."""
    since = iso(utcnow() - timedelta(days=current_app.config["REPEAT_OFFENDER_DAYS"]))
    return db.execute("SELECT COUNT(*) FROM reports WHERE subject_user_id = ? AND status = 'upheld' "
                      "AND resolved_at > ?", (user_id, since)).fetchone()[0]


def is_repeat_offender(db, user_id):
    return upheld_reports(db, user_id) >= current_app.config["REPEAT_OFFENDER_REPORTS"]


def suspend(db, user_id, details=""):
    db.execute("UPDATE users SET status = 'suspended' WHERE id = ?", (user_id,))
    db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))  # kick them out now
    audit.record(db, "user.suspend", "user", user_id, details=details)


def erase_account(db, user_id):
    """Remove a user's personal data and listings, disable the account and anonymise the
    records that stay (FR-29). Returns photo URLs to delete after the commit.

    The users row remains as "Deleted user" so that the other person keeps their chats and
    reports and audit events still point at something.
    """
    email = db.execute("SELECT email FROM users WHERE id = ?", (user_id,)).fetchone()["email"]
    photos = [r["url"] for r in db.execute(
        "SELECT i.url FROM listing_images i JOIN listings l ON l.id = i.listing_id WHERE l.seller_id = ?",
        (user_id,))]
    for sql in (
        "DELETE FROM listings WHERE seller_id = ?",
        "DELETE FROM clear_out_sales WHERE seller_id = ?",
        "DELETE FROM conversations WHERE last_message_at IS NULL AND ? IN (buyer_id, seller_id)",
        "DELETE FROM wanted_posts WHERE user_id = ?",
        "DELETE FROM saved_listings WHERE user_id = ?",
        "DELETE FROM listing_views WHERE user_id = ?",
        "DELETE FROM ratings WHERE ratee_id = ?",
        "DELETE FROM sessions WHERE user_id = ?",
        "DELETE FROM password_resets WHERE user_id = ?",
    ):
        db.execute(sql, (user_id,))
    db.execute("UPDATE ratings SET rater_name = ?, rater_dept = '' WHERE rater_id = ?", (DELETED_NAME, user_id))
    db.execute("""UPDATE meetups SET status = 'cancelled', responded_at = ? WHERE status IN ('proposed', 'accepted')
                  AND conversation_id IN (SELECT id FROM conversations WHERE ? IN (buyer_id, seller_id))""",
               (now_iso(), user_id))
    db.execute("DELETE FROM pending_registrations WHERE email = ?", (email,))
    db.execute("DELETE FROM outbox WHERE recipient = ?", (email,))
    db.execute(
        """UPDATE users SET email = ?, name = ?, dept = '', year = NULL, bio = '', phone = NULL, phone_visible = 0,
                  password_hash = '!', role = 'user', status = 'deleted', last_login_at = NULL,
                  privacy_accepted_at = NULL, prohibited_ack_at = NULL, failed_logins = 0, locked_until = NULL
                  WHERE id = ?""",
        (f"deleted-{user_id}@deleted.invalid", DELETED_NAME, user_id))
    return photos


