import os

from datetime import timedelta

from backend.utils import iso, parse_iso, utcnow
from conftest import STUDENT2, ASAAD, HAMZA, USMAN, listing_form, png_bytes, sql, with_images


def test_browse_requires_login(client):
    assert client.get("/api/listings").status_code == 401


def test_browse_defaults(login_as):
    c = login_as(ASAAD)
    r = c.get("/api/listings").get_json()
    assert r["total"] == 12 and len(r["listings"]) == 12 and r["has_more"] is False
    first = r["listings"][0]
    assert {"id", "title", "price", "image", "seller", "state", "is_saved", "is_owner", "spots"} <= set(first)
    created = [l["created_at"] for l in r["listings"]]
    assert created == sorted(created, reverse=True)
    sold = [l for l in r["listings"] if l["state"] == "sold"]
    assert len(sold) == 1 and sold[0]["title"].startswith("USB-C")


def test_browse_filters_sort_and_pagination(login_as):
    c = login_as(ASAAD)
    r = c.get("/api/listings?category=Textbooks").get_json()
    assert r["total"] == 3 and all(l["category"] == "Textbooks" for l in r["listings"])
    r = c.get("/api/listings?q=keyboard").get_json()
    assert [l["title"] for l in r["listings"]] == ["Mechanical Keyboard TKL"]
    r = c.get("/api/listings?q=linear%20algebra").get_json()
    assert r["total"] == 1
    r = c.get("/api/listings?sort=price_asc").get_json()
    prices = [l["price"] for l in r["listings"]]
    assert prices == sorted(prices)
    r = c.get("/api/listings?sort=price_desc").get_json()
    assert [l["price"] for l in r["listings"]] == sorted(prices, reverse=True)
    r = c.get("/api/listings?available=1").get_json()
    assert r["total"] == 11 and all(l["state"] == "active" for l in r["listings"])
    r = c.get("/api/listings?per_page=5&page=1").get_json()
    assert len(r["listings"]) == 5 and r["has_more"] and r["pages"] == 3
    r3 = c.get("/api/listings?per_page=5&page=3").get_json()
    assert len(r3["listings"]) == 2 and not r3["has_more"]
    assert c.get("/api/listings?category=Nope").status_code == 400


def test_search_wildcards_are_literal(login_as):
    c = login_as(ASAAD)
    assert c.get("/api/listings?q=%25").get_json()["total"] == 0
    assert c.get("/api/listings?q=_").get_json()["total"] == 0


def test_detail_and_unique_views(login_as):
    asaad, ajwa, usman = login_as(ASAAD), login_as(STUDENT2), login_as(USMAN)
    base = usman.get("/api/listings/1").get_json()["listing"]
    assert base["is_owner"] and base["views"] == 34
    v1 = asaad.get("/api/listings/1").get_json()["listing"]["views"]
    v2 = asaad.get("/api/listings/1").get_json()["listing"]["views"]
    v3 = ajwa.get("/api/listings/1").get_json()["listing"]["views"]
    assert (v1, v2, v3) == (35, 35, 36)
    assert usman.get("/api/listings/1").get_json()["listing"]["views"] == 36
    d = asaad.get("/api/listings/1").get_json()["listing"]
    assert d["images"][0]["url"] == "/images/Calculus_textbook.jpeg"
    assert d["conversation_id"] is not None  # seeded chat
    assert asaad.get("/api/listings/999").status_code == 404


