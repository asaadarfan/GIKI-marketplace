"""The functional requirements added in version 3: search filters (FR-14, FR-36), negotiable prices (FR-35),
30-day listings (FR-37, FR-38), weekly figures (FR-44), saved listings that are no longer available (FR-47),
and the upgrade of a version-2 database."""
import os
import sqlite3
from datetime import timedelta

import pytest
from conftest import ADMIN, ADMIN_PASSWORD, ASAAD, STUDENT2, USMAN, Client, listing_form, png_bytes, sql, with_images
from werkzeug.security import generate_password_hash

from backend import create_app
from backend.utils import iso, parse_iso, utcnow


def _ids(client, query):
    r = client.get("/api/listings?per_page=60&" + query)
    assert r.status_code == 200, r.get_json()
    return {l["id"] for l in r.get_json()["listings"]}


# ------------------------------------------------------------ FR-14, FR-36

def test_filters_combine_condition_price_and_pickup_location(login_as):
    c = login_as(STUDENT2)
    everything = c.get("/api/listings?per_page=60").get_json()["listings"]

    def expected(cond=None, lo=None, hi=None, spot=None):
        return {l["id"] for l in everything
                if (cond is None or l["condition"] == cond) and (lo is None or l["price"] >= lo)
                and (hi is None or l["price"] <= hi) and (spot is None or spot.lower() in [s.lower() for s in l["spots"]])}

    assert _ids(c, "condition=Good") == expected(cond="Good") != set()
    assert _ids(c, "min_price=500&max_price=2000") == expected(lo=500, hi=2000) != set()
    assert _ids(c, "spot=cafe") == expected(spot="Cafe") != set()  # case doesn't matter
    combined = _ids(c, "condition=Good&min_price=100&max_price=2000&spot=Cafe")
    assert combined == expected("Good", 100, 2000, "Cafe") and combined < expected(cond="Good")
    assert _ids(c, "spot=Nowhere") == set()


def test_bad_filters_are_refused(login_as):
    c = login_as(STUDENT2)
    r = c.get("/api/listings?min_price=3000&max_price=100")
    assert r.status_code == 400 and "minimum price" in r.get_json()["error"]
    assert c.get("/api/listings?condition=Broken").status_code == 400
    assert c.get("/api/listings?min_price=-5").status_code == 400
    assert c.get("/api/listings?min_price=700&max_price=700").status_code == 200  # an exact price is fine


# ------------------------------------------------------------ FR-35, FR-09, FR-37

def test_negotiable_flag_and_required_description(login_as):
    c = login_as(ASAAD)
    r = c.post("/api/listings", data=with_images(listing_form(negotiable="true"), png_bytes()))
    assert r.status_code == 201, r.get_json()
    listing = r.get_json()["listing"]
    assert listing["negotiable"] is True
    assert round((parse_iso(listing["expires_at"]) - utcnow()).total_seconds() / 86400) == 30
    # turning it off on edit
    form = dict(listing_form(), keep_images=f'[{listing["images"][0]["id"]}]')
    edited = c.put(f"/api/listings/{listing['id']}", data=form).get_json()["listing"]
    assert edited["negotiable"] is False
    # the description is required, and at least 10 characters
    for text in ("", "   ", "too short"):
        r = c.post("/api/listings", data=with_images(listing_form(description=text), png_bytes()))
        assert r.status_code == 400 and "description" in r.get_json()["fields"], text
    # a duration can no longer be chosen
    r = c.post("/api/listings", data=with_images(listing_form(duration="7"), png_bytes()))
    assert round((parse_iso(r.get_json()["listing"]["expires_at"]) - utcnow()).total_seconds() / 86400) == 30


def test_reserved_and_sold_listings_are_not_renewed(login_as):
    usman = login_as(USMAN)
    usman.post("/api/listings/1/reserve")
    assert usman.post("/api/listings/1/renew").status_code == 400
    usman.post("/api/listings/1/sold")
    assert usman.post("/api/listings/1/renew").status_code == 400


# ------------------------------------------------------------ FR-44

def test_weekly_figures_count_only_this_week(login_as, app):
    admin = login_as(ADMIN)
    before = admin.get("/api/admin/stats").get_json()
    week_start = parse_iso(before["week_start"])
    pkt = week_start + timedelta(hours=5)
    assert pkt.weekday() == 0 and (pkt.hour, pkt.minute) == (0, 0) and utcnow() - week_start < timedelta(days=7)
    # move everything seeded to last week, so the counts start at zero
    old = iso(week_start - timedelta(days=1))
    sql(app, "UPDATE users SET created_at = ?", (old,))
    sql(app, "UPDATE listings SET created_at = ?, sold_at = CASE WHEN sold_at IS NULL THEN NULL ELSE ? END", (old, old))
    assert admin.get("/api/admin/stats").get_json()["week"] == {"users": 0, "active_listings": 0, "sold_listings": 0}
    c = login_as(ASAAD)
    c.post("/api/listings", data=with_images(listing_form(), png_bytes()))
    usman = login_as(USMAN)
    usman.post("/api/listings/1/reserve")
    usman.post("/api/listings/1/sold")
    s = admin.get("/api/admin/stats").get_json()
    assert s["week"] == {"users": 0, "active_listings": 1, "sold_listings": 1}
    assert s["sold_listings"] == before["sold_listings"] + 1


# ------------------------------------------------------------ FR-47

