from conftest import ADMIN, ASAAD, PASSWORD, Client


def test_me_requires_login(client):
    r = client.get("/api/auth/me")
    assert r.status_code == 401
    assert r.get_json()["error"]


def test_login_success_sets_httponly_cookie(client):
    r = client.post("/api/auth/login", {"email": "  Asaad.Arfan@GIKI.edu.pk ", "password": PASSWORD})
    assert r.status_code == 200
    user = r.get_json()["user"]
    assert user["email"] == ASAAD and user["name"] == "Asaad Arfan" and user["initials"] == "AA"
    assert "password_hash" not in user
    cookie = r.headers["Set-Cookie"]
    assert "giki_session=" in cookie and "HttpOnly" in cookie and "SameSite=Lax" in cookie
    me = client.get("/api/auth/me").get_json()["user"]
    assert me["id"] == user["id"]
    assert me["rating"] == {"avg": 4.7, "count": 3}


def test_session_cookie_without_remember_is_browser_session(client):
    r = client.post("/api/auth/login", {"email": ASAAD, "password": PASSWORD, "remember": False})
    assert r.status_code == 200
    assert "Max-Age" not in r.headers["Set-Cookie"] and "Expires" not in r.headers["Set-Cookie"]


def test_login_wrong_password_and_unknown_email(client):
    r = client.post("/api/auth/login", {"email": ASAAD, "password": "wrong-pass1"})
    assert r.status_code == 401 and r.get_json()["error"] == "Incorrect email or password."
    r = client.post("/api/auth/login", {"email": "nobody@giki.edu.pk", "password": "whatever1"})
    assert r.status_code == 401 and r.get_json()["error"] == "Incorrect email or password."


def test_login_missing_fields(client):
    r = client.post("/api/auth/login", {})
    assert r.status_code == 400
    assert set(r.get_json()["fields"]) == {"email", "password"}


def test_login_throttle(client):
    for _ in range(3):
        assert client.post("/api/auth/login", {"email": ASAAD, "password": "bad-pass1"}).status_code == 401
    r = client.post("/api/auth/login", {"email": ASAAD, "password": PASSWORD})
    assert r.status_code == 429
    assert "Too many" in r.get_json()["error"]


def test_logout_revokes_session(client):
    client.login(ASAAD)
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_csrf_header_required_for_mutations(app):
    raw = app.test_client()
    r = raw.post("/api/auth/login", json={"email": ASAAD, "password": PASSWORD})
    assert r.status_code == 403
    # GETs don't need it
    assert raw.get("/api/meta").status_code == 200


def test_register_and_auto_login(client):
    r = client.post("/api/auth/register", {
        "name": "  New   Student ", "email": "New.Student@giki.edu.pk", "dept": "EE", "year": "2",
        "password": "secret123", "confirm_password": "secret123"})
    assert r.status_code == 201, r.get_json()
    u = r.get_json()["user"]
    assert u["name"] == "New Student" and u["email"] == "new.student@giki.edu.pk" and u["year"] == 2
    assert u["role"] == "user"
    assert client.get("/api/auth/me").status_code == 200
    # duplicate (case-insensitive)
    other = Client(client.c.application)
    r = other.post("/api/auth/register", {"name": "X Y", "email": "NEW.student@giki.edu.pk", "dept": "EE",
                                          "year": 2, "password": "secret123"})
    assert r.status_code == 409


def test_register_validation(client):
    r = client.post("/api/auth/register", {"name": "A", "email": "a@gmail.com", "dept": "XX", "year": 9,
                                           "password": "short", "confirm_password": "nope"})
    assert r.status_code == 400
    fields = r.get_json()["fields"]
    assert {"name", "email", "dept", "year", "password"} <= set(fields)
    assert "giki.edu.pk" in fields["email"]
    r = client.post("/api/auth/register", {"name": "Good Name", "email": "ok.user@giki.edu.pk", "dept": "CS",
                                           "year": 1, "password": "lettersonly", "confirm_password": "lettersonly"})
    assert r.status_code == 400 and "number" in r.get_json()["fields"]["password"]
    r = client.post("/api/auth/register", {"name": "Good Name", "email": "ok.user@giki.edu.pk", "dept": "CS",
                                           "year": 1, "password": "abc12345", "confirm_password": "abc12346"})
    assert r.status_code == 400 and "confirm_password" in r.get_json()["fields"]


def test_forgot_and_reset_password(client, app):
    other = Client(app)
    other.login(ASAAD)
    r = client.post("/api/auth/forgot", {"email": ASAAD})
    assert r.status_code == 200
    url = r.get_json()["dev_reset_url"]
    token = url.split("token=")[1]
    assert client.get("/api/auth/reset?token=" + token).get_json()["email"] == ASAAD
    r = client.post("/api/auth/reset", {"token": token, "password": "newpass99", "confirm_password": "newpass99"})
    assert r.status_code == 200
    # existing sessions are revoked, the token is single use, old password is dead
    assert other.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/reset", {"token": token, "password": "another99"}).status_code == 400
    assert client.post("/api/auth/login", {"email": ASAAD, "password": PASSWORD}).status_code == 401
    client.login(ASAAD, "newpass99")


def test_forgot_unknown_email_reveals_nothing(client):
    r = client.post("/api/auth/forgot", {"email": "ghost@giki.edu.pk"})
    assert r.status_code == 200
    body = r.get_json()
    assert "dev_reset_url" not in body and body["ok"] is True


def test_reset_with_bad_token(client):
    assert client.get("/api/auth/reset?token=garbage").status_code == 400
    assert client.post("/api/auth/reset", {"token": "garbage", "password": "newpass99"}).status_code == 400


def test_dev_mode_off_hides_reset_link(app):
    app.config["DEV_MODE"] = False
    c = Client(app)
    r = c.post("/api/auth/forgot", {"email": ASAAD})
    assert r.status_code == 200 and "dev_reset_url" not in r.get_json()


def test_suspended_user_cannot_sign_in(app, login_as):
    victim = login_as("ajwa.aamir@giki.edu.pk")
    admin = login_as(ADMIN)
    uid = victim.get("/api/auth/me").get_json()["user"]["id"]
    assert admin.patch(f"/api/admin/users/{uid}", {"status": "suspended"}).status_code == 200
    assert victim.get("/api/auth/me").status_code == 401
    r = Client(app).post("/api/auth/login", {"email": "ajwa.aamir@giki.edu.pk", "password": PASSWORD})
    assert r.status_code == 403 and "suspended" in r.get_json()["error"]
