"""/api/reviews — buyers review sellers they have actually dealt with."""
from flask import Blueprint, g, jsonify

from .. import audit
from ..auth import login_required
from ..config import LIMITS, SATISFACTION
from ..db import get_db
from ..utils import ApiError, Validator, json_body, now_iso
from .auth import normalize_email

bp = Blueprint("reviews", __name__, url_prefix="/api/reviews")


@bp.post("")
@login_required
def create_review():
    """Create a review, or update the caller's earlier review of the same seller + product.

    Body: seller_email or seller_id, product, stars (1-5), satisfaction?, comment?, listing_id?
    Rule: the reviewer must have messaged the seller as a buyer.
    """
    data = json_body()
    db = get_db()
    seller = None
    if data.get("seller_id") not in (None, ""):
        try:
            seller = db.execute("SELECT * FROM users WHERE id = ?", (int(data["seller_id"]),)).fetchone()
        except (TypeError, ValueError):
            seller = None
    else:
        email = normalize_email(data.get("seller_email"))
        if not email:
            raise ApiError(400, "Please enter the seller's email.", {"seller_email": "Seller email is required."})
        seller = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if seller is None or seller["status"] != "active":
        raise ApiError(404, "No marketplace user found with that email.", {"seller_email": "Unknown seller."})
    me = g.user
    if seller["id"] == me["id"]:
        raise ApiError(400, "You cannot review yourself.", {"seller_email": "That's you."})

    v = Validator(data)
    v.string("product", "What you bought", *LIMITS["product"])
    v.integer("stars", "Star rating", 1, 5)
    v.choice("satisfaction", "Satisfaction", SATISFACTION, required=False)
    v.string("comment", "Comment", *LIMITS["comment"], required=False, multiline=True)
    if "stars" in v.errors:
        v.errors["stars"] = "Please select a star rating."
    clean = v.check()

    dealt = db.execute(
        "SELECT 1 FROM conversations WHERE buyer_id = ? AND seller_id = ? AND last_message_at IS NOT NULL",
        (me["id"], seller["id"])).fetchone()
    if not dealt:
        raise ApiError(403, "You can only review sellers you've contacted about an item. "
                            "Message the seller from their listing first.")

    listing_id = None
    if data.get("listing_id") not in (None, ""):
        try:
            candidate = int(data["listing_id"])
        except (TypeError, ValueError):
            candidate = None
        if candidate and db.execute("SELECT 1 FROM listings WHERE id = ? AND seller_id = ?",
                                    (candidate, seller["id"])).fetchone():
            listing_id = candidate

    now = now_iso()
    reviewer_dept = f"{me['dept']}·Y{me['year']}"
    existing = db.execute(
        "SELECT id FROM reviews WHERE reviewer_id = ? AND seller_id = ? AND lower(product) = lower(?)",
        (me["id"], seller["id"], clean["product"])).fetchone()
    if existing:
        db.execute(
            """UPDATE reviews SET stars = ?, satisfaction = ?, comment = ?, reviewer_name = ?, reviewer_dept = ?,
                      listing_id = COALESCE(?, listing_id), updated_at = ? WHERE id = ?""",
            (clean["stars"], clean.get("satisfaction", ""), clean.get("comment", ""), me["name"], reviewer_dept,
             listing_id, now, existing["id"]))
        review_id, updated = existing["id"], True
    else:
        cur = db.execute(
            """INSERT INTO reviews (seller_id, reviewer_id, reviewer_name, reviewer_dept, listing_id, product, stars,
                                    satisfaction, comment, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (seller["id"], me["id"], me["name"], reviewer_dept, listing_id, clean["product"], clean["stars"],
             clean.get("satisfaction", ""), clean.get("comment", ""), now, now))
        review_id, updated = cur.lastrowid, False
    db.commit()
    return jsonify({"id": review_id, "updated": updated, "seller": {"id": seller["id"], "name": seller["name"]}}), \
        (200 if updated else 201)


@bp.delete("/<int:review_id>")
@login_required
def delete_review(review_id):
    db = get_db()
    row = db.execute("SELECT reviewer_id FROM reviews WHERE id = ?", (review_id,)).fetchone()
    if not row:
        raise ApiError(404, "Review not found.")
    if row["reviewer_id"] != g.user["id"] and g.user["role"] != "admin":
        raise ApiError(403, "You can only delete your own reviews.")
    db.execute("DELETE FROM reviews WHERE id = ?", (review_id,))
    if row["reviewer_id"] != g.user["id"]:
        audit.record(db, "review.delete", "review", review_id)
    db.commit()
    return jsonify({"ok": True})
