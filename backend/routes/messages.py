"""/api/conversations and /api/meetups — buyer/seller chat and meetup scheduling."""
import json
from datetime import timedelta

from flask import Blueprint, g, jsonify, request

from .. import mailer
from ..auth import is_online, login_required
from ..config import LIMITS
from ..db import get_db
from ..queries import fetch_listing
from .ratings import rating_status
from ..utils import ApiError, Validator, iso, json_body, now_iso, parse_client_datetime, utcnow
from ..utils import initials as make_initials

bp = Blueprint("messages", __name__, url_prefix="/api")

CONVERSATION_SELECT = """
SELECT c.*,
       o.id AS other_id, o.name AS other_name, o.email AS other_email, o.dept AS other_dept,
       o.year AS other_year, o.status AS other_status,
       o.is_demo AS other_is_demo, w.status AS w_status,
       l.status AS l_status, l.expires_at AS l_expires, l.price AS l_price, l.spots AS l_spots,
       (SELECT url FROM listing_images i WHERE i.listing_id = c.listing_id ORDER BY i.position, i.id LIMIT 1) AS l_cover,
       (SELECT m.body FROM messages m WHERE m.conversation_id = c.id ORDER BY m.id DESC LIMIT 1) AS last_body,
       (SELECT m.sender_id FROM messages m WHERE m.conversation_id = c.id ORDER BY m.id DESC LIMIT 1) AS last_sender,
       (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id AND m.sender_id <> :me
          AND m.id > CASE WHEN c.buyer_id = :me THEN c.buyer_last_read ELSE c.seller_last_read END) AS unread
FROM conversations c
JOIN users o ON o.id = CASE WHEN c.buyer_id = :me THEN c.seller_id ELSE c.buyer_id END
LEFT JOIN listings l ON l.id = c.listing_id
LEFT JOIN wanted_posts w ON w.id = c.wanted_id
"""


def _listing_state(row):
    if row["wanted_id"] is not None:
        return "wanted" if row["w_status"] == "open" else "wanted_closed"
    if row["listing_id"] is None or row["l_status"] is None:
        return "deleted"
    if row["l_status"] == "active" and row["l_expires"] <= now_iso():
        return "expired"
    return row["l_status"]


def _conversation_json(row):
    me = g.user["id"]
    return {
        "id": row["id"],
        "role": "buyer" if row["buyer_id"] == me else "seller",
        "listing": {
            "id": row["listing_id"],
            "title": row["listing_title"],
            "icon": row["listing_icon"],
            "image": row["l_cover"],
            "price": row["l_price"],
            "state": _listing_state(row),
            "spots": json.loads(row["l_spots"]) if row["l_spots"] else [],
        },
        "other": {
            "id": row["other_id"],
            "name": row["other_name"],
            "initials": make_initials(row["other_name"]),
            "dept": row["other_dept"],
            "year": row["other_year"],
            "active": row["other_status"] == "active",
        },
        "last_message": row["last_body"],
        "last_message_mine": row["last_sender"] == me,
        "last_message_at": row["last_message_at"],
        "created_at": row["created_at"],
        "unread": int(row["unread"] or 0),
    }


def _get_conversation(db, conversation_id):
    row = db.execute(CONVERSATION_SELECT + " WHERE c.id = :id AND (c.buyer_id = :me OR c.seller_id = :me)",
                     {"id": conversation_id, "me": g.user["id"]}).fetchone()
    if not row:
        raise ApiError(404, "Conversation not found.")
    return row


def _insert_message(db, conv_row, body, kind="text", meetup_id=None):
    now = now_iso()
    cur = db.execute(
        "INSERT INTO messages (conversation_id, sender_id, kind, body, meetup_id, created_at) VALUES (?,?,?,?,?,?)",
        (conv_row["id"], g.user["id"], kind, body, meetup_id, now))
    column = "buyer_last_read" if conv_row["buyer_id"] == g.user["id"] else "seller_last_read"
    db.execute(f"UPDATE conversations SET last_message_at = ?, {column} = ? WHERE id = ?",
               (now, cur.lastrowid, conv_row["id"]))
    _notify(db, conv_row, cur.lastrowid)
    return cur.lastrowid


def _notify(db, conv_row, message_id):
    """Email the other person about a new message if they aren't online (FR-40).

    One email per unread batch: the next one is sent only after they have read the chat. The
    email never contains the message.
    """
    side = "seller" if conv_row["buyer_id"] == g.user["id"] else "buyer"
    if conv_row[f"{side}_notified"] > conv_row[f"{side}_last_read"] or is_online(db, conv_row["other_id"]):
        return
    recipient = {"email": conv_row["other_email"], "status": conv_row["other_status"],
                 "is_demo": conv_row["other_is_demo"]}
    page = mailer.link(f"messages.html?c={conv_row['id']}", request.host_url)
    mailer.queue(db, recipient, "You have a new message on GIKI Marketplace", [
        f"Hi {conv_row['other_name']},", "A new message is waiting for you.", f"Read it here: {page}"])
    db.execute(f"UPDATE conversations SET {side}_notified = ? WHERE id = ?", (message_id, conv_row["id"]))