def test_create_listing_with_photos(login_as, app):
    c = login_as(ASAAD)
    form = with_images(listing_form(), png_bytes(), png_bytes((0, 0, 255), (2000, 1000)))
    r = c.post("/api/listings", data=form)
    assert r.status_code == 201, r.get_json()
    l = r.get_json()["listing"]
    assert l["title"] == "Test Headphones" and l["price"] == 1500 and l["icon"] == "💻"
    assert l["spots"] == ["Cafe", "TUC"] and l["state"] == "active" and l["is_owner"]
    assert len(l["images"]) == 2 and all(i["url"].startswith("/uploads/") and i["url"].endswith(".jpg") for i in l["images"])
    # the image was re-encoded and size-capped, and is served
    img = c.get(l["images"][1]["url"])
    assert img.status_code == 200 and img.data[:2] == b"\xff\xd8"
    from PIL import Image
    import io
    assert max(Image.open(io.BytesIO(img.data)).size) <= 1200
    # it shows up in browse and on the profile
    assert c.get("/api/listings").get_json()["total"] == 13
    me = c.get("/api/auth/me").get_json()["user"]
    mine = c.get(f"/api/users/{me['id']}/listings").get_json()["listings"]
    assert [x["id"] for x in mine] == [l["id"]]


def test_create_listing_validation(login_as):
    c = login_as(ASAAD)
    r = c.post("/api/listings", data=listing_form(category="Cars", title="ab", price="-5", condition="Meh",
                                                  spots='["Cafe","TUC","Lab Block","Hostel C"]', description=""))
    assert r.status_code == 400
    assert {"category", "title", "description", "price", "condition", "spots", "images"} <= set(r.get_json()["fields"])
    for fmt in ("GIF", "WEBP", "BMP"):  # JPEG and PNG only (FR-10)
        r = c.post("/api/listings", data=with_images(listing_form(), png_bytes(fmt=fmt)))
        assert r.status_code == 400 and "JPEG or PNG" in r.get_json()["fields"]["images"], fmt
    r = c.post("/api/listings", data=with_images(listing_form(spots="[]"), png_bytes()))
    assert r.status_code == 400 and "spots" in r.get_json()["fields"]
    r = c.post("/api/listings", data=with_images(listing_form(price="12.5"), png_bytes()))
    assert r.status_code == 400 and "price" in r.get_json()["fields"]
    r = c.post("/api/listings", data=with_images(listing_form(), b"this is not an image at all"))
    assert r.status_code == 400 and "images" in r.get_json()["fields"]
    r = c.post("/api/listings", data=with_images(listing_form(), *[png_bytes()] * 6))
    assert r.status_code == 400
    assert c.get("/api/listings").get_json()["total"] == 12  # nothing was created


def test_edit_listing_photos_and_permissions(login_as, app):
    c = login_as(ASAAD)
    l = c.post("/api/listings", data=with_images(listing_form(), png_bytes(), png_bytes((0, 255, 0)))).get_json()["listing"]
    first, second = l["images"]
    upload_dir = app.config["UPLOAD_DIR"]
    first_path = os.path.join(upload_dir, os.path.basename(first["url"]))
    assert os.path.exists(first_path)
    form = with_images(listing_form(title="Edited Title", category="Other", price="999"), png_bytes((9, 9, 9)))
    form["keep_images"] = f'[{second["id"]}]'
    r = c.put(f"/api/listings/{l['id']}", data=form)
    assert r.status_code == 200, r.get_json()
    e = r.get_json()["listing"]
    assert e["title"] == "Edited Title" and e["price"] == 999 and e["icon"] == "📦"
    assert e["images"][0]["url"] == second["url"] and len(e["images"]) == 2
    assert not os.path.exists(first_path)  # removed photo deleted from disk
    # keeping no photos and adding none is rejected
    r = c.put(f"/api/listings/{l['id']}", data=dict(listing_form(), keep_images="[]"))
    assert r.status_code == 400 and "images" in r.get_json()["fields"]
    # someone else's photo id is rejected
    r = c.put(f"/api/listings/{l['id']}", data=dict(listing_form(), keep_images="[1]"))
    assert r.status_code == 400
    # other users can't edit
    other = login_as(STUDENT2)
    r = other.put(f"/api/listings/{l['id']}", data=dict(listing_form(), keep_images=f'[{second["id"]}]'))
    assert r.status_code == 403


