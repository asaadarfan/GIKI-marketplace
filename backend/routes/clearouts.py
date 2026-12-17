"""/api/clear-outs — a seller's listings grouped under one tag and pickup period (FR-22)."""
from datetime import date

from flask import Blueprint, g, jsonify

from ..auth import login_required
from ..config import LIMITS
from ..db import get_db
from ..queries import LISTING_SELECT, PUBLICLY_VISIBLE, listing_json
from ..utils import ApiError, Validator, initials, json_body, now_iso, pk_date

bp = Blueprint("clearouts", __name__, url_prefix="/api/clear-outs")

SALE_SELECT = f"""
SELECT co.*, u.name AS seller_name, u.dept AS seller_dept, u.year AS seller_year, u.status AS seller_status,
       (SELECT COUNT(*) FROM listings l WHERE l.clear_out_id = co.id
          AND l.status IN ('active', 'reserved') AND {PUBLICLY_VISIBLE}) AS item_count
FROM clear_out_sales co JOIN users u ON u.id = co.seller_id
"""


def _sale_json(row):
    return {
        "id": row["id"], "tag": row["tag"], "pickup_start": row["pickup_start"], "pickup_end": row["pickup_end"],
        "ended": row["pickup_end"] < pk_date(), "item_count": row["item_count"],
        "is_owner": row["seller_id"] == g.user["id"],
        "seller": {"id": row["seller_id"], "name": row["seller_name"], "initials": initials(row["seller_name"]),
                   "dept": row["seller_dept"], "year": row["seller_year"]},
    }


def _fetch(db, sale_id, owner=False):
    row = db.execute(SALE_SELECT + " WHERE co.id = :id", {"id": sale_id, "now": now_iso()}).fetchone()
    if row is None or (row["seller_status"] != "active" and row["seller_id"] != g.user["id"]):
        raise ApiError(404, "Clear-out sale not found.")
    if owner and row["seller_id"] != g.user["id"]:
        raise ApiError(403, "Only the seller can do that.")
    return row


def _detail(db, sale_id):
    """The sale with its listings. Others see the public ones; the owner sees all."""
    row = _fetch(db, sale_id)
    data = _sale_json(row)
    where = "l.clear_out_id = :sale" + ("" if data["is_owner"] else f" AND {PUBLICLY_VISIBLE}")
    rows = db.execute(LISTING_SELECT + f" WHERE {where} ORDER BY l.created_at DESC, l.id DESC",
                      {"sale": sale_id, "uid": g.user["id"], "now": now_iso()}).fetchall()
    data["listings"] = [listing_json(r, g.user["id"]) for r in rows]
    return data


def _validate(db, sale_id=None):
    data = json_body()
    v = Validator(data)
    v.string("tag", "Tag", *LIMITS["clear_out_tag"])
    days = {}
    for field, label in (("pickup_start", "first pickup day"), ("pickup_end", "last pickup day")):
        try:
            days[field] = date.fromisoformat(data.get(field))
            v.clean[field] = days[field].isoformat()
        except (TypeError, ValueError):
            v.error(field, f"Please choose the {label}.")
    if len(days) == 2:
        if days["pickup_end"] < days["pickup_start"]:
            v.error("pickup_end", "The last pickup day can't be before the first.")
        elif v.clean["pickup_end"] < pk_date():
            v.error("pickup_end", "The pickup period is already over.")
        elif (days["pickup_end"] - days["pickup_start"]).days >= LIMITS["clear_out_days"]:
            v.error("pickup_end", f"A pickup period can last at most {LIMITS['clear_out_days']} days.")
    ids = data.get("listing_ids")
    if not isinstance(ids, list) or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
        v.error("listing_ids", "Invalid list of listings.")
    elif not ids:
        v.error("listing_ids", "Please choose at least one of your listings.")
    clean = v.check()

    # Only the seller's own visible listings (FR-22). Items sold since they were added may stay.
    allowed = {r["id"] for r in db.execute(
        "SELECT id FROM listings WHERE seller_id = ? AND (status = 'reserved' OR (status = 'active' "
        "AND expires_at > ?) OR clear_out_id = ?)", (g.user["id"], now_iso(), sale_id))}
    if not set(ids) <= allowed:
        raise ApiError(403, "You can only add your own visible listings.",
                       {"listing_ids": "You can only add your own visible listings."})
    return clean, sorted(set(ids))


def _set_listings(db, sale_id, ids):
    db.execute("UPDATE listings SET clear_out_id = NULL WHERE clear_out_id = ?", (sale_id,))
    db.executemany("UPDATE listings SET clear_out_id = ? WHERE id = ? AND seller_id = ?",
                   [(sale_id, i, g.user["id"]) for i in ids])


@bp.get("")
@login_required
def browse():
    """Current sales with something left to buy, and all of the caller's own."""
    db = get_db()
    params = {"now": now_iso(), "today": pk_date(), "me": g.user["id"]}
    current = db.execute(
        SALE_SELECT + " WHERE u.status = 'active' AND co.pickup_end >= :today AND item_count > 0 "
                      "ORDER BY co.pickup_end, co.id LIMIT 100", params).fetchall()
    mine = db.execute(SALE_SELECT + " WHERE co.seller_id = :me ORDER BY co.id DESC", params).fetchall()
    return jsonify({"sales": [_sale_json(r) for r in current], "mine": [_sale_json(r) for r in mine]})


@bp.get("/<int:sale_id>")
@login_required
def detail(sale_id):
    return jsonify({"sale": _detail(get_db(), sale_id)})


@bp.post("")
@login_required
def create():
    db = get_db()
    clean, ids = _validate(db)
    cur = db.execute("INSERT INTO clear_out_sales (seller_id, tag, pickup_start, pickup_end, created_at) "
                     "VALUES (?,?,?,?,?)",
                     (g.user["id"], clean["tag"], clean["pickup_start"], clean["pickup_end"], now_iso()))
    _set_listings(db, cur.lastrowid, ids)
    db.commit()
    return jsonify({"sale": _detail(db, cur.lastrowid)}), 201


@bp.put("/<int:sale_id>")
@login_required
def update(sale_id):
    db = get_db()
    _fetch(db, sale_id, owner=True)
    clean, ids = _validate(db, sale_id)
    db.execute("UPDATE clear_out_sales SET tag = ?, pickup_start = ?, pickup_end = ? WHERE id = ?",
               (clean["tag"], clean["pickup_start"], clean["pickup_end"], sale_id))
    _set_listings(db, sale_id, ids)
    db.commit()
    return jsonify({"sale": _detail(db, sale_id)})


@bp.delete("/<int:sale_id>")
@login_required
def delete(sale_id):
    """Ends the grouping only; the listings stay on the marketplace."""
    db = get_db()
    _fetch(db, sale_id, owner=True)
    db.execute("DELETE FROM clear_out_sales WHERE id = ?", (sale_id,))
    db.commit()
    return jsonify({"ok": True})
