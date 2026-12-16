"""/api/admin — user management and listing moderation (admins only)."""
from flask import Blueprint, g, jsonify, request

from ..auth import admin_required
from ..db import get_db
from ..queries import LISTING_SELECT, listing_json, user_json
from ..utils import ApiError, Validator, json_body, like_pattern, now_iso

bp = Blueprint("admin", __name__, url_prefix="/api/admin")


@bp.get("/stats")
@admin_required
def stats():
    db = get_db()
    now = now_iso()
    one = lambda sql, *p: db.execute(sql, p).fetchone()[0]  # noqa: E731
    return jsonify({
        "users": one("SELECT COUNT(*) FROM users"),
        "suspended_users": one("SELECT COUNT(*) FROM users WHERE status = 'suspended'"),
        "active_listings": one("SELECT COUNT(*) FROM listings WHERE status = 'active' AND expires_at > ?", now),
        "sold_listings": one("SELECT COUNT(*) FROM listings WHERE status = 'sold'"),
        "removed_listings": one("SELECT COUNT(*) FROM listings WHERE status = 'removed'"),
        "open_reports": one("SELECT COUNT(*) FROM reports WHERE status = 'open'"),
        "conversations": one("SELECT COUNT(*) FROM conversations WHERE last_message_at IS NOT NULL"),
        "messages": one("SELECT COUNT(*) FROM messages"),
        "reviews": one("SELECT COUNT(*) FROM reviews"),
    })


# ------------------------------------------------------------------ users

