"""/api/listings — browse, detail, create/edit, lifecycle, watchlist and reports."""
import json
import math
from datetime import timedelta

from flask import Blueprint, current_app, g, jsonify, request

from ..auth import is_staff, login_required
from ..config import CONDITIONS, LIMITS, REPORT_REASONS
from ..db import get_db
from ..images import delete_image_files, save_images
from ..moderation import report_reference
from ..queries import LISTING_SELECT, PUBLICLY_VISIBLE, fetch_listing, listing_images, listing_json
from ..utils import ApiError, Validator, check_not_prohibited, iso, json_body, like_pattern, now_iso, utcnow

bp = Blueprint("listings", __name__, url_prefix="/api/listings")

SORTS = {
    "newest": "l.created_at DESC, l.id DESC",
    "price_asc": "l.price ASC, l.id DESC",
    "price_desc": "l.price DESC, l.id DESC",
}


# ------------------------------------------------------------------ helpers

def _load(db, listing_id, *, owner=False, allow_removed=False):
    """Fetch a listing row visible to the current user, or raise 404/403."""
    row = fetch_listing(db, listing_id, g.user["id"], now_iso())
    if row is None:
        raise ApiError(404, "Listing not found.")
    is_owner = row["seller_id"] == g.user["id"]
    if not (is_owner or is_staff()):
        if row["state"] == "removed" or row["seller_status"] != "active":
            raise ApiError(404, "Listing not found.")
    if owner and not is_owner:
        raise ApiError(403, "Only the seller can do that.")
    if row["state"] == "removed" and not allow_removed:
        raise ApiError(403, "This listing was removed by a moderator.")
    return row


def _parse_json_field(raw, field, label):
    if raw is None or raw == "":
        return []
    if isinstance(raw, list):
        return raw
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        raise ApiError(400, f"Invalid {label}.", {field: f"Invalid {label}."})
    if not isinstance(value, list):
        raise ApiError(400, f"Invalid {label}.", {field: f"Invalid {label}."})
    return value


def _validate_spots(v, raw):
    spots = []
    if not isinstance(raw, list):
        v.error("spots", "Invalid meetup spots.")
        return spots
    lo, hi = LIMITS["spot"]
    seen = set()
    for item in raw:
        if not isinstance(item, str):
            v.error("spots", "Invalid meetup spot.")
            return []
        spot = " ".join("".join(ch for ch in item if ch >= " ").split())
        if not (lo <= len(spot) <= hi):
            v.error("spots", f"Each meetup spot must be {lo}-{hi} characters.")
            return []
        if spot.lower() in seen:
            continue
        seen.add(spot.lower())
        spots.append(spot)
    if not spots:
        v.error("spots", "Please select at least one meetup spot.")
    elif len(spots) > LIMITS["max_spots"]:
        v.error("spots", f"Choose at most {LIMITS['max_spots']} meetup spots.")
    else:
        v.clean["spots"] = spots
    return spots


def _category_icon(db, name):
    return db.execute("SELECT icon FROM categories WHERE name = ?", (name,)).fetchone()["icon"]


def _validate_listing_form(db, form, current_category=None):
    v = Validator(form)
    categories = [r["name"] for r in db.execute("SELECT name FROM categories WHERE active = 1 ORDER BY id")]
    if current_category and current_category not in categories:
        categories.append(current_category)  # an edit may keep a category that was deactivated since
    v.choice("category", "Category", categories)
    v.string("title", "Title", *LIMITS["title"])
    check_not_prohibited(v, "title")
    v.string("description", "Description", *LIMITS["description"], multiline=True)  # FR-09
    v.choice("condition", "Condition", CONDITIONS)
    v.integer("price", "Price", *LIMITS["price"])
    v.clean["negotiable"] = str(form.get("negotiable", "")).lower() in ("1", "true", "on", "yes")  # FR-35
    _validate_spots(v, _parse_json_field(form.get("spots"), "spots", "pickup locations"))
    return v


def _uploaded_files():
    files = [f for f in request.files.getlist("images") if f and f.filename]
    if len(files) > current_app.config["MAX_IMAGES"]:
        raise ApiError(400, f"You can upload at most {current_app.config['MAX_IMAGES']} photos.",
                       {"images": "Too many photos."})
    return files


