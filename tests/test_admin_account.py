from conftest import ADMIN, STUDENT2, ALI, ASAAD, PASSWORD, USMAN, Client, listing_form, user_id


def test_admin_endpoints_require_admin(login_as, client):
    assert client.get("/api/admin/stats").status_code == 401
    assert login_as(ASAAD).get("/api/admin/stats").status_code == 403
    assert login_as(ASAAD).patch("/api/admin/users/2", {"status": "suspended"}).status_code == 403


def test_admin_stats_users_reports(login_as):
    admin = login_as(ADMIN)
    s = admin.get("/api/admin/stats").get_json()
    assert s["users"] == 16 and s["active_listings"] == 11 and s["sold_listings"] == 1 and s["open_reports"] == 1
    assert set(s["week"]) == {"users", "active_listings", "sold_listings"} and s["week_start"].endswith("T19:00:00Z")  # Monday 00:00 PKT
    users = admin.get("/api/admin/users?q=rehman").get_json()["users"]
    assert [u["email"] for u in users] == [ALI]
    reports = admin.get("/api/admin/reports").get_json()["reports"]
    assert len(reports) == 1 and reports[0]["listing"]["id"] == 8 and reports[0]["reporter"]["name"] == "Hamza Iqbal"


def test_admin_cannot_change_self(login_as):
    admin = login_as(ADMIN)
    me = admin.get("/api/auth/me").get_json()["user"]
    assert admin.patch(f"/api/admin/users/{me['id']}", {"role": "user"}).status_code == 400


def test_suspension_hides_listings(login_as, app):
    admin, asaad = login_as(ADMIN), login_as(ASAAD)
    usman, uid = login_as(USMAN), user_id(app, USMAN)
    assert admin.patch(f"/api/admin/users/{uid}", {"status": "suspended"}).status_code == 200
    assert usman.get("/api/auth/me").status_code == 401
    assert 1 not in [l["id"] for l in asaad.get("/api/listings").get_json()["listings"]]
    assert asaad.get("/api/listings/1").status_code == 404
    assert asaad.get(f"/api/users/{uid}").status_code == 404
    assert admin.get(f"/api/users/{uid}").status_code == 200
    # chats with a suspended user are read-only
    cid = [x for x in asaad.get("/api/conversations").get_json()["conversations"] if x["other"]["id"] == uid][0]["id"]
    assert asaad.post(f"/api/conversations/{cid}/messages", {"body": "hello?"}).status_code == 400
    assert admin.patch(f"/api/admin/users/{uid}", {"status": "active"}).status_code == 200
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
    r = admin.post(f"/api/admin/reports/{reports[0]['id']}", {"action": "uphold", "hide_listing": True,
                                                                    "note": "Item is gone"})
    assert r.status_code == 200
    assert admin.get("/api/admin/reports").get_json()["reports"] == []  # both upheld
    assert admin.get("/api/admin/listings?state=removed").get_json()["listings"][0]["id"] == 8
    assert admin.post(f"/api/admin/reports/{reports[0]['id']}", {"action": "dismiss", "note": "Changed my mind"}).status_code == 400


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
    a, b = login_as(STUDENT2), login_as(STUDENT2)
    assert a.post("/api/me/logout-others").get_json()["signed_out"] == 1
    assert a.get("/api/auth/me").status_code == 200 and b.get("/api/auth/me").status_code == 401
