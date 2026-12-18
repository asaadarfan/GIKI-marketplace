"""SQL fragments and row -> JSON serializers shared by several route modules."""
import json

from .utils import initials

# Ratings a user has received, aggregated once per query (FR-45).
_RATINGS = "(SELECT ratee_id, AVG(score) AS avg_score, COUNT(*) AS rating_count FROM ratings GROUP BY ratee_id)"

# Named parameters required: :now, :uid (current user id, or -1 for none).
LISTING_SELECT = f"""
SELECT l.*,
       CASE WHEN l.status = 'active' AND l.expires_at <= :now THEN 'expired' ELSE l.status END AS state,
       u.name AS seller_name, u.dept AS seller_dept, u.year AS seller_year, u.status AS seller_status,
       CASE WHEN u.phone_visible = 1 THEN u.phone END AS seller_phone,
       co.tag AS clear_out_tag, co.pickup_start, co.pickup_end,
       rs.avg_score AS seller_avg, COALESCE(rs.rating_count, 0) AS seller_ratings,
       (SELECT url FROM listing_images i WHERE i.listing_id = l.id ORDER BY i.position, i.id LIMIT 1) AS cover,
       EXISTS (SELECT 1 FROM saved_listings s WHERE s.listing_id = l.id AND s.user_id = :uid) AS is_saved
FROM listings l
JOIN users u ON u.id = l.seller_id
LEFT JOIN {_RATINGS} rs ON rs.ratee_id = l.seller_id
LEFT JOIN clear_out_sales co ON co.id = l.clear_out_id
"""

# Listings any signed-in user may see in public lists (browse, a seller's page).
PUBLICLY_VISIBLE = ("l.status IN ('active', 'reserved', 'sold') AND NOT (l.status = 'active' AND l.expires_at <= :now) "
                    "AND u.status = 'active'")


def rating(avg, count):
    return {"avg": round(float(avg), 1) if avg is not None and count else None, "count": int(count or 0)}


def listing_json(row, uid, images=None):
    data = {
        "id": row["id"],
        "title": row["title"],
        "description": row["description"],
        "price": row["price"],
        "negotiable": bool(row["negotiable"]),
        "category": row["category"],
        "condition": row["condition"],
        "icon": row["icon"],
        "spots": json.loads(row["spots"] or "[]"),
        "state": row["state"],
        "duration_days": row["duration_days"],
        "views": row["views"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "expires_at": row["expires_at"],
        "sold_at": row["sold_at"],
        "image": row["cover"],
        "is_saved": bool(row["is_saved"]),
        "is_owner": row["seller_id"] == uid,
        "seller": {
            "id": row["seller_id"],
            "name": row["seller_name"],
            "initials": initials(row["seller_name"]),
            "dept": row["seller_dept"],
            "year": row["seller_year"],
            "rating": rating(row["seller_avg"], row["seller_ratings"]),
        },
    }
    if row["clear_out_id"] is not None:
        data["clear_out"] = {"id": row["clear_out_id"], "tag": row["clear_out_tag"],
                             "pickup_start": row["pickup_start"], "pickup_end": row["pickup_end"]}
    if row["state"] == "removed" and row["seller_id"] == uid:
        data["removed_reason"] = row["removed_reason"] or ""
    if images is not None:
        data["images"] = [{"id": img["id"], "url": img["url"]} for img in images]
    return data


def fetch_listing(db, listing_id, uid, now):
    return db.execute(LISTING_SELECT + " WHERE l.id = :id",
                      {"id": listing_id, "uid": uid, "now": now}).fetchone()


def listing_images(db, listing_id):
    return db.execute("SELECT id, url FROM listing_images WHERE listing_id = ? ORDER BY position, id",
                      (listing_id,)).fetchall()


def user_json(row, private=False):
    """Public profile fields; `private` adds what only the user themself and admins see."""
    data = {
        "id": row["id"],
        "name": row["name"],
        "initials": initials(row["name"]),
        "dept": row["dept"],
        "year": row["year"],
        "bio": row["bio"],
        "role": row["role"],
        "created_at": row["created_at"],
    }
    if row["phone"] and row["phone_visible"]:  # only if the user chose to show it (FR-21, FR-27)
        data["phone"] = row["phone"]
    if private:
        data["email"] = row["email"]
        data["status"] = row["status"]
    return data


def user_stats(db, user_id, now):
    r = db.execute("SELECT AVG(score) AS a, COUNT(*) AS c FROM ratings WHERE ratee_id = ?", (user_id,)).fetchone()
    counts = db.execute(
        """SELECT
             SUM(CASE WHEN status = 'reserved' OR (status = 'active' AND expires_at > ?) THEN 1 ELSE 0 END) AS active,
             SUM(CASE WHEN status = 'sold' THEN 1 ELSE 0 END) AS sold
           FROM listings WHERE seller_id = ?""", (now, user_id)).fetchone()
    return {
        "rating": rating(r["a"], r["c"]),
        "active_listings": int(counts["active"] or 0),
        "sold_count": int(counts["sold"] or 0),
    }
