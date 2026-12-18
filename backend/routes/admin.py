"""/api/admin — moderation (moderators and admins) and administration (admins only).

Moderators get the report queue, hiding and restoring listings, and suspending repeat
offenders. Nobody can decide about their own listing or account (BR-10), and no endpoint
returns the content of a private conversation (FR-34).
"""
import sqlite3
from datetime import timedelta

from flask import Blueprint, current_app, g, jsonify, request

from .. import audit
from ..auth import admin_required, staff_required
from ..config import LIMITS, PRIORITY_REASONS
from ..db import get_db
from ..images import delete_image_files
from ..moderation import erase_account, is_repeat_offender, report_reference, suspend, upheld_reports
from ..queries import LISTING_SELECT, listing_json, user_json
from ..utils import PAKISTAN, ApiError, Validator, iso, json_body, like_pattern, now_iso, parse_client_datetime, utcnow

bp = Blueprint("admin", __name__, url_prefix="/api/admin")


@bp.get("/stats")
@staff_required
def stats():
    db = get_db()
    now = now_iso()
    one = lambda sql, *p: db.execute(sql, p).fetchone()[0]  # noqa: E731
    # The current week starts on Monday at midnight, Pakistan time (FR-44).
    today = utcnow().astimezone(PAKISTAN)
    week = iso((today - timedelta(days=today.weekday())).replace(hour=0, minute=0, second=0))
    visible = "(status = 'reserved' OR (status = 'active' AND expires_at > ?))"
    return jsonify({
        "week_start": week,
        "week": {
            "users": one("SELECT COUNT(*) FROM users WHERE status <> 'deleted' AND created_at >= ?", week),
            "active_listings": one(f"SELECT COUNT(*) FROM listings WHERE {visible} AND created_at >= ?", now, week),
            "sold_listings": one("SELECT COUNT(*) FROM listings WHERE status = 'sold' AND sold_at >= ?", week),
        },
        "users": one("SELECT COUNT(*) FROM users WHERE status <> 'deleted'"),
        "suspended_users": one("SELECT COUNT(*) FROM users WHERE status = 'suspended'"),
        "active_listings": one("SELECT COUNT(*) FROM listings WHERE status = 'active' AND expires_at > ?", now),
        "reserved_listings": one("SELECT COUNT(*) FROM listings WHERE status = 'reserved'"),
        "sold_listings": one("SELECT COUNT(*) FROM listings WHERE status = 'sold'"),
        "removed_listings": one("SELECT COUNT(*) FROM listings WHERE status = 'removed'"),
        "open_reports": one("SELECT COUNT(*) FROM reports WHERE status = 'open' AND subject_user_id IS NOT ?",
                            g.user["id"]),
        "deletion_requests": one("SELECT COUNT(*) FROM deletion_requests WHERE state = 'pending'"),
        "conversations": one("SELECT COUNT(*) FROM conversations WHERE last_message_at IS NOT NULL"),
        "messages": one("SELECT COUNT(*) FROM messages"),
        "ratings": one("SELECT COUNT(*) FROM ratings"),
    })


# ------------------------------------------------------------------ users

@bp.get("/users")
@admin_required
def users():
    q = " ".join(request.args.get("q", "").split())[:100]
    params = {"now": now_iso(), "me": g.user["id"]}
    where = "u.status <> 'deleted'"
    if q:
        where += " AND (u.name LIKE :q ESCAPE '\\' OR u.email LIKE :q ESCAPE '\\')"
        params["q"] = like_pattern(q)
    rows = get_db().execute(
        f"""SELECT u.*,
              (SELECT COUNT(*) FROM listings l WHERE l.seller_id = u.id AND l.status = 'active'
                 AND l.expires_at > :now) AS active_listings,
              (SELECT COUNT(*) FROM reports r WHERE r.subject_user_id = u.id AND r.status = 'open'
                 AND u.id <> :me) AS open_reports
            FROM users u WHERE {where} ORDER BY u.created_at DESC, u.id DESC LIMIT 500""", params).fetchall()
    out = []
    for r in rows:
        item = user_json(r, private=True)
        item.update(last_login_at=r["last_login_at"], active_listings=r["active_listings"],
                    open_reports=r["open_reports"])
        out.append(item)
    return jsonify({"users": out})


