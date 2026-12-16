import os

from conftest import ADMIN, AJWA, ALI, ASAAD, PASSWORD, USMAN, Client, listing_form, png_bytes, with_images


def test_admin_endpoints_require_admin(login_as, client):
    assert client.get("/api/admin/stats").status_code == 401
    assert login_as(ASAAD).get("/api/admin/stats").status_code == 403
    assert login_as(ASAAD).patch("/api/admin/users/2", {"status": "suspended"}).status_code == 403


def test_admin_stats_users_reports(login_as):
    admin = login_as(ADMIN)
    s = admin.get("/api/admin/stats").get_json()
    assert s["users"] == 17 and s["active_listings"] == 11 and s["sold_listings"] == 1 and s["open_reports"] == 1
    users = admin.get("/api/admin/users?q=rehman").get_json()["users"]
    assert sorted(u["email"] for u in users) == [ALI, "yousaf.rehman@giki.edu.pk"]
    reports = admin.get("/api/admin/reports").get_json()["reports"]
    assert len(reports) == 1 and reports[0]["listing"]["id"] == 8 and reports[0]["reporter"]["name"] == "Ajwa Aamir"


def test_admin_cannot_change_self(login_as):
    admin = login_as(ADMIN)
    me = admin.get("/api/auth/me").get_json()["user"]
    assert admin.patch(f"/api/admin/users/{me['id']}", {"role": "user"}).status_code == 400


def test_suspension_hides_listings(login_as):
    admin, asaad = login_as(ADMIN), login_as(ASAAD)
    usman = login_as(USMAN)
    assert admin.patch("/api/admin/users/6", {"status": "suspended"}).status_code == 200
    assert usman.get("/api/auth/me").status_code == 401
    assert 1 not in [l["id"] for l in asaad.get("/api/listings").get_json()["listings"]]
    assert asaad.get("/api/listings/1").status_code == 404
    assert asaad.get("/api/users/6").status_code == 404
    assert admin.get("/api/users/6").status_code == 200
    # chats with a suspended user are read-only
    cid = asaad.get("/api/conversations").get_json()["conversations"][0]["id"]
    assert asaad.post(f"/api/conversations/{cid}/messages", {"body": "hello?"}).status_code == 400
    assert admin.patch("/api/admin/users/6", {"status": "active"}).status_code == 200
    assert 1 in [l["id"] for l in asaad.get("/api/listings").get_json()["listings"]]


def test_remove_and_restore_listing(login_as):
    admin, asaad, usman = login_as(ADMIN), login_as(ASAAD), login_as(USMAN)
    assert admin.post("/api/admin/listings/1/remove", {"reason": ""}).status_code == 400
    assert admin.post("/api/admin/listings/1/remove", {"reason": "Prohibited item"}).status_code == 200
    assert asaad.get("/api/listings/1").status_code == 404
    own = usman.get("/api/listings/1").get_json()["listing"]
    assert own["state"] == "removed" and own["removed_reason"] == "Prohibited item"
    assert usman.post("/api/listings/1/sold").status_code == 403
    assert usman.put("/api/listings/1", data=dict(listing_form(), keep_images="[1]")).status_code == 403
    assert admin.post("/api/admin/listings/1/restore").get_json()["status"] == "active"
    assert asaad.get("/api/listings/1").status_code == 200


def test_resolve_report_with_removal(login_as):
    admin = login_as(ADMIN)
    login_as(ASAAD).post("/api/listings/8/report", {"reason": "Already sold"})
    reports = admin.get("/api/admin/reports").get_json()["reports"]
    assert len(reports) == 2
    r = admin.post(f"/api/admin/reports/{reports[0]['id']}", {"action": "resolve", "remove_listing": True})
    assert r.status_code == 200
    assert admin.get("/api/admin/reports").get_json()["reports"] == []  # both resolved
    assert admin.get("/api/admin/listings?state=removed").get_json()["listings"][0]["id"] == 8
    assert admin.post(f"/api/admin/reports/{reports[0]['id']}", {"action": "dismiss"}).status_code == 400


