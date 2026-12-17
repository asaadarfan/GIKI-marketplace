"""/api/wanted — "looking for …" posts (FR-46)."""
from flask import Blueprint, g, jsonify

from .. import audit
from ..auth import is_staff, login_required
from ..config import LIMITS
from ..db import get_db
from ..utils import ApiError, Validator, check_not_prohibited, initials, json_body, now_iso

bp = Blueprint("wanted", __name__, url_prefix="/api/wanted")

SELECT = """
SELECT w.*, u.name, u.dept, u.year, u.status AS user_status
FROM wanted_posts w JOIN users u ON u.id = w.user_id
"""


def _json(row):
    return {
        "id": row["id"], "title": row["title"], "max_price": row["max_price"], "status": row["status"],
        "created_at": row["created_at"], "closed_at": row["closed_at"], "is_mine": row["user_id"] == g.user["id"],
        "user": {"id": row["user_id"], "name": row["name"], "initials": initials(row["name"]),
                 "dept": row["dept"], "year": row["year"]},
    }


@bp.get("")
@login_required
def browse():
    """Everyone's open posts, and all of the caller's own."""
    db = get_db()
    posts = db.execute(SELECT + " WHERE w.status = 'open' AND u.status = 'active' ORDER BY w.id DESC LIMIT 200")
    mine = db.execute(SELECT + " WHERE w.user_id = ? ORDER BY w.id DESC", (g.user["id"],))
    return jsonify({"posts": [_json(r) for r in posts], "mine": [_json(r) for r in mine]})


@bp.post("")
@login_required
def create():
    v = Validator(json_body())
    v.string("title", "What you're looking for", *LIMITS["wanted_title"])
    check_not_prohibited(v, "title")
    v.integer("max_price", "Maximum price", *LIMITS["price"], required=False)
    clean = v.check()
    db = get_db()
    cur = db.execute("INSERT INTO wanted_posts (user_id, title, max_price, created_at) VALUES (?,?,?,?)",
                     (g.user["id"], clean["title"], clean.get("max_price"), now_iso()))
    db.commit()
    return jsonify({"post": _json(db.execute(SELECT + " WHERE w.id = ?", (cur.lastrowid,)).fetchone())}), 201


@bp.post("/<int:post_id>/close")
@login_required
def close(post_id):
    """By its author, or by a moderator if the post breaks the rules."""
    db = get_db()
    row = db.execute("SELECT user_id, status FROM wanted_posts WHERE id = ?", (post_id,)).fetchone()
    if row is None:
        raise ApiError(404, "Wanted post not found.")
    is_author = row["user_id"] == g.user["id"]
    if not (is_author or is_staff()):
        raise ApiError(403, "Only the author can close this post.")
    if row["status"] == "closed":
        raise ApiError(400, "This post is already closed.")
    db.execute("UPDATE wanted_posts SET status = 'closed', closed_at = ? WHERE id = ?", (now_iso(), post_id))
    if not is_author:
        audit.record(db, "wanted.close", "wanted_post", post_id)
    db.commit()
    return jsonify({"post": _json(db.execute(SELECT + " WHERE w.id = ?", (post_id,)).fetchone())})