@bp.patch("/users/<int:user_id>")
@admin_required
def update_user(user_id):
    data = json_body()
    if user_id == g.user["id"]:
        raise ApiError(400, "You can't change your own role or status.")
    db = get_db()
    before = db.execute("SELECT * FROM users WHERE id = ? AND status <> 'deleted'", (user_id,)).fetchone()
    if not before:
        raise ApiError(404, "User not found.")
    v = Validator(data)
    if "status" in data:
        v.choice("status", "Status", ["active", "suspended"])
    if "role" in data:
        v.choice("role", "Role", ["user", "moderator", "admin"])
    clean = v.check()
    if not clean:
        raise ApiError(400, "Nothing to update.")
    if clean.get("role", before["role"]) != before["role"]:
        db.execute("UPDATE users SET role = ? WHERE id = ?", (clean["role"], user_id))
        audit.record(db, "user.role", "user", user_id, details=f"{before['role']} -> {clean['role']}")
    if clean.get("status", before["status"]) != before["status"]:
        if clean["status"] == "suspended":
            suspend(db, user_id)
        else:
            db.execute("UPDATE users SET status = 'active' WHERE id = ?", (user_id,))
            audit.record(db, "user.reactivate", "user", user_id)
    db.commit()
    row = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return jsonify({"user": user_json(row, private=True)})


@bp.post("/users/<int:user_id>/suspend")
@staff_required
def suspend_repeat_offender(user_id):
    """What a moderator may do: suspend an account with enough upheld reports (FR-41, BR-07)."""
    if user_id == g.user["id"]:
        raise ApiError(400, "You can't suspend yourself.")
    db = get_db()
    row = db.execute("SELECT role, status FROM users WHERE id = ? AND status <> 'deleted'", (user_id,)).fetchone()
    if not row:
        raise ApiError(404, "User not found.")
    if row["status"] == "suspended":
        raise ApiError(400, "This account is already suspended.")
    refusal = None
    if g.user["role"] != "admin" and row["role"] == "admin":
        refusal = "Only another administrator can suspend an administrator."
    elif not is_repeat_offender(db, user_id):
        cfg = current_app.config
        refusal = (f"Only repeat offenders can be suspended: {cfg['REPEAT_OFFENDER_REPORTS']} upheld reports within "
                   f"{cfg['REPEAT_OFFENDER_DAYS']} days.")
    if refusal:
        audit.record(db, "user.suspend", "user", user_id, outcome="refused")
        db.commit()
        raise ApiError(403, refusal)
    suspend(db, user_id, details="repeat offender")
    db.commit()
    return jsonify({"ok": True})


# ------------------------------------------------------------------ listings

@bp.get("/listings")
@staff_required
def listings():
    q = " ".join(request.args.get("q", "").split())[:100]
    state = request.args.get("state", "")
    params = {"uid": g.user["id"], "now": now_iso()}
    where = ["1 = 1"]
    if q:
        where.append("(l.title LIKE :q ESCAPE '\\' OR u.name LIKE :q ESCAPE '\\')")
        params["q"] = like_pattern(q)
    if state in ("active", "reserved", "expired", "sold", "removed"):
        where.append("(CASE WHEN l.status = 'active' AND l.expires_at <= :now THEN 'expired' ELSE l.status END)"
                     " = :state")
        params["state"] = state
    rows = get_db().execute(
        LISTING_SELECT + f" WHERE {' AND '.join(where)} ORDER BY l.created_at DESC, l.id DESC LIMIT 500",
        params).fetchall()
    out = []
    for r in rows:
        item = listing_json(r, g.user["id"])
        item["removed_reason"] = r["removed_reason"] or ""
        out.append(item)
    return jsonify({"listings": out})


def _listing_for_decision(db, listing_id):
    row = db.execute("SELECT * FROM listings WHERE id = ?", (listing_id,)).fetchone()
    if not row:
        raise ApiError(404, "Listing not found.")
    if row["seller_id"] == g.user["id"]:
        raise ApiError(403, "You can't moderate your own listing. Another moderator has to do it.")
    return row


def _remove_listing(db, listing_id, reason):
    db.execute("UPDATE listings SET status_before_removal = status, status = 'removed', removed_reason = ?, "
               "updated_at = ? WHERE id = ?", (reason, now_iso(), listing_id))
    audit.record(db, "listing.hide", "listing", listing_id)


@bp.post("/listings/<int:listing_id>/remove")
@staff_required
def remove_listing(listing_id):
    db = get_db()
    if _listing_for_decision(db, listing_id)["status"] == "removed":
        raise ApiError(400, "Listing is already removed.")
    v = Validator(json_body())
    v.string("reason", "Reason", 3, 200)
    clean = v.check()
    _remove_listing(db, listing_id, clean["reason"])
    db.commit()
    return jsonify({"ok": True})