def _days_left(listing):
    return round((parse_iso(listing["expires_at"]) - utcnow()).total_seconds() / 86400)


def test_renew_expired_and_delete(login_as, app):
    c = login_as(ASAAD)
    l = c.post("/api/listings", data=with_images(listing_form(), png_bytes())).get_json()["listing"]
    lid = l["id"]
    assert l["negotiable"] is False and _days_left(l) == 30
    # a live listing can be renewed before it expires: another 30 days from today (FR-38)
    sql(app, "UPDATE listings SET expires_at = ? WHERE id = ?", (iso(utcnow() + timedelta(days=2)), lid))
    assert _days_left(c.post(f"/api/listings/{lid}/renew").get_json()["listing"]) == 30
    sql(app, "UPDATE listings SET expires_at = '2000-01-01T00:00:00Z' WHERE id = ?", (lid,))
    assert c.get(f"/api/listings/{lid}").get_json()["listing"]["state"] == "expired"
    assert lid not in [x["id"] for x in c.get("/api/listings?per_page=60").get_json()["listings"]]
    other = login_as(STUDENT2)
    assert other.get(f"/api/listings/{lid}").get_json()["listing"]["state"] == "expired"
    assert other.post(f"/api/listings/{lid}/renew").status_code == 403
    renewed = c.post(f"/api/listings/{lid}/renew").get_json()["listing"]
    assert renewed["state"] == "active" and _days_left(renewed) == 30
    # delete removes the row and the photo file
    path = os.path.join(app.config["UPLOAD_DIR"], os.path.basename(l["images"][0]["url"]))
    assert os.path.exists(path)
    assert other.delete(f"/api/listings/{lid}").status_code == 403
    assert c.delete(f"/api/listings/{lid}").status_code == 200
    assert not os.path.exists(path)
    assert c.get(f"/api/listings/{lid}").status_code == 404


def test_save_and_unsave(login_as):
    c = login_as(ASAAD)
    assert c.post("/api/listings/3/save").get_json() == {"saved": True}
    assert c.post("/api/listings/3/save").status_code == 200  # idempotent
    assert c.get("/api/listings/3").get_json()["listing"]["is_saved"] is True
    saved = c.get("/api/me/saved").get_json()["listings"]
    assert [l["id"] for l in saved] == [3]
    assert c.delete("/api/listings/3/save").get_json() == {"saved": False}
    assert c.get("/api/me/saved").get_json()["listings"] == []
    usman = login_as(USMAN)
    assert usman.post("/api/listings/1/save").status_code == 400  # own listing
    # saved lists are per user
    c.post("/api/listings/4/save")
    assert login_as(STUDENT2).get("/api/me/saved").get_json()["listings"] == []


def test_report_listing(login_as):
    c = login_as(ASAAD)
    r = c.post("/api/listings/2/report", {"reason": "Scam / Fake listing", "details": "Looks fake"})
    assert r.status_code == 201
    assert c.post("/api/listings/2/report", {"reason": "Scam / Fake listing"}).status_code == 409
    assert c.get("/api/listings/2").get_json()["listing"]["has_reported"] is True
    assert c.post("/api/listings/2/report", {"reason": "Because"}).status_code in (400, 409)
    assert login_as(STUDENT2).post("/api/listings/2/report", {"reason": "Nope"}).status_code == 400
    assert login_as(HAMZA).post("/api/listings/5/report", {"reason": "Already sold"}).status_code == 400  # own


def test_owner_sees_all_states_others_see_public(login_as):
    hamza = login_as(HAMZA)
    me = hamza.get("/api/auth/me").get_json()["user"]
    assert me["sold_count"] == 1 and me["active_listings"] == 0
    own = hamza.get(f"/api/users/{me['id']}/listings").get_json()["listings"]
    assert [l["state"] for l in own] == ["sold"]
    public = login_as(ASAAD).get(f"/api/users/{me['id']}/listings").get_json()["listings"]
    assert [l["state"] for l in public] == ["sold"]