def test_saved_listings_show_when_they_are_no_longer_available(login_as):
    student, usman, admin = login_as(STUDENT2), login_as(USMAN), login_as(ADMIN)
    for lid in (1, 2, 3):
        assert student.post(f"/api/listings/{lid}/save").status_code == 200

    def saved():
        return {l["id"]: l for l in student.get("/api/me/saved").get_json()["listings"]}

    assert all(l["available"] for l in saved().values())
    usman.post("/api/listings/1/reserve")
    assert saved()[1]["state"] == "reserved" and saved()[1]["available"] is True
    usman.post("/api/listings/1/sold")
    assert saved()[1]["state"] == "sold" and saved()[1]["available"] is False
    admin.post("/api/admin/listings/2/remove", {"reason": "Prohibited item"})
    assert saved()[2] == {"id": 2, "title": saved()[2]["title"], "icon": saved()[2]["icon"], "state": "unavailable",
                          "available": False, "is_saved": True}
    # the student can still take it off the list
    assert student.delete("/api/listings/2/save").status_code == 200
    assert set(saved()) == {1, 3}


# ------------------------------------------------------------ upgrading a version-2 database

@pytest.fixture
def v2(tmp_path):
    """A database as version 2 left it: demo people with @giki.edu.pk addresses, and reviews."""
    path = str(tmp_path / "live.db")
    db = sqlite3.connect(path)
    with open(os.path.join(os.path.dirname(__file__), "schema_v2.sql"), encoding="utf-8") as fh:
        db.executescript(fh.read())
    pw, now, later = generate_password_hash(ADMIN_PASSWORD), iso(utcnow()), iso(utcnow() + timedelta(days=9))
    for uid, email, name, role, demo in ((1, "admin@giki.edu.pk", "Admin", "admin", 1),
                                         (2, ASAAD, "Asaad Arfan", "user", 1),
                                         (3, "ajwa.aamir@giki.edu.pk", "Ajwa Aamir", "user", 1),
                                         (4, "yousaf.rehman@giki.edu.pk", "Yousaf Rehman", "moderator", 1),
                                         (5, "real@giki.edu.pk", "Real Student", "user", 0)):
        db.execute("INSERT INTO users (id, email, name, dept, year, password_hash, role, is_demo, created_at) "
                   "VALUES (?,?,?,'CS',3,?,?,?,?)", (uid, email, name, pw, role, demo, now))
    db.execute("INSERT INTO categories (name) VALUES ('Other')")
    db.execute("INSERT INTO sessions (token_hash, user_id, created_at, expires_at, last_seen_at) "
               "VALUES ('x', 3, ?, ?, ?)", (now, later, now))
    db.execute("""INSERT INTO listings (id, seller_id, title, description, price, category, condition, icon, spots,
                  status, duration_days, created_at, updated_at, expires_at)
                  VALUES (1, 3, 'Lamp', 'A desk lamp', 500, 'Other', 'Good', 'x', '["Cafe"]', 'sold', 14, ?, ?, ?)""",
               (now, now, later))
    for rid, reviewer, listing, stars, updated in ((1, 5, 1, 2, "2026-01-01T00:00:00Z"),
                                                   (2, 5, 1, 4, "2026-02-01T00:00:00Z"),  # same sale, newer
                                                   (3, None, None, 5, "2026-01-01T00:00:00Z")):
        db.execute("INSERT INTO reviews (id, seller_id, reviewer_id, reviewer_name, reviewer_dept, listing_id, product, "
                   "stars, comment, created_at, updated_at) VALUES (?,3,?,'Someone','CS·Y3',?,'Lamp',?,'ok',?,?)",
                   (rid, reviewer, listing, stars, updated, updated))
    db.execute("PRAGMA user_version = 2")
    db.commit()
    db.close()
    return path


def test_upgrade_from_version_2(v2, tmp_path):
    app = create_app({"DB_PATH": v2, "UPLOAD_DIR": str(tmp_path / "up"), "TESTING": True})
    assert sql(app, "PRAGMA user_version") == [(3,)] and sql(app, "PRAGMA foreign_key_check") == []
    assert sql(app, "SELECT id, email, role, password_hash = '!' FROM users ORDER BY id") == [
        (1, "admin@giki.edu.pk", "admin", 0), (2, ASAAD, "user", 0), (3, "ajwa.aamir@demo.invalid", "user", 1),
        (4, "yousaf.rehman@demo.invalid", "user", 1), (5, "real@giki.edu.pk", "user", 0)]
    assert sql(app, "SELECT COUNT(*) FROM sessions WHERE user_id = 3") == [(0,)]
    # the newest review of a sale is kept; one without a sale stays too
    assert sql(app, "SELECT id, listing_id, listing_title, rater_id, ratee_id, ratee_role, score FROM ratings "
                    "ORDER BY id") == [(2, 1, "Lamp", 5, 3, "seller", 4), (3, None, "Lamp", None, 3, "seller", 5)]
    assert sql(app, "SELECT name FROM sqlite_master WHERE name = 'reviews'") == []
    assert sql(app, "SELECT negotiable, duration_days FROM listings") == [(0, 30)]
    old = sqlite3.connect(v2 + ".before-v3")
    assert old.execute("SELECT COUNT(*) FROM reviews").fetchone() == (3,)
    old.close()
    # the freed addresses can sign up, the kept ones still sign in
    c = Client(app)
    assert c.post("/api/auth/login", {"email": "ajwa.aamir@demo.invalid", "password": ADMIN_PASSWORD}).status_code == 401
    c.login(ASAAD, ADMIN_PASSWORD)
    r = Client(app).post("/api/auth/register", {"name": "Ajwa Aamir", "email": "ajwa.aamir@giki.edu.pk", "dept": "CS",
                                                "year": 2, "password": "secret123", "accept_terms": True})
    assert r.status_code == 201, r.get_json()
    # a second start changes nothing
    create_app({"DB_PATH": v2, "UPLOAD_DIR": str(tmp_path / "up"), "TESTING": True})
    assert sql(app, "SELECT COUNT(*) FROM ratings") == [(2,)]