@bp.post("/listings/<int:listing_id>/restore")
@staff_required
def restore_listing(listing_id):
    """A hidden listing keeps its availability, so it comes back exactly as it was."""
    db = get_db()
    row = _listing_for_decision(db, listing_id)
    if row["status"] != "removed":
        raise ApiError(400, "Listing is not removed.")
    # Listings removed before this was recorded are either sold or active.
    status = row["status_before_removal"] or ("sold" if row["sold_at"] else "active")
    db.execute("UPDATE listings SET status = ?, status_before_removal = NULL, removed_reason = NULL, updated_at = ? "
               "WHERE id = ?", (status, now_iso(), listing_id))
    audit.record(db, "listing.restore", "listing", listing_id)
    db.commit()
    return jsonify({"ok": True, "status": status})


# ------------------------------------------------------------------ reports

REPORT_SELECT = """
SELECT r.*, l.title AS current_title, l.status AS listing_status,
       s.name AS subject_name, s.status AS subject_status,
       rep.name AS reporter_name, rep.email AS reporter_email, res.name AS resolver_name
FROM reports r
LEFT JOIN listings l ON l.id = r.listing_id
LEFT JOIN users s ON s.id = r.subject_user_id
LEFT JOIN users rep ON rep.id = r.reporter_id
LEFT JOIN users res ON res.id = r.resolved_by
"""


def _subject_json(db, user_id, name, status):
    count = upheld_reports(db, user_id) if user_id else 0
    return {"id": user_id if status in ("active", "suspended") else None, "name": name or "Deleted user",
            "status": status or "deleted", "upheld_reports": count,
            "repeat_offender": count >= current_app.config["REPEAT_OFFENDER_REPORTS"]}


def _report_json(db, r):
    reporter = {"name": r["reporter_name"] or "Deleted user"}
    if g.user["role"] == "admin" and r["reporter_email"]:
        reporter["email"] = r["reporter_email"]  # moderators are fellow students and don't need it
    return {
        "id": r["id"], "reference": report_reference(r["id"]), "kind": r["kind"],
        "reason": r["reason"], "details": r["details"], "priority": r["reason"] in PRIORITY_REASONS,
        "status": r["status"], "created_at": r["created_at"], "resolved_at": r["resolved_at"],
        "resolution_note": r["resolution_note"], "resolver_name": r["resolver_name"],
        "listing": {"id": r["listing_id"], "title": r["current_title"] or r["listing_title"],
                    "status": r["listing_status"] or "deleted"} if r["kind"] == "listing" else None,
        "subject": _subject_json(db, r["subject_user_id"], r["subject_name"], r["subject_status"]),
        "reporter": reporter,
    }


@bp.get("/reports")
@staff_required
def reports():
    """The queue: prohibited and unsafe items first (SAF-03), without reports about the caller (FR-42)."""
    db = get_db()
    status = request.args.get("status", "open")
    where, params = "r.subject_user_id IS NOT ?", [g.user["id"]]
    if status in ("open", "upheld", "dismissed"):
        where += " AND r.status = ?"
        params.append(status)
    marks = ",".join("?" * len(PRIORITY_REASONS))
    rows = db.execute(REPORT_SELECT + f" WHERE {where} ORDER BY r.status = 'open' AND r.reason IN ({marks}) DESC, "
                      "r.created_at DESC, r.id DESC LIMIT 500", (*params, *PRIORITY_REASONS)).fetchall()
    return jsonify({"reports": [_report_json(db, r) for r in rows]})