def _detail_json(db, row):
    uid = g.user["id"]
    data = listing_json(row, uid, images=listing_images(db, row["id"]))
    if row["seller_phone"]:
        data["seller"]["phone"] = row["seller_phone"]
    if row["seller_id"] == uid:
        data["inquiries"] = db.execute(
            "SELECT COUNT(*) FROM conversations WHERE listing_id = ? AND last_message_at IS NOT NULL",
            (row["id"],)).fetchone()[0]
        data["conversation_id"] = None
    else:
        conv = db.execute("SELECT id FROM conversations WHERE listing_id = ? AND buyer_id = ?",
                          (row["id"], uid)).fetchone()
        data["conversation_id"] = conv["id"] if conv else None
        data["has_reported"] = db.execute(
            "SELECT 1 FROM reports WHERE listing_id = ? AND reporter_id = ? AND status = 'open'",
            (row["id"], uid)).fetchone() is not None
    return data


# ------------------------------------------------------------------ browse

@bp.get("")
@login_required
def browse():
    args = request.args
    db = get_db()
    params = {"uid": g.user["id"], "now": now_iso()}
    where = [PUBLICLY_VISIBLE]

    category = args.get("category", "").strip()
    if category and category != "All":
        if not db.execute("SELECT 1 FROM categories WHERE name = ?", (category,)).fetchone():
            raise ApiError(400, "Unknown category.")
        where.append("l.category = :category")
        params["category"] = category

    q = " ".join(args.get("q", "").split())[:100]
    if q:
        terms = q.split(" ")[:8]
        for i, term in enumerate(terms):
            key = f"q{i}"
            where.append(f"(l.title LIKE :{key} ESCAPE '\\' OR l.category LIKE :{key} ESCAPE '\\' "
                         f"OR l.description LIKE :{key} ESCAPE '\\')")
            params[key] = like_pattern(term)

    if args.get("available") in ("1", "true"):
        where.append("l.status = 'active'")

    condition = args.get("condition", "").strip()
    if condition:
        if condition not in CONDITIONS:
            raise ApiError(400, "Unknown condition.")
        where.append("l.condition = :condition")
        params["condition"] = condition

    spot = " ".join(args.get("spot", "").split())[:LIMITS["spot"][1]]
    if spot:  # pickup location (FR-36)
        where.append("EXISTS (SELECT 1 FROM json_each(l.spots) WHERE lower(json_each.value) = lower(:spot))")
        params["spot"] = spot

    for bound, op in (("min_price", ">="), ("max_price", "<=")):  # inclusive range (FR-14)
        raw = args.get(bound, "").strip()
        if raw:
            if not raw.isdigit():
                raise ApiError(400, "Price filters must be whole numbers.")
            where.append(f"l.price {op} :{bound}")
            params[bound] = int(raw)
    if "min_price" in params and "max_price" in params and params["min_price"] > params["max_price"]:
        raise ApiError(400, "The minimum price can't be higher than the maximum price.")

    sort = SORTS.get(args.get("sort", "newest"), SORTS["newest"])
    try:
        page = max(1, int(args.get("page", 1)))
        per_page = min(60, max(1, int(args.get("per_page", 24))))
    except ValueError:
        raise ApiError(400, "Invalid page.")

    where_sql = " AND ".join(where)
    total = db.execute(
        f"SELECT COUNT(*) FROM listings l JOIN users u ON u.id = l.seller_id WHERE {where_sql}", params
    ).fetchone()[0]
    params.update(limit=per_page, offset=(page - 1) * per_page)
    rows = db.execute(LISTING_SELECT + f" WHERE {where_sql} ORDER BY {sort} LIMIT :limit OFFSET :offset",
                      params).fetchall()
    return jsonify({
        "listings": [listing_json(r, g.user["id"]) for r in rows],
        "total": total, "page": page, "per_page": per_page,
        "pages": max(1, math.ceil(total / per_page)),
        "has_more": page * per_page < total,
    })


# ------------------------------------------------------------------ detail

@bp.get("/<int:listing_id>")
@login_required
def detail(listing_id):
    db = get_db()
    row = _load(db, listing_id, allow_removed=True)
    if row["seller_id"] != g.user["id"]:
        cur = db.execute("INSERT OR IGNORE INTO listing_views (listing_id, user_id) VALUES (?, ?)",
                         (listing_id, g.user["id"]))
        if cur.rowcount == 1:
            db.execute("UPDATE listings SET views = views + 1 WHERE id = ?", (listing_id,))
        db.commit()
        row = fetch_listing(db, listing_id, g.user["id"], now_iso())
    return jsonify({"listing": _detail_json(db, row)})


# ------------------------------------------------------------------ create / edit