@bp.get("/users")
@admin_required
def users():
    q = " ".join(request.args.get("q", "").split())[:100]
    params = {"now": now_iso()}
    where = "1 = 1"
    if q:
        where = "(u.name LIKE :q ESCAPE '\\' OR u.email LIKE :q ESCAPE '\\')"
        params["q"] = like_pattern(q)
    rows = get_db().execute(
        f"""SELECT u.*,
              (SELECT COUNT(*) FROM listings l WHERE l.seller_id = u.id AND l.status = 'active'
                 AND l.expires_at > :now) AS active_listings,
              (SELECT COUNT(*) FROM reports r JOIN listings l ON l.id = r.listing_id
                 WHERE l.seller_id = u.id AND r.status = 'open') AS open_reports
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
    if not db.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone():
        raise ApiError(404, "User not found.")
    v = Validator(data)
    if "status" in data:
        v.choice("status", "Status", ["active", "suspended"])
    if "role" in data:
        v.choice("role", "Role", ["user", "admin"])
    clean = v.check()
    if not clean:
        raise ApiError(400, "Nothing to update.")
    sets = ", ".join(f"{k} = ?" for k in clean)
    db.execute(f"UPDATE users SET {sets} WHERE id = ?", (*clean.values(), user_id))
    if clean.get("status") == "suspended":
        db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))  # kick them out now
    db.commit()
    row = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return jsonify({"user": user_json(row, private=True)})


# ------------------------------------------------------------------ listings

@bp.get("/listings")
@admin_required
def listings():
    q = " ".join(request.args.get("q", "").split())[:100]
    state = request.args.get("state", "")
    params = {"uid": g.user["id"], "now": now_iso()}
    where = ["1 = 1"]
    if q:
        where.append("(l.title LIKE :q ESCAPE '\\' OR u.name LIKE :q ESCAPE '\\')")
        params["q"] = like_pattern(q)
    if state in ("active", "expired", "sold", "removed"):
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


def _remove_listing(db, listing_id, reason):
    db.execute("UPDATE listings SET status = 'removed', removed_reason = ?, updated_at = ? WHERE id = ?",
               (reason, now_iso(), listing_id))


@bp.post("/listings/<int:listing_id>/remove")
@admin_required
def remove_listing(listing_id):
    db = get_db()
    row = db.execute("SELECT status FROM listings WHERE id = ?", (listing_id,)).fetchone()
    if not row:
        raise ApiError(404, "Listing not found.")
    if row["status"] == "removed":
        raise ApiError(400, "Listing is already removed.")
    v = Validator(json_body())
    v.string("reason", "Reason", 3, 200)
    clean = v.check()
    _remove_listing(db, listing_id, clean["reason"])
    db.commit()
    return jsonify({"ok": True})


@bp.post("/listings/<int:listing_id>/restore")
@admin_required
def restore_listing(listing_id):
    db = get_db()
    row = db.execute("SELECT status, sold_at FROM listings WHERE id = ?", (listing_id,)).fetchone()
    if not row:
        raise ApiError(404, "Listing not found.")
    if row["status"] != "removed":
        raise ApiError(400, "Listing is not removed.")
    status = "sold" if row["sold_at"] else "active"
    db.execute("UPDATE listings SET status = ?, removed_reason = NULL, updated_at = ? WHERE id = ?",
               (status, now_iso(), listing_id))
    db.commit()
    return jsonify({"ok": True, "status": status})


# ------------------------------------------------------------------ reports

@bp.get("/reports")
@admin_required
def reports():
    status = request.args.get("status", "open")
    params = []
    where = "1 = 1"
    if status in ("open", "resolved", "dismissed"):
        where = "r.status = ?"
        params.append(status)
    rows = get_db().execute(
        f"""SELECT r.*, l.title AS listing_title, l.status AS listing_status, l.seller_id,
                   s.name AS seller_name, rep.name AS reporter_name, rep.email AS reporter_email,
                   adm.name AS resolver_name
            FROM reports r
            JOIN listings l ON l.id = r.listing_id
            JOIN users s ON s.id = l.seller_id
            LEFT JOIN users rep ON rep.id = r.reporter_id
            LEFT JOIN users adm ON adm.id = r.resolved_by
            WHERE {where} ORDER BY r.created_at DESC, r.id DESC LIMIT 500""", params).fetchall()
    return jsonify({"reports": [{
        "id": r["id"], "reason": r["reason"], "details": r["details"], "status": r["status"],
        "created_at": r["created_at"], "resolved_at": r["resolved_at"], "resolution_note": r["resolution_note"],
        "resolver_name": r["resolver_name"],
        "listing": {"id": r["listing_id"], "title": r["listing_title"], "status": r["listing_status"]},
        "seller": {"id": r["seller_id"], "name": r["seller_name"]},
        "reporter": {"id": r["reporter_id"], "name": r["reporter_name"] or "Deleted user",
                     "email": r["reporter_email"]},
    } for r in rows]})


@bp.post("/reports/<int:report_id>")
@admin_required
def handle_report(report_id):
    data = json_body()
    db = get_db()
    report = db.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    if not report:
        raise ApiError(404, "Report not found.")
    if report["status"] != "open":
        raise ApiError(400, f"This report was already {report['status']}.")
    action = data.get("action")
    if action not in ("resolve", "dismiss"):
        raise ApiError(400, "Action must be resolve or dismiss.")
    v = Validator(data)
    v.string("note", "Note", 0, 300, required=False)
    clean = v.check()
    now = now_iso()
    new_status = "resolved" if action == "resolve" else "dismissed"
    if action == "resolve" and data.get("remove_listing"):
        listing = db.execute("SELECT status FROM listings WHERE id = ?", (report["listing_id"],)).fetchone()
        if listing and listing["status"] != "removed":
            _remove_listing(db, report["listing_id"], f"Reported: {report['reason']}")
        # Every other open report on the same listing is resolved by the removal.
        db.execute("""UPDATE reports SET status = 'resolved', resolved_at = ?, resolved_by = ?, resolution_note = ?
                      WHERE listing_id = ? AND status = 'open'""",
                   (now, g.user["id"], clean.get("note") or "Listing removed", report["listing_id"]))
    else:
        db.execute("UPDATE reports SET status = ?, resolved_at = ?, resolved_by = ?, resolution_note = ? WHERE id = ?",
                   (new_status, now, g.user["id"], clean.get("note", ""), report_id))
    db.commit()
    return jsonify({"ok": True, "status": new_status})