@bp.post("/reports/<int:report_id>")
@staff_required
def handle_report(report_id):
    """Uphold or dismiss an open report, once, with a reason (FR-25)."""
    data = json_body()
    db = get_db()
    report = db.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    if not report:
        raise ApiError(404, "Report not found.")
    if report["subject_user_id"] == g.user["id"]:
        audit.record(db, "report.decide", "report", report_id, outcome="refused", details="own listing or account")
        db.commit()
        raise ApiError(403, "This report is about your own listing or account, so another moderator has to handle it.")
    if report["status"] != "open":
        raise ApiError(400, f"This report was already {report['status']}.")
    action = data.get("action")
    if action not in ("uphold", "dismiss"):
        raise ApiError(400, "Action must be uphold or dismiss.")
    v = Validator(data)
    v.string("note", "Reason for the decision", *LIMITS["decision_note"])
    clean = v.check()

    new_status = "upheld" if action == "uphold" else "dismissed"
    decided = [report_id]
    if action == "uphold" and data.get("hide_listing") and report["listing_id"] is not None:
        listing = db.execute("SELECT status FROM listings WHERE id = ?", (report["listing_id"],)).fetchone()
        if listing["status"] != "removed":
            _remove_listing(db, report["listing_id"], f"Reported: {report['reason']}")
        # Hiding the listing settles every other open report on it.
        decided += [r["id"] for r in db.execute("SELECT id FROM reports WHERE listing_id = ? AND status = 'open' "
                                                "AND id <> ?", (report["listing_id"], report_id))]
    for rid in decided:
        changed = db.execute("UPDATE reports SET status = ?, resolved_at = ?, resolved_by = ?, resolution_note = ? "
                             "WHERE id = ? AND status = 'open'",
                             (new_status, now_iso(), g.user["id"], clean["note"], rid)).rowcount
        if changed:
            audit.record(db, "report.uphold" if action == "uphold" else "report.dismiss", "report", rid)
        elif rid == report_id:
            raise ApiError(409, "Someone else just handled this report.")
    db.commit()
    row = db.execute(REPORT_SELECT + " WHERE r.id = ?", (report_id,)).fetchone()
    return jsonify({"ok": True, "status": new_status, "report": _report_json(db, row)})


# ------------------------------------------------------------------ categories (FR-30)

def _categories(db):
    rows = db.execute("SELECT c.*, (SELECT COUNT(*) FROM listings l WHERE l.category = c.name) AS listings "
                      "FROM categories c ORDER BY c.id").fetchall()
    return [{"id": r["id"], "name": r["name"], "icon": r["icon"], "active": bool(r["active"]),
             "listings": r["listings"]} for r in rows]


def _validate_category(data, partial):
    v = Validator(data)
    if "name" in data or not partial:
        v.string("name", "Name", *LIMITS["category"])
        if v.clean.get("name", "").lower() == "all":
            v.error("name", "\u201cAll\u201d is used for the list of every category.")
    if "icon" in data:
        v.string("icon", "Icon", 1, 8, required=False)
        v.clean["icon"] = v.clean.get("icon") or "📦"
    if "active" in data:
        if not isinstance(data["active"], bool):
            v.error("active", "Active must be true or false.")
        v.clean["active"] = int(data["active"] is True)
    return v.check()


@bp.get("/categories")
@admin_required
def categories():
    return jsonify({"categories": _categories(get_db())})


@bp.post("/categories")
@admin_required
def create_category():
    clean = _validate_category(json_body(), partial=False)
    db = get_db()
    try:
        cur = db.execute("INSERT INTO categories (name, icon) VALUES (?,?)", (clean["name"], clean.get("icon", "📦")))
    except sqlite3.IntegrityError:
        raise ApiError(409, "A category with this name already exists.", {"name": "Already exists."})
    audit.record(db, "category.create", "category", cur.lastrowid, details=clean["name"])
    db.commit()
    return jsonify({"categories": _categories(db)}), 201


@bp.patch("/categories/<int:category_id>")
@admin_required
def update_category(category_id):
    """Rename, change the icon, deactivate or reactivate. Listings follow a rename."""
    db = get_db()
    before = db.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
    if not before:
        raise ApiError(404, "Category not found.")
    clean = _validate_category(json_body(), partial=True)
    if not clean:
        raise ApiError(400, "Nothing to update.")
    if clean.get("active") == 0 and before["active"]:
        if db.execute("SELECT COUNT(*) FROM categories WHERE active = 1").fetchone()[0] == 1:
            raise ApiError(400, "At least one category must stay active.")
    name = clean.get("name", before["name"])
    active = clean.get("active", before["active"])
    icon = clean.get("icon", before["icon"])
    try:
        db.execute("UPDATE categories SET name = ?, icon = ?, active = ? WHERE id = ?",
                   (name, icon, active, category_id))
    except sqlite3.IntegrityError:
        raise ApiError(409, "A category with this name already exists.", {"name": "Already exists."})
    if name != before["name"]:
        # ON UPDATE CASCADE does this too, except when only upper/lower case changes.
        db.execute("UPDATE listings SET category = ? WHERE category = ?", (name, before["name"]))
        audit.record(db, "category.rename", "category", category_id, details=f"{before['name']} -> {name}")
    if icon != before["icon"]:
        audit.record(db, "category.icon", "category", category_id)
    if active != before["active"]:
        audit.record(db, "category.reactivate" if active else "category.deactivate", "category", category_id,
                     details=name)
    db.commit()
    return jsonify({"categories": _categories(db)})