def test_dismiss_report(login_as):
    admin = login_as(ADMIN)
    rid = admin.get("/api/admin/reports").get_json()["reports"][0]["id"]
    assert admin.post(f"/api/admin/reports/{rid}", {"action": "dismiss", "note": "Fine"}).status_code == 200
    done = admin.get("/api/admin/reports?status=dismissed").get_json()["reports"][0]
    assert done["resolution_note"] == "Fine" and done["resolver_name"] == "Marketplace Admin"


def test_update_profile(login_as):
    c = login_as(ASAAD)
    r = c.patch("/api/me", {"name": "Asaad A. Arfan", "dept": "EE", "year": 4, "bio": "Selling textbooks\nmost weekends"})
    assert r.status_code == 200
    u = r.get_json()["user"]
    assert (u["name"], u["dept"], u["year"], u["bio"]) == ("Asaad A. Arfan", "EE", 4, "Selling textbooks\nmost weekends")
    assert c.patch("/api/me", {"dept": "Nope"}).status_code == 400
    assert c.patch("/api/me", {}).status_code == 400
    assert c.patch("/api/me", {"name": "x"}).status_code == 400


def test_change_password(login_as, app):
    c = login_as(ASAAD)
    other = login_as(ASAAD)
    assert c.post("/api/me/password", {"current_password": "wrong", "new_password": "fresh1234"}).status_code == 400
    assert c.post("/api/me/password", {"current_password": PASSWORD, "new_password": PASSWORD}).status_code == 400
    r = c.post("/api/me/password", {"current_password": PASSWORD, "new_password": "fresh1234", "confirm_password": "fresh1234"})
    assert r.status_code == 200
    assert c.get("/api/auth/me").status_code == 200       # this session stays
    assert other.get("/api/auth/me").status_code == 401   # others are signed out
    assert Client(app).post("/api/auth/login", {"email": ASAAD, "password": PASSWORD}).status_code == 401
    Client(app).login(ASAAD, "fresh1234")


def test_logout_other_sessions(login_as):
    a, b = login_as(AJWA), login_as(AJWA)
    assert a.post("/api/me/logout-others").get_json()["signed_out"] == 1
    assert a.get("/api/auth/me").status_code == 200 and b.get("/api/auth/me").status_code == 401


def test_delete_account_cascades(login_as, app):
    c = login_as(ASAAD)
    l = c.post("/api/listings", data=with_images(listing_form(), png_bytes())).get_json()["listing"]
    path = os.path.join(app.config["UPLOAD_DIR"], os.path.basename(l["images"][0]["url"]))
    c.post("/api/reviews", {"seller_email": USMAN, "product": "Calculus", "stars": 5})
    assert c.delete("/api/me", {"password": "wrong"}).status_code == 400
    assert c.delete("/api/me", {"password": PASSWORD}).status_code == 200
    assert not os.path.exists(path)
    assert c.get("/api/auth/me").status_code == 401
    assert Client(app).post("/api/auth/login", {"email": ASAAD, "password": PASSWORD}).status_code == 401
    usman = login_as(USMAN)
    assert usman.get(f"/api/listings/{l['id']}").status_code == 404
    assert usman.get("/api/conversations").get_json()["conversations"] == []
    # the review they wrote stays, detached from the account
    revs = usman.get("/api/users/6/reviews").get_json()["reviews"]
    kept = [r for r in revs if r["from"] == "Asaad Arfan"]
    assert len(kept) == 1 and kept[0]["is_mine"] is False


def test_last_admin_cannot_delete_account(login_as):
    admin = login_as(ADMIN)
    r = admin.delete("/api/me", {"password": "Admin@2024"})
    assert r.status_code == 400 and "only admin" in r.get_json()["error"]