def _messages_json(db, conversation_id):
    rows = db.execute(
        """SELECT m.*, mt.spot, mt.meet_at, mt.status AS meetup_status, mt.proposer_id
           FROM messages m LEFT JOIN meetups mt ON mt.id = m.meetup_id
           WHERE m.conversation_id = ? ORDER BY m.id""", (conversation_id,)).fetchall()
    me = g.user["id"]
    out = []
    for r in rows:
        msg = {"id": r["id"], "kind": r["kind"], "body": r["body"], "mine": r["sender_id"] == me,
               "created_at": r["created_at"]}
        if r["kind"] == "meetup" and r["meetup_id"] is not None:
            msg["meetup"] = {"id": r["meetup_id"], "spot": r["spot"], "meet_at": r["meet_at"],
                             "status": r["meetup_status"], "mine": r["proposer_id"] == me}
        out.append(msg)
    return out


def _ensure_other_active(conv_row):
    if conv_row["other_status"] != "active":
        raise ApiError(400, "This user's account is no longer active.")


# ------------------------------------------------------------------ conversations

@bp.get("/conversations")
@login_required
def list_conversations():
    rows = get_db().execute(
        CONVERSATION_SELECT + """ WHERE (c.buyer_id = :me OR c.seller_id = :me)
           AND (c.last_message_at IS NOT NULL
                OR :me = CASE WHEN c.wanted_id IS NULL THEN c.buyer_id ELSE c.seller_id END)
           ORDER BY COALESCE(c.last_message_at, c.created_at) DESC, c.id DESC""",
        {"me": g.user["id"]}).fetchall()
    return jsonify({"conversations": [_conversation_json(r) for r in rows]})


@bp.post("/conversations")
@login_required
def start_conversation():
    """Open (or reuse) the chat with a listing's seller, or with the author of a wanted post."""
    data = json_body()
    if data.get("wanted_id") is not None:
        return _start_wanted_conversation(data["wanted_id"])
    try:
        listing_id = int(data.get("listing_id"))
    except (TypeError, ValueError):
        raise ApiError(400, "listing_id is required.")
    db = get_db()
    listing = fetch_listing(db, listing_id, g.user["id"], now_iso())
    if listing is None or listing["state"] == "removed" or listing["seller_status"] != "active":
        raise ApiError(404, "Listing not found.")
    if listing["seller_id"] == g.user["id"]:
        raise ApiError(400, "This is your own listing.")
    existing = db.execute("SELECT id FROM conversations WHERE listing_id = ? AND buyer_id = ?",
                          (listing_id, g.user["id"])).fetchone()
    if existing:
        return jsonify({"conversation_id": existing["id"], "created": False})
    if listing["state"] not in ("active", "reserved"):
        raise ApiError(400, "This item is no longer available.")
    cur = db.execute(
        """INSERT INTO conversations (listing_id, listing_title, listing_icon, buyer_id, seller_id, created_at)
           VALUES (?,?,?,?,?,?)""",
        (listing_id, listing["title"], listing["icon"], g.user["id"], listing["seller_id"], now_iso()))
    db.commit()
    return jsonify({"conversation_id": cur.lastrowid, "created": True}), 201


def _start_wanted_conversation(wanted_id):
    """Here the author of the post is the buyer and the current user offers to sell."""
    db = get_db()
    post = db.execute("SELECT w.*, u.status AS user_status FROM wanted_posts w JOIN users u ON u.id = w.user_id "
                      "WHERE w.id = ?", (wanted_id if isinstance(wanted_id, int) else None,)).fetchone()
    if post is None or post["user_status"] != "active":
        raise ApiError(404, "Wanted post not found.")
    if post["user_id"] == g.user["id"]:
        raise ApiError(400, "This is your own wanted post.")
    existing = db.execute("SELECT id FROM conversations WHERE wanted_id = ? AND seller_id = ?",
                          (wanted_id, g.user["id"])).fetchone()
    if existing:
        return jsonify({"conversation_id": existing["id"], "created": False})
    if post["status"] != "open":
        raise ApiError(400, "This wanted post is closed.")
    cur = db.execute(
        """INSERT INTO conversations (wanted_id, listing_title, listing_icon, buyer_id, seller_id, created_at)
           VALUES (?,?,'🔎',?,?,?)""",
        (wanted_id, f"Wanted: {post['title']}", post["user_id"], g.user["id"], now_iso()))
    db.commit()
    return jsonify({"conversation_id": cur.lastrowid, "created": True}), 201


