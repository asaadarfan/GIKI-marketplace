import re

from conftest import ADMIN, ASAAD, PASSWORD, Client, sql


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
    assert me["rating"] == {"avg": 4.8, "count": 4}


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
    # the tests lock after 3 failures; an unknown email answers exactly like a real account
    for email in (ASAAD, "ghost.person@giki.edu.pk"):
        codes = [client.post("/api/auth/login", {"email": email, "password": "bad-pass1"}).status_code for _ in range(3)]
        assert codes == [401, 401, 429], email
        r = client.post("/api/auth/login", {"email": email, "password": PASSWORD})
        assert r.status_code == 429 and "Too many" in r.get_json()["error"] and r.get_json()["locked"] is True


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


def _wrong(code):
    return "000000" if code != "000000" else "111111"


def test_forgot_and_reset_password(client, app):
    other = Client(app)
    other.login(ASAAD)
    r = client.post("/api/auth/forgot", {"email": ASAAD})
    assert r.status_code == 200
    body = r.get_json()
    assert body["expires_minutes"] == 15 and re.fullmatch(r"\d{6}", body["dev_code"])
    rid, code = body["reset_id"], body["dev_code"]
    r = client.post("/api/auth/reset", {"reset_id": rid, "code": _wrong(code), "password": "newpass99"})
    assert r.status_code == 400 and "code" in r.get_json()["fields"]
    r = client.post("/api/auth/reset", {"reset_id": rid, "code": code, "password": "newpass99",
                                        "confirm_password": "newpass99"})
    assert r.status_code == 200 and r.get_json()["email"] == ASAAD
    # existing sessions are revoked, the code is single use, old password is dead
    assert other.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/reset", {"reset_id": rid, "code": code, "password": "another99"}).status_code == 400
    assert client.post("/api/auth/login", {"email": ASAAD, "password": PASSWORD}).status_code == 401
    client.login(ASAAD, "newpass99")
    assert "auth.password_reset" in audit_actions(app)


def audit_actions(app):
    return [a for a, in sql(app, "SELECT action FROM audit_events WHERE action LIKE 'auth.%' ORDER BY id")]


def test_reset_code_expires_after_15_minutes(client, app):
    body = client.post("/api/auth/forgot", {"email": ASAAD}).get_json()
    sql(app, "UPDATE password_resets SET expires_at = '2020-01-01T00:00:00Z'")
    r = client.post("/api/auth/reset", {"reset_id": body["reset_id"], "code": body["dev_code"], "password": "newpass99"})
    assert r.status_code == 400
    client.login(ASAAD)  # the password didn't change


def test_reset_code_allows_five_tries_and_only_the_newest_works(client, app):
    first = client.post("/api/auth/forgot", {"email": ASAAD}).get_json()
    assert client.post("/api/auth/forgot", {"email": ASAAD}).status_code == 429  # one code a minute
    sql(app, "UPDATE password_resets SET created_at = '2020-01-01T00:00:00Z'")
    second = client.post("/api/auth/forgot", {"email": ASAAD}).get_json()
    r = client.post("/api/auth/reset", {"reset_id": first["reset_id"], "code": first["dev_code"], "password": "newpass99"})
    assert r.status_code == 400  # replaced by the newer code
    for _ in range(5):
        client.post("/api/auth/reset", {"reset_id": second["reset_id"], "code": _wrong(second["dev_code"]),
                                        "password": "newpass99"})
    r = client.post("/api/auth/reset", {"reset_id": second["reset_id"], "code": second["dev_code"], "password": "newpass99"})
    assert r.status_code == 400  # too many wrong tries
    client.login(ASAAD)


def test_forgot_unknown_email_reveals_nothing(client):
    r = client.post("/api/auth/forgot", {"email": "ghost@giki.edu.pk"})
    assert r.status_code == 200
    body = r.get_json()
    known = Client(client.c.application).post("/api/auth/forgot", {"email": ASAAD}).get_json()
    assert "dev_code" not in body and body["ok"] is True and set(body) == set(known) - {"dev_code"}
    r = client.post("/api/auth/reset", {"reset_id": body["reset_id"], "code": "123456", "password": "newpass99"})
    assert r.status_code == 400


def test_reset_with_bad_token(client):
    r = client.post("/api/auth/reset", {"reset_id": "garbage", "code": "123456", "password": "newpass99"})
    assert r.status_code == 400
    r = client.post("/api/auth/reset", {"reset_id": "garbage", "code": "12ab", "password": "newpass99"})
    assert r.status_code == 400 and "code" in r.get_json()["fields"]


def test_dev_mode_off_hides_reset_code(app):
    app.config["DEV_MODE"] = False
    c = Client(app)
    r = c.post("/api/auth/forgot", {"email": ASAAD})
    assert r.status_code == 200 and "dev_code" not in r.get_json()


def test_five_wrong_passwords_lock_the_account(app, client):
    app.config["LOGIN_MAX_FAILURES"] = 5  # the SRS value (the other tests use 3)
    for _ in range(4):
        assert client.post("/api/auth/login", {"email": ASAAD, "password": "Wrong123"}).status_code == 401
    client.login(ASAAD)  # a success starts the count again
    for i in range(5):
        r = client.post("/api/auth/login", {"email": ASAAD, "password": "Wrong123"})
        assert r.status_code == (429 if i == 4 else 401)
    r = client.post("/api/auth/login", {"email": ASAAD, "password": PASSWORD})
    assert r.status_code == 429 and r.get_json()["locked"] is True and "15 more minutes" in r.get_json()["error"]
    # the lock ends after 15 minutes ...
    sql(app, "UPDATE users SET locked_until = '2020-01-01T00:00:00Z' WHERE email = ?", (ASAAD,))
    client.login(ASAAD)
    # ... or when the password is reset
    for _ in range(5):
        client.post("/api/auth/login", {"email": ASAAD, "password": "Wrong123"})
    body = client.post("/api/auth/forgot", {"email": ASAAD}).get_json()
    client.post("/api/auth/reset", {"reset_id": body["reset_id"], "code": body["dev_code"], "password": "newpass99"})
    client.login(ASAAD, "newpass99")


def test_suspended_user_cannot_sign_in(app, login_as):
    victim = login_as("student.two@giki.edu.pk")
    admin = login_as(ADMIN)
    uid = victim.get("/api/auth/me").get_json()["user"]["id"]
    assert admin.patch(f"/api/admin/users/{uid}", {"status": "suspended"}).status_code == 200
    assert victim.get("/api/auth/me").status_code == 401
    r = Client(app).post("/api/auth/login", {"email": "student.two@giki.edu.pk", "password": PASSWORD})
    assert r.status_code == 403 and "suspended" in r.get_json()["error"]
