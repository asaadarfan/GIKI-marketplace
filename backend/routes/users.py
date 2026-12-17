"""/api/users (public profiles) and /api/me (account management)."""
import re
import secrets
import sqlite3

from flask import Blueprint, g, jsonify

from .. import audit
from ..auth import hash_password, login_required, verify_password
from ..config import DEPARTMENTS, LIMITS, USER_REPORT_REASONS, YEARS
from ..db import get_db
from ..moderation import report_reference
from ..queries import LISTING_SELECT, PUBLICLY_VISIBLE, listing_json, user_json, user_stats
from ..utils import ApiError, Validator, json_body, now_iso
from .auth import me_payload, validate_new_password

bp = Blueprint("users", __name__, url_prefix="/api")


def _get_visible_user(db, user_id):
    row = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not row or row["status"] == "deleted" or (
            row["status"] != "active" and g.user["role"] != "admin" and row["id"] != g.user["id"]):
        raise ApiError(404, "User not found.")
    return row


@bp.get("/users/<int:user_id>")
@login_required
def get_user(user_id):
    db = get_db()
    row = _get_visible_user(db, user_id)
    data = user_json(row, private=(row["id"] == g.user["id"]))
    data.update(user_stats(db, user_id, now_iso()))
    data["is_me"] = row["id"] == g.user["id"]
    data["has_reported"] = db.execute(
        "SELECT 1 FROM reports WHERE kind = 'user' AND subject_user_id = ? AND reporter_id = ? AND status = 'open'",
        (user_id, g.user["id"])).fetchone() is not None
    return jsonify({"user": data})


@bp.get("/users/<int:user_id>/listings")
@login_required
def user_listings(user_id):
    """The owner sees all of their listings (any state); others see the public ones."""
    db = get_db()
    _get_visible_user(db, user_id)
    params = {"uid": g.user["id"], "now": now_iso(), "seller": user_id}
    where = "l.seller_id = :seller"
    if user_id != g.user["id"]:
        where += " AND " + PUBLICLY_VISIBLE
    rows = db.execute(LISTING_SELECT + f" WHERE {where} ORDER BY l.created_at DESC, l.id DESC", params).fetchall()
    return jsonify({"listings": [listing_json(r, g.user["id"]) for r in rows]})


@bp.get("/users/<int:user_id>/reviews")
@login_required
def user_reviews(user_id):
    db = get_db()
    _get_visible_user(db, user_id)
    rows = db.execute(
        "SELECT * FROM reviews WHERE seller_id = ? ORDER BY created_at DESC, id DESC", (user_id,)).fetchall()
    reviews = [{
        "id": r["id"],
        "from": r["reviewer_name"],
        "dept": r["reviewer_dept"],
        "product": r["product"],
        "stars": r["stars"],
        "satisfaction": r["satisfaction"],
        "comment": r["comment"],
        "listing_id": r["listing_id"],
        "created_at": r["created_at"],
        "updated_at": r["updated_at"],
        "is_mine": r["reviewer_id"] == g.user["id"],
    } for r in rows]
    count = len(reviews)
    avg = round(sum(r["stars"] for r in reviews) / count, 1) if count else None
    return jsonify({"reviews": reviews, "rating": {"avg": avg, "count": count}})


@bp.post("/users/<int:user_id>/report")
@login_required
def report_user(user_id):
    db = get_db()
    _get_visible_user(db, user_id)
    if user_id == g.user["id"]:
        raise ApiError(400, "You can't report yourself.")
    v = Validator(json_body())
    v.choice("reason", "Reason", USER_REPORT_REASONS)
    v.string("details", "Details", *LIMITS["report_details"], required=False, multiline=True)
    clean = v.check()
    if db.execute("SELECT 1 FROM reports WHERE kind = 'user' AND subject_user_id = ? AND reporter_id = ? "
                  "AND status = 'open'", (user_id, g.user["id"])).fetchone():
        raise ApiError(409, "You have already reported this user. Our moderators are reviewing it.")
    cur = db.execute("INSERT INTO reports (kind, subject_user_id, reporter_id, reason, details, created_at) "
                     "VALUES ('user',?,?,?,?,?)",
                     (user_id, g.user["id"], clean["reason"], clean.get("details", ""), now_iso()))
    db.commit()
    return jsonify({"ok": True, "reference": report_reference(cur.lastrowid)}), 201


# ------------------------------------------------------------------ /me

def _validate_phone(v):
    v.string("phone", "Phone number", 0, 30, required=False)
    phone = re.sub(r"[\s().-]", "", v.clean.get("phone") or "")
    if phone and not re.fullmatch(r"\+?\d{10,15}", phone):
        v.error("phone", "Enter a phone number like 0300 1234567 or +92 300 1234567.")
    v.clean["phone"] = phone or None


