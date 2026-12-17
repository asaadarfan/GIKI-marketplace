"""The audit trail: security, moderation and administration events (FR-32, FR-33, NFR-11).

Call record() in the same transaction as the action it describes, then commit both.
Store ids and fixed words only. Never pass names, emails, reasons or anything else a user
typed: rows can't be changed, so they couldn't be anonymised when an account is deleted.
"""
from flask import g

from .utils import now_iso


def record(db, action, target_type="", target_id=None, *, outcome="success", details="", actor_id=None):
    if actor_id is None and g.get("user"):
        actor_id = g.user["id"]
    db.execute(
        "INSERT INTO audit_events (created_at, actor_id, action, target_type, target_id, outcome, details) "
        "VALUES (?,?,?,?,?,?,?)", (now_iso(), actor_id, action, target_type, target_id, outcome, details))
