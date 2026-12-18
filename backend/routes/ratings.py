"""/api/ratings — the buyer and the seller of a sold listing rate each other once (FR-45).

Both must have written in the conversation about the listing, so a rating comes from someone
who actually dealt with the other person. A rating can't be changed; an administrator can
delete an abusive one.
"""
import sqlite3

from flask import Blueprint, g, jsonify

from .. import audit
from ..auth import admin_required, login_required
from ..config import LIMITS
from ..db import get_db
from ..queries import rating
from ..utils import ApiError, Validator, json_body, now_iso

bp = Blueprint("ratings", __name__, url_prefix="/api")


def rating_status(db, conv):
    """May the current user rate the other person in conversation row `conv`? (FR-45)"""
    me = g.user["id"]
    other = conv["seller_id"] if conv["buyer_id"] == me else conv["buyer_id"]
    status = {"can_rate": False, "reason": "", "given": None}
    if conv["listing_id"] is None:
        return status  # a wanted post, or the listing was deleted
    mine = db.execute("SELECT score, comment, ratee_id FROM ratings WHERE listing_id = ? AND rater_id = ?",
                      (conv["listing_id"], me)).fetchone()
    if mine:
        status["given"] = {"score": mine["score"], "comment": mine["comment"], "to_this_person": mine["ratee_id"] == other}
        status["reason"] = ("You have rated this trade." if mine["ratee_id"] == other
                            else "You have already rated another buyer of this listing.")
        return status
    listing = db.execute("SELECT status FROM listings WHERE id = ?", (conv["listing_id"],)).fetchone()
    if listing is None or listing["status"] != "sold":
        status["reason"] = "You can rate each other once the listing is marked as sold."
        return status
    senders = {r[0] for r in db.execute("SELECT DISTINCT sender_id FROM messages WHERE conversation_id = ? "
                                        "AND kind = 'text'", (conv["id"],))}
    if not {me, other} <= senders:
        status["reason"] = "You can rate each other once you have both written in this chat."
        return status
    if db.execute("SELECT status FROM users WHERE id = ?", (other,)).fetchone()["status"] != "active":
        status["reason"] = "This account is no longer active."
        return status
    status["can_rate"] = True
    return status


def rating_json(r):
    return {
        "id": r["id"],
        "from": r["rater_name"],
        "dept": r["rater_dept"],
        "score": r["score"],
        "comment": r["comment"],
        "listing_id": r["listing_id"],
        "listing_title": r["listing_title"],
        "as": r["ratee_role"],
        "created_at": r["created_at"],
        "is_mine": r["rater_id"] == g.user["id"],
    }


@bp.post("/ratings")
@login_required
def create_rating():
    """Body: conversation_id, score (1-5), comment?"""
    data = json_body()
    db = get_db()
    me = g.user
    try:
        conversation_id = int(data.get("conversation_id"))
    except (TypeError, ValueError):
        raise ApiError(400, "conversation_id is required.")
    conv = db.execute("SELECT * FROM conversations WHERE id = ? AND ? IN (buyer_id, seller_id)",
                      (conversation_id, me["id"])).fetchone()
    if conv is None:
        raise ApiError(404, "Conversation not found.")
    v = Validator(data)
    v.integer("score", "Rating", 1, 5)
    v.string("comment", "Comment", *LIMITS["comment"], required=False, multiline=True)
    if "score" in v.errors:
        v.errors["score"] = "Please choose 1 to 5 stars."
    clean = v.check()

    status = rating_status(db, conv)
    if not status["can_rate"]:
        raise ApiError(409 if status["given"] else 403, status["reason"] or "You can't rate this trade.")
    ratee_is_seller = conv["buyer_id"] == me["id"]
    ratee_id = conv["seller_id"] if ratee_is_seller else conv["buyer_id"]
    try:
        cur = db.execute(
            """INSERT INTO ratings (listing_id, listing_title, rater_id, rater_name, rater_dept, ratee_id, ratee_role,
                                    score, comment, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (conv["listing_id"], conv["listing_title"], me["id"], me["name"], f"{me['dept']}·Y{me['year']}", ratee_id,
             "seller" if ratee_is_seller else "buyer", clean["score"], clean.get("comment", ""), now_iso()))
    except sqlite3.IntegrityError:  # ux_ratings_listing_rater: a second rating of the same sale
        raise ApiError(409, "You have already rated this trade.")
    db.commit()
    row = db.execute("SELECT * FROM ratings WHERE id = ?", (cur.lastrowid,)).fetchone()
    return jsonify({"rating": rating_json(row), "ratee_id": ratee_id}), 201


@bp.get("/users/<int:user_id>/ratings")
@login_required
def user_ratings(user_id):
    from .users import get_visible_user
    db = get_db()
    get_visible_user(db, user_id)
    rows = db.execute("SELECT * FROM ratings WHERE ratee_id = ? ORDER BY created_at DESC, id DESC",
                      (user_id,)).fetchall()
    count = len(rows)
    return jsonify({"ratings": [rating_json(r) for r in rows],
                    "rating": rating(sum(r["score"] for r in rows) / count if count else None, count)})


@bp.delete("/ratings/<int:rating_id>")
@admin_required
def delete_rating(rating_id):
    """Administrators remove abusive ratings. Raters can't, or they could rate the same sale twice."""
    db = get_db()
    if not db.execute("DELETE FROM ratings WHERE id = ?", (rating_id,)).rowcount:
        raise ApiError(404, "Rating not found.")
    audit.record(db, "rating.delete", "rating", rating_id)
    db.commit()
    return jsonify({"ok": True})