@bp.patch("/me")
@login_required
def update_me():
    data = json_body()
    v = Validator(data)
    if "name" in data:
        v.string("name", "Full name", *LIMITS["name"])
    if "dept" in data:
        v.choice("dept", "Department", DEPARTMENTS)
    if "year" in data:
        v.choice("year", "Year", YEARS)
    if "bio" in data:
        v.string("bio", "Bio", *LIMITS["bio"], required=False, multiline=True)
    if "phone" in data:
        _validate_phone(v)
    if "phone_visible" in data:
        if not isinstance(data["phone_visible"], bool):
            v.error("phone_visible", "Choose whether to show your phone number.")
        v.clean["phone_visible"] = int(data["phone_visible"] is True)
    clean = v.check()
    if not clean:
        raise ApiError(400, "Nothing to update.")
    if not clean.get("phone", g.user["phone"]):
        clean["phone_visible"] = 0  # consent is for one number; a number added later starts hidden
    db = get_db()
    sets = ", ".join(f"{k} = ?" for k in clean)
    db.execute(f"UPDATE users SET {sets} WHERE id = ?", (*clean.values(), g.user["id"]))
    db.commit()
    row = db.execute("SELECT * FROM users WHERE id = ?", (g.user["id"],)).fetchone()
    return jsonify({"user": me_payload(db, row)})


@bp.post("/me/password")
@login_required
def change_password():
    data = json_body()
    db = get_db()
    if not verify_password(g.user["password_hash"], data.get("current_password") or ""):
        raise ApiError(400, "Your current password is incorrect.", {"current_password": "Incorrect password."})
    v = Validator(data)
    validate_new_password(v, "new_password", "confirm_password" if "confirm_password" in data else None)
    clean = v.check()
    if clean["new_password"] == data.get("current_password"):
        raise ApiError(400, "Choose a password different from your current one.",
                       {"new_password": "Same as current password."})
    db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(clean["new_password"]), g.user["id"]))
    # Keep this session, sign out every other device.
    db.execute("DELETE FROM sessions WHERE user_id = ? AND token_hash <> ?", (g.user["id"], g.session_hash))
    db.commit()
    return jsonify({"ok": True})


@bp.post("/me/logout-others")
@login_required
def logout_others():
    db = get_db()
    cur = db.execute("DELETE FROM sessions WHERE user_id = ? AND token_hash <> ?", (g.user["id"], g.session_hash))
    db.commit()
    return jsonify({"ok": True, "signed_out": cur.rowcount})


@bp.post("/me/deletion-request")
@login_required
def request_deletion():
    """Record a deletion request. An administrator completes it (FR-28, FR-29)."""
    data = json_body()
    if not verify_password(g.user["password_hash"], data.get("password") or ""):
        raise ApiError(400, "Password is incorrect.", {"password": "Incorrect password."})
    db = get_db()
    if g.user["role"] == "admin":
        admins = db.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND status = 'active'").fetchone()[0]
        if admins <= 1:
            raise ApiError(400, "You are the only admin. Make someone else an admin before deleting your account.")
    now = now_iso()
    # No 0/O or 1/I, so the reference can be read out over the phone.
    reference = "DEL-" + "".join(secrets.choice("23456789ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(8))
    try:
        cur = db.execute("INSERT INTO deletion_requests (reference, user_id, submitted_at) VALUES (?,?,?)",
                         (reference, g.user["id"], now))
    except sqlite3.IntegrityError:  # ux_deletion_pending
        raise ApiError(409, "You have already asked for your account to be deleted. An administrator will complete it.")
    audit.record(db, "deletion.request", "deletion_request", cur.lastrowid)
    db.commit()
    return jsonify({"deletion_request": {"reference": reference, "submitted_at": now}}), 201


@bp.get("/me/saved")
@login_required
def saved_listings():
    db = get_db()
    rows = db.execute(
        LISTING_SELECT + """ JOIN saved_listings sv ON sv.listing_id = l.id AND sv.user_id = :uid
        WHERE l.status <> 'removed' AND u.status = 'active'
        ORDER BY sv.created_at DESC, l.id DESC""",
        {"uid": g.user["id"], "now": now_iso()}).fetchall()
    return jsonify({"listings": [listing_json(r, g.user["id"]) for r in rows]})


@bp.get("/me/unread")
@login_required
def unread():
    uid = g.user["id"]
    count = get_db().execute(
        """SELECT COUNT(*) FROM conversations c
           WHERE (c.buyer_id = :me OR c.seller_id = :me)
             AND EXISTS (SELECT 1 FROM messages m WHERE m.conversation_id = c.id AND m.sender_id <> :me
                         AND m.id > CASE WHEN c.buyer_id = :me THEN c.buyer_last_read ELSE c.seller_last_read END)""",
        {"me": uid}).fetchone()[0]
    return jsonify({"conversations": count})