@bp.post("")
@login_required
def create():
    db = get_db()
    v = _validate_listing_form(db, request.form)
    files = _uploaded_files()
    if not files:
        v.error("images", "Please add at least one photo.")
    acknowledged = g.user["prohibited_ack_at"] is not None or request.form.get("prohibited_ack") == "true"
    if not acknowledged and not v.errors:
        # Before a first listing the seller must have seen the list of prohibited items (SAF-01).
        v.error("prohibited_ack", "Please read the list of prohibited items before publishing your first listing.")
    clean = v.check()

    urls = save_images(files)
    try:
        now, days = utcnow(), current_app.config["LISTING_DAYS"]
        cur = db.execute(
            """INSERT INTO listings (seller_id, title, description, price, negotiable, category, condition, icon, spots,
                                     duration_days, created_at, updated_at, expires_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (g.user["id"], clean["title"], clean["description"], clean["price"], clean["negotiable"],
             clean["category"], clean["condition"], _category_icon(db, clean["category"]), json.dumps(clean["spots"]),
             days, iso(now), iso(now), iso(now + timedelta(days=days))),
        )
        listing_id = cur.lastrowid
        db.executemany("INSERT INTO listing_images (listing_id, url, position) VALUES (?,?,?)",
                       [(listing_id, url, i) for i, url in enumerate(urls)])
        db.execute("UPDATE users SET prohibited_ack_at = COALESCE(prohibited_ack_at, ?) WHERE id = ?",
                   (iso(now), g.user["id"]))
        db.commit()
    except Exception:
        db.rollback()
        delete_image_files(urls)
        raise
    row = fetch_listing(db, listing_id, g.user["id"], now_iso())
    return jsonify({"listing": _detail_json(db, row)}), 201


@bp.put("/<int:listing_id>")
@login_required
def update(listing_id):
    db = get_db()
    row = _load(db, listing_id, owner=True)
    v = _validate_listing_form(db, request.form, current_category=row["category"])
    keep_raw = _parse_json_field(request.form.get("keep_images"), "images", "photo list")
    existing = {img["id"]: img["url"] for img in listing_images(db, listing_id)}
    keep = []
    for item in keep_raw:
        try:
            image_id = int(item)
        except (TypeError, ValueError):
            raise ApiError(400, "Invalid photo list.", {"images": "Invalid photo list."})
        if image_id not in existing:
            raise ApiError(400, "One of the photos no longer exists. Reload the page and try again.",
                           {"images": "Unknown photo."})
        if image_id not in keep:
            keep.append(image_id)
    files = _uploaded_files()
    total = len(keep) + len(files)
    if total == 0:
        v.error("images", "Please keep or add at least one photo.")
    elif total > current_app.config["MAX_IMAGES"]:
        v.error("images", f"A listing can have at most {current_app.config['MAX_IMAGES']} photos.")
    clean = v.check()

    new_urls = save_images(files)
    removed_urls = [url for image_id, url in existing.items() if image_id not in keep]
    try:
        db.execute(
            """UPDATE listings SET title = ?, description = ?, price = ?, negotiable = ?, category = ?, condition = ?,
                                   icon = ?, spots = ?, updated_at = ? WHERE id = ?""",
            (clean["title"], clean["description"], clean["price"], clean["negotiable"], clean["category"],
             clean["condition"], _category_icon(db, clean["category"]), json.dumps(clean["spots"]), now_iso(),
             listing_id))
        db.execute("DELETE FROM listing_images WHERE listing_id = ?", (listing_id,))
        ordered = [existing[i] for i in keep] + new_urls
        db.executemany("INSERT INTO listing_images (listing_id, url, position) VALUES (?,?,?)",
                       [(listing_id, url, i) for i, url in enumerate(ordered)])
        db.commit()
    except Exception:
        db.rollback()
        delete_image_files(new_urls)
        raise
    delete_image_files(removed_urls)
    row = fetch_listing(db, listing_id, g.user["id"], now_iso())
    return jsonify({"listing": _detail_json(db, row)})


# ------------------------------------------------------------------ lifecycle

# The only changes an owner can make (FR-17). Sold is final (BR-04); an expired listing must be
# renewed first.
TRANSITIONS = {"active": ("reserved", "sold"), "reserved": ("active", "sold")}
STATE_NAMES = {"active": "available", "reserved": "reserved", "sold": "sold", "expired": "expired"}


def _change_state(listing_id, new):
    db = get_db()
    row = _load(db, listing_id, owner=True)
    state = row["state"]
    if new not in TRANSITIONS.get(state, ()):
        if state == new:
            raise ApiError(400, f"This listing is already {STATE_NAMES[state]}.")
        if state == "sold":
            raise ApiError(400, "Sold is final. Create a new listing if you want to sell the item again.")
        raise ApiError(400, f"An {STATE_NAMES[state]} listing can't be marked as {STATE_NAMES[new]}. Renew it first.")
    now = utcnow()
    expires_at, reminder = row["expires_at"], row["expiry_reminder_at"]
    if new == "active" and expires_at <= iso(now):
        # It passed its expiry date while reserved. Releasing it puts it back on sale, so it gets a new term.
        expires_at, reminder = iso(now + timedelta(days=current_app.config["LISTING_DAYS"])), None
    # The state is checked again in the UPDATE, so two simultaneous changes can't both win.
    changed = db.execute(
        "UPDATE listings SET status = ?, sold_at = ?, expires_at = ?, expiry_reminder_at = ?, updated_at = ? "
        "WHERE id = ? AND status = ?",
        (new, iso(now) if new == "sold" else None, expires_at, reminder, iso(now), listing_id, state)).rowcount
    if not changed:
        raise ApiError(409, "This listing was just changed. Reload the page and try again.")
    db.commit()
    return jsonify({"listing": _detail_json(db, fetch_listing(db, listing_id, g.user["id"], now_iso()))})


@bp.post("/<int:listing_id>/reserve")
@login_required
def reserve(listing_id):
    return _change_state(listing_id, "reserved")


@bp.post("/<int:listing_id>/release")
@login_required
def release(listing_id):
    return _change_state(listing_id, "active")


@bp.post("/<int:listing_id>/sold")
@login_required
def mark_sold(listing_id):
    return _change_state(listing_id, "sold")


@bp.post("/<int:listing_id>/renew")
@login_required
def renew(listing_id):
    """Keep a listing on the market for 30 more days from now, before or after it expires (FR-38, UR-21)."""
    db = get_db()
    row = _load(db, listing_id, owner=True)
    if row["state"] == "sold":
        raise ApiError(400, "Sold is final. Create a new listing if you want to sell the item again.")
    if row["state"] == "reserved":
        raise ApiError(400, "A reserved listing doesn't expire. Release it first if the buyer withdrew.")
    now, days = utcnow(), current_app.config["LISTING_DAYS"]
    db.execute(
        """UPDATE listings SET duration_days = ?, expires_at = ?, expiry_reminder_at = NULL, updated_at = ?
           WHERE id = ? AND status = 'active'""",
        (days, iso(now + timedelta(days=days)), iso(now), listing_id))
    db.commit()
    return jsonify({"listing": _detail_json(db, fetch_listing(db, listing_id, g.user["id"], now_iso()))})


@bp.delete("/<int:listing_id>")
@login_required
def delete(listing_id):
    db = get_db()
    _load(db, listing_id, owner=True, allow_removed=True)
    urls = [img["url"] for img in listing_images(db, listing_id)]
    db.execute("DELETE FROM listings WHERE id = ?", (listing_id,))
    db.commit()
    delete_image_files(urls)
    return jsonify({"ok": True})


# ------------------------------------------------------------------ watchlist

@bp.post("/<int:listing_id>/save")
@login_required
def save(listing_id):
    db = get_db()
    row = _load(db, listing_id)
    if row["seller_id"] == g.user["id"]:
        raise ApiError(400, "You can't save your own listing.")
    db.execute("INSERT OR IGNORE INTO saved_listings (user_id, listing_id, created_at) VALUES (?,?,?)",
               (g.user["id"], listing_id, now_iso()))
    db.commit()
    return jsonify({"saved": True})


@bp.delete("/<int:listing_id>/save")
@login_required
def unsave(listing_id):
    db = get_db()
    db.execute("DELETE FROM saved_listings WHERE user_id = ? AND listing_id = ?", (g.user["id"], listing_id))
    db.commit()
    return jsonify({"saved": False})


# ------------------------------------------------------------------ reports

@bp.post("/<int:listing_id>/report")
@login_required
def report(listing_id):
    db = get_db()
    row = _load(db, listing_id)
    if row["seller_id"] == g.user["id"]:
        raise ApiError(400, "You can't report your own listing.")
    v = Validator(json_body())
    v.choice("reason", "Reason", REPORT_REASONS)
    v.string("details", "Details", *LIMITS["report_details"], required=False, multiline=True)
    clean = v.check()
    if db.execute("SELECT 1 FROM reports WHERE listing_id = ? AND reporter_id = ? AND status = 'open'",
                  (listing_id, g.user["id"])).fetchone():
        raise ApiError(409, "You have already reported this listing. Our moderators are reviewing it.")
    cur = db.execute("INSERT INTO reports (kind, listing_id, listing_title, subject_user_id, reporter_id, reason, "
                     "details, created_at) VALUES ('listing',?,?,?,?,?,?,?)",
                     (listing_id, row["title"], row["seller_id"], g.user["id"], clean["reason"],
                      clean.get("details", ""), now_iso()))
    db.commit()
    return jsonify({"ok": True, "reference": report_reference(cur.lastrowid)}), 201