# ------------------------------------------------------------------ account deletion (FR-28, FR-29)

@bp.get("/deletion-requests")
@admin_required
def deletion_requests():
    rows = get_db().execute(
        """SELECT d.*, u.name, u.email, u.status AS user_status, c.name AS completer,
                  (SELECT COUNT(*) FROM listings l WHERE l.seller_id = u.id) AS listings
           FROM deletion_requests d JOIN users u ON u.id = d.user_id LEFT JOIN users c ON c.id = d.completed_by
           ORDER BY d.state = 'pending' DESC, d.submitted_at DESC, d.id DESC LIMIT 500""").fetchall()
    due = timedelta(days=current_app.config["DELETION_DUE_DAYS"])
    return jsonify({"requests": [{
        "id": r["id"], "reference": r["reference"], "state": r["state"], "submitted_at": r["submitted_at"],
        "due_at": iso(parse_client_datetime(r["submitted_at"]) + due), "completed_at": r["completed_at"],
        "completed_by": r["completer"], "listings": r["listings"],
        "user": {"id": r["user_id"], "name": r["name"],
                 "email": r["email"] if r["state"] == "pending" else None},
        "is_me": r["user_id"] == g.user["id"],
    } for r in rows]})


@bp.post("/deletion-requests/<int:request_id>/complete")
@admin_required
def complete_deletion(request_id):
    db = get_db()
    row = db.execute("SELECT * FROM deletion_requests WHERE id = ?", (request_id,)).fetchone()
    if not row:
        raise ApiError(404, "Request not found.")
    if row["user_id"] == g.user["id"]:
        # Also guarantees that an administrator remains.
        raise ApiError(403, "Another administrator has to complete your own request.")
    changed = db.execute("UPDATE deletion_requests SET state = 'completed', completed_at = ?, completed_by = ? "
                         "WHERE id = ? AND state = 'pending'", (now_iso(), g.user["id"], request_id)).rowcount
    if not changed:
        raise ApiError(400, "This request was already completed.")
    photos = erase_account(db, row["user_id"])
    audit.record(db, "account.delete", "user", row["user_id"], details=row["reference"])
    db.commit()
    delete_image_files(photos)
    return jsonify({"ok": True, "reference": row["reference"]})


# ------------------------------------------------------------------ audit trail (FR-32, FR-33)

@bp.get("/audit")
@admin_required
def audit_trail():
    """Newest first, 50 per page. ?area=user filters on the first part of the action."""
    db = get_db()
    where, params = "1 = 1", []
    area = request.args.get("area", "").strip()
    if area:
        where += " AND a.action LIKE ? ESCAPE '\\'"
        params.append(like_pattern(area)[1:-1] + ".%")
    outcome = request.args.get("outcome", "")
    if outcome in ("success", "failure", "refused"):
        where += " AND a.outcome = ?"
        params.append(outcome)
    try:
        before = int(request.args.get("before", 0))
    except ValueError:
        raise ApiError(400, "Invalid position.")
    if before:
        where += " AND a.id < ?"
        params.append(before)
    rows = db.execute(
        f"""SELECT a.*, actor.name AS actor_name,
                   CASE a.target_type WHEN 'user' THEN target.name WHEN 'listing' THEN l.title END AS target_name
            FROM audit_events a
            LEFT JOIN users actor ON actor.id = a.actor_id
            LEFT JOIN users target ON a.target_type = 'user' AND target.id = a.target_id
            LEFT JOIN listings l ON a.target_type = 'listing' AND l.id = a.target_id
            WHERE {where} ORDER BY a.id DESC LIMIT 51""", params).fetchall()
    return jsonify({"has_more": len(rows) > 50, "events": [{
        "id": r["id"], "created_at": r["created_at"], "action": r["action"], "outcome": r["outcome"],
        "details": r["details"], "actor": {"id": r["actor_id"], "name": r["actor_name"]} if r["actor_id"] else None,
        "target": {"type": r["target_type"], "id": r["target_id"], "name": r["target_name"]}
        if r["target_type"] else None,
    } for r in rows[:50]]})