@bp.get("/conversations/<int:conversation_id>")
@login_required
def get_conversation(conversation_id):
    """Conversation + full message list. Marks everything as read for the caller."""
    db = get_db()
    row = _get_conversation(db, conversation_id)
    last = db.execute("SELECT MAX(id) FROM messages WHERE conversation_id = ?", (conversation_id,)).fetchone()[0]
    if last:
        column = "buyer_last_read" if row["buyer_id"] == g.user["id"] else "seller_last_read"
        db.execute(f"UPDATE conversations SET {column} = MAX({column}, ?) WHERE id = ?", (last, conversation_id))
        db.commit()
        row = _get_conversation(db, conversation_id)
    conversation = _conversation_json(row)
    conversation["rating"] = rating_status(db, row)  # FR-45
    return jsonify({"conversation": conversation, "messages": _messages_json(db, conversation_id)})


@bp.post("/conversations/<int:conversation_id>/messages")
@login_required
def send_message(conversation_id):
    db = get_db()
    row = _get_conversation(db, conversation_id)
    _ensure_other_active(row)
    v = Validator(json_body())
    v.string("body", "Message", *LIMITS["message"], multiline=True)
    clean = v.check()
    message_id = _insert_message(db, row, clean["body"])
    db.commit()
    return jsonify({"message_id": message_id}), 201


# ------------------------------------------------------------------ meetups

@bp.post("/conversations/<int:conversation_id>/meetups")
@login_required
def propose_meetup(conversation_id):
    db = get_db()
    row = _get_conversation(db, conversation_id)
    _ensure_other_active(row)
    data = json_body()
    v = Validator(data)
    v.string("spot", "Meetup spot", *LIMITS["spot"])
    meet_at = parse_client_datetime(data.get("meet_at"))
    now = utcnow()
    if meet_at is None:
        v.error("meet_at", "Please pick a date and time.")
    elif meet_at <= now:
        v.error("meet_at", "The meetup time must be in the future.")
    elif meet_at > now + timedelta(days=LIMITS["meetup_days_ahead"]):
        v.error("meet_at", f"Pick a time within the next {LIMITS['meetup_days_ahead']} days.")
    clean = v.check()
    # A new proposal supersedes any pending one in this conversation.
    db.execute("UPDATE meetups SET status = 'cancelled', responded_at = ? WHERE conversation_id = ? "
               "AND status = 'proposed'", (iso(now), conversation_id))
    cur = db.execute(
        "INSERT INTO meetups (conversation_id, proposer_id, spot, meet_at, created_at) VALUES (?,?,?,?,?)",
        (conversation_id, g.user["id"], clean["spot"], iso(meet_at), iso(now)))
    _insert_message(db, row, f"Proposed a meetup at {clean['spot']}", kind="meetup", meetup_id=cur.lastrowid)
    db.commit()
    return jsonify({"meetup_id": cur.lastrowid}), 201


@bp.post("/meetups/<int:meetup_id>/respond")
@login_required
def respond_meetup(meetup_id):
    db = get_db()
    meetup = db.execute("SELECT * FROM meetups WHERE id = ?", (meetup_id,)).fetchone()
    if not meetup:
        raise ApiError(404, "Meetup not found.")
    row = _get_conversation(db, meetup["conversation_id"])  # 404 unless participant
    action = json_body().get("action")
    is_proposer = meetup["proposer_id"] == g.user["id"]
    if action in ("accept", "decline"):
        if is_proposer:
            raise ApiError(403, "Only the other person can accept or decline this proposal.")
        if meetup["status"] != "proposed":
            raise ApiError(400, f"This meetup was already {meetup['status']}.")
        new_status = "accepted" if action == "accept" else "declined"
    elif action == "cancel":
        if meetup["status"] not in ("proposed", "accepted"):
            raise ApiError(400, f"This meetup was already {meetup['status']}.")
        if meetup["status"] == "proposed" and not is_proposer:
            raise ApiError(403, "Decline the proposal instead.")
        new_status = "cancelled"
    else:
        raise ApiError(400, "Action must be accept, decline or cancel.")
    if new_status == "accepted":
        _ensure_other_active(row)
    db.execute("UPDATE meetups SET status = ?, responded_at = ? WHERE id = ?", (new_status, now_iso(), meetup_id))
    verb = {"accepted": "Accepted", "declined": "Declined", "cancelled": "Cancelled"}[new_status]
    _insert_message(db, row, f"{verb} the meetup at {meetup['spot']}", kind="system", meetup_id=None)
    db.commit()
    return jsonify({"status": new_status})
