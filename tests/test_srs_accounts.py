"""Sign-up verification, phone numbers, account deletion and the audit trail."""
import os
import re
import sqlite3

import pytest
from conftest import ADMIN, ASAAD, HAMZA, PASSWORD, STUDENT2, USMAN, Client, listing_form, png_bytes, sql, user_id, with_images

FORM = {"name": "  New   Student ", "email": "New.Student@giki.edu.pk", "dept": "EE", "year": "2",
        "password": "secret123", "confirm_password": "secret123", "accept_terms": True}
EMAIL = "new.student@giki.edu.pk"
PAST = "2020-01-01T00:00:00Z"


def wrong(code):
    return f"{(int(code) + 1) % 1_000_000:06d}"


def audit(app, action):
    return sql(app, "SELECT actor_id, target_id, outcome, details FROM audit_events WHERE action = ? ORDER BY id",
               (action,))


# ------------------------------------------------------------ FR-02, FR-03, FR-43

def test_register_verify_then_sign_in(client, app):
    r = client.post("/api/auth/register", FORM)
    assert r.status_code == 201, r.get_json()
    body = r.get_json()
    assert re.fullmatch(r"\d{6}", body["dev_code"]) and body["email"] == EMAIL and body["email_sent"] is False
    # nothing exists and nobody is signed in until the code is entered
    assert sql(app, "SELECT COUNT(*) FROM users WHERE email = ?", (EMAIL,)) == [(0,)]
    assert client.get("/api/auth/me").status_code == 401
    r = client.post("/api/auth/verify", {"verification_id": body["verification_id"], "code": body["dev_code"]})
    assert r.status_code == 201 and r.get_json() == {"ok": True, "email": EMAIL}
    assert client.get("/api/auth/me").status_code == 401  # the sign-in page comes next
    user = client.login(EMAIL, "secret123")
    assert user["name"] == "New Student" and user["year"] == 2 and user["role"] == "user"
    assert sql(app, "SELECT privacy_accepted_at IS NOT NULL FROM users WHERE email = ?", (EMAIL,)) == [(1,)]
    # the code can't be used twice, and the address is taken
    r = client.post("/api/auth/verify", {"verification_id": body["verification_id"], "code": body["dev_code"]})
    assert r.status_code == 400 and r.get_json()["restart"] is True
    assert client.post("/api/auth/register", FORM).status_code == 409


def test_terms_must_be_accepted(client, app):
    for value in (False, None, "true"):
        r = client.post("/api/auth/register", dict(FORM, accept_terms=value))
        assert r.status_code == 400 and "accept_terms" in r.get_json()["fields"]
    assert sql(app, "SELECT COUNT(*) FROM pending_registrations") == [(0,)]


def test_code_dies_after_five_wrong_attempts(client):
    body = client.post("/api/auth/register", FORM).get_json()
    vid, code = body["verification_id"], body["dev_code"]
    for left in (4, 3, 2, 1, 0):
        r = client.post("/api/auth/verify", {"verification_id": vid, "code": wrong(code)})
        assert r.status_code == 400
        assert (f"{left} attempt" if left else "Too many") in r.get_json()["error"]
    assert client.post("/api/auth/verify", {"verification_id": vid, "code": code}).status_code == 400


def test_code_expires_and_can_be_resent(client, app):
    body = client.post("/api/auth/register", FORM).get_json()
    vid, code = body["verification_id"], body["dev_code"]
    assert client.post("/api/auth/resend", {"verification_id": vid}).status_code == 429  # within 60 seconds
    sql(app, "UPDATE pending_registrations SET code_expires_at = ?, code_sent_at = ?", (PAST, PAST))
    r = client.post("/api/auth/verify", {"verification_id": vid, "code": code})
    assert r.status_code == 400 and "expired" in r.get_json()["error"]
    r = client.post("/api/auth/resend", {"verification_id": vid})
    assert r.status_code == 200
    new = r.get_json()["dev_code"]
    if new != code:
        assert client.post("/api/auth/verify", {"verification_id": vid, "code": code}).status_code == 400
    assert client.post("/api/auth/verify", {"verification_id": vid, "code": new}).status_code == 201


def test_code_requests_are_limited(client, app):
    assert client.post("/api/auth/register", FORM).status_code == 201
    assert client.post("/api/auth/register", FORM).status_code == 429
    sql(app, "UPDATE pending_registrations SET code_sent_at = ?, codes_sent = 20", (PAST,))
    r = client.post("/api/auth/register", FORM)
    assert r.status_code == 429 and "tomorrow" in r.get_json()["error"]


def test_unverified_account_cannot_sign_in(client, app):
    first = client.post("/api/auth/register", FORM).get_json()
    other = Client(app)
    r = other.post("/api/auth/login", {"email": EMAIL, "password": "secret123"})
    assert r.status_code == 403
    token = r.get_json()["verification_id"]
    assert other.get("/api/auth/me").status_code == 401
    # a wrong password doesn't reveal that the sign-up exists
    r = other.post("/api/auth/login", {"email": EMAIL, "password": "not-the-one1"})
    assert r.status_code == 401 and "verification_id" not in r.get_json()
    assert other.post("/api/auth/verify", {"verification_id": token, "code": first["dev_code"]}).status_code == 201


def test_someone_elses_signup_cannot_take_the_address(client, app):
    """A second person registering the same address doesn't replace or share the first sign-up."""
    mine = client.post("/api/auth/register", FORM).get_json()
    sql(app, "UPDATE pending_registrations SET code_sent_at = ?", (PAST,))
    other = Client(app).post("/api/auth/register", dict(FORM, password="attacker1", confirm_password="attacker1"))
    assert other.status_code == 201
    r = client.post("/api/auth/verify", {"verification_id": mine["verification_id"], "code": mine["dev_code"]})
    assert r.status_code == 201
    client.login(EMAIL, "secret123")
    assert sql(app, "SELECT COUNT(*) FROM pending_registrations") == [(0,)]


def test_code_is_never_shown_outside_dev_mode(client, app):
    app.config["DEV_MODE"] = False
    assert "dev_code" not in client.post("/api/auth/register", FORM).get_json()


# ------------------------------------------------------------ FR-27

def test_phone_is_private_by_default(login_as):
    asaad, ajwa, admin = login_as(ASAAD), login_as(STUDENT2), login_as(ADMIN)
    me = asaad.get("/api/auth/me").get_json()["user"]
    assert me["phone"] == "" and me["phone_visible"] is False
    r = asaad.patch("/api/me", {"phone": "0300 123-4567"})
    assert r.status_code == 200 and r.get_json()["user"]["phone"] == "03001234567"
    for viewer in (ajwa, admin):
        assert "03001234567" not in viewer.get(f"/api/users/{me['id']}").get_data(as_text=True)
    assert "03001234567" not in admin.get("/api/admin/users").get_data(as_text=True)
    asaad.patch("/api/me", {"phone_visible": True})
    assert ajwa.get(f"/api/users/{me['id']}").get_json()["user"]["phone"] == "03001234567"
    asaad.patch("/api/me", {"phone_visible": False})
    assert "phone" not in ajwa.get(f"/api/users/{me['id']}").get_json()["user"]
    assert asaad.patch("/api/me", {"phone": "call me"}).status_code == 400
    asaad.patch("/api/me", {"phone_visible": True})
    r = asaad.patch("/api/me", {"phone": ""}).get_json()["user"]
    assert r["phone"] == "" and r["phone_visible"] is False


def test_phone_on_listing_page_only_with_consent(login_as):
    usman, asaad = login_as(USMAN), login_as(ASAAD)
    usman.patch("/api/me", {"phone": "+923001234567"})
    assert "phone" not in asaad.get("/api/listings/1").get_json()["listing"]["seller"]
    usman.patch("/api/me", {"phone_visible": True})
    assert asaad.get("/api/listings/1").get_json()["listing"]["seller"]["phone"] == "+923001234567"
    assert "+923001234567" not in asaad.get("/api/listings").get_data(as_text=True)


# ------------------------------------------------------------ FR-28, FR-29

def test_deletion_request_queue_and_completion(login_as, app):
    c, admin, usman = login_as(ASAAD), login_as(ADMIN), login_as(USMAN)
    uid = c.get("/api/auth/me").get_json()["user"]["id"]
    l = c.post("/api/listings", data=with_images(listing_form(), png_bytes())).get_json()["listing"]
    path = os.path.join(app.config["UPLOAD_DIR"], os.path.basename(l["images"][0]["url"]))
    c.patch("/api/me", {"phone": "03001234567", "phone_visible": True})
    hamza = user_id(app, HAMZA)
    convs = c.get("/api/conversations").get_json()["conversations"]
    charger = [x for x in convs if x["other"]["id"] == hamza][0]["id"]
    assert c.post("/api/ratings", {"conversation_id": charger, "score": 5}).status_code == 201
    assert sql(app, "SELECT COUNT(*) FROM ratings WHERE ratee_id = ?", (uid,)) == [(4,)]
    cid = [x for x in convs if x["other"]["id"] == user_id(app, USMAN)][0]["id"]

    assert c.delete("/api/me", {"password": PASSWORD}).status_code in (404, 405)  # no immediate deletion any more
    assert c.post("/api/me/deletion-request", {"password": "wrong"}).status_code == 400
    r = c.post("/api/me/deletion-request", {"password": PASSWORD})
    assert r.status_code == 201
    reference = r.get_json()["deletion_request"]["reference"]
    assert re.fullmatch(r"DEL-[2-9A-Z]{8}", reference)
    assert c.post("/api/me/deletion-request", {"password": PASSWORD}).status_code == 409
    assert c.get("/api/auth/me").get_json()["user"]["deletion_request"]["reference"] == reference
    assert c.get("/api/admin/deletion-requests").status_code == 403

    queue = admin.get("/api/admin/deletion-requests").get_json()["requests"]
    assert len(queue) == 1 and queue[0]["reference"] == reference and queue[0]["state"] == "pending"
    assert queue[0]["due_at"] > queue[0]["submitted_at"]
    assert admin.post(f"/api/admin/deletion-requests/{queue[0]['id']}/complete").status_code == 200
    assert admin.post(f"/api/admin/deletion-requests/{queue[0]['id']}/complete").status_code == 400

    assert c.get("/api/auth/me").status_code == 401
    assert Client(app).post("/api/auth/login", {"email": ASAAD, "password": PASSWORD}).status_code == 401
    assert not os.path.exists(path)
    assert usman.get(f"/api/listings/{l['id']}").status_code == 404
    assert usman.get(f"/api/users/{uid}").status_code == 404
    row = sql(app, "SELECT name, email, phone, bio, dept, year, status FROM users WHERE id = ?", (uid,))[0]
    assert row == ("Deleted user", f"deleted-{uid}@deleted.invalid", None, "", "", None, "deleted")
    # the other person keeps the chat, without the name or address
    chat = usman.get(f"/api/conversations/{cid}")
    assert chat.status_code == 200 and chat.get_json()["conversation"]["other"]["name"] == "Deleted user"
    assert "Asaad" not in chat.get_data(as_text=True) and ASAAD not in chat.get_data(as_text=True)
    assert usman.post(f"/api/conversations/{cid}/messages", {"body": "hello?"}).status_code == 400
    given = usman.get(f"/api/users/{hamza}/ratings")
    assert "Deleted user" in given.get_data(as_text=True) and "Asaad" not in given.get_data(as_text=True)
    assert sql(app, "SELECT COUNT(*) FROM ratings WHERE ratee_id = ?", (uid,)) == [(0,)]  # ratings received go
    assert ASAAD not in admin.get("/api/admin/users").get_data(as_text=True)
    assert audit(app, "account.delete")[0][1:] == (uid, "success", reference)
    # every table: nothing holds the person's address any more
    for (table,) in sql(app, "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"):
        assert ASAAD not in str(sql(app, f"SELECT * FROM {table}")), table
    # the address is free again
    assert Client(app).post("/api/auth/register", dict(FORM, email=ASAAD)).status_code == 201


def test_admin_deletion_rules(login_as):
    admin = login_as(ADMIN)
    r = admin.post("/api/me/deletion-request", {"password": "Admin@2024"})
    assert r.status_code == 400 and "only admin" in r.get_json()["error"]
    admin.patch("/api/admin/users/2", {"role": "admin"})
    assert admin.post("/api/me/deletion-request", {"password": "Admin@2024"}).status_code == 201
    rid = admin.get("/api/admin/deletion-requests").get_json()["requests"][0]["id"]
    assert admin.post(f"/api/admin/deletion-requests/{rid}/complete").status_code == 403  # not their own
    assert login_as(ASAAD).post(f"/api/admin/deletion-requests/{rid}/complete").status_code == 200


# ------------------------------------------------------------ FR-32, FR-33, NFR-11

def test_failed_sign_ins_and_locks_are_audited_without_secrets(client, app):
    for _ in range(3):
        client.post("/api/auth/login", {"email": ASAAD, "password": "Wr0ng-secret"})
    client.post("/api/auth/login", {"email": ASAAD, "password": PASSWORD})  # locked now
    client.post("/api/auth/login", {"email": "ghost@giki.edu.pk", "password": "Wr0ng-secret"})
    failures = audit(app, "auth.login")
    assert [f[3] for f in failures] == ["wrong password"] * 3 + ["locked", "wrong password, unknown account"]
    assert all(f[2] == "failure" for f in failures) and failures[0][1] == 2 and failures[-1][1] is None
    assert len(audit(app, "auth.lock")) == 1
    everything = str(sql(app, "SELECT * FROM audit_events"))
    assert "Wr0ng-secret" not in everything and "ghost" not in everything and ASAAD not in everything


def test_audit_trail_is_admin_only_and_records_refusals(login_as, app):
    asaad, admin = login_as(ASAAD), login_as(ADMIN)
    assert asaad.get("/api/admin/audit").status_code == 403
    assert login_as("moderator.one@giki.edu.pk").get("/api/admin/audit").status_code == 403
    sid = user_id(app, STUDENT2)
    admin.patch(f"/api/admin/users/{sid}", {"status": "suspended"})
    admin.patch(f"/api/admin/users/{sid}", {"status": "active", "role": "moderator"})
    events = admin.get("/api/admin/audit").get_json()["events"]
    assert [e["action"] for e in events] == ["user.reactivate", "user.role", "user.suspend", "access.denied",
                                             "access.denied"]
    assert events[1]["actor"]["name"] == "Marketplace Admin" and events[1]["details"] == "user -> moderator"
    assert events[1]["target"]["name"] == "Second Student" and events[1]["created_at"]
    assert events[4]["outcome"] == "refused" and events[4]["actor"]["name"] == "Asaad Arfan"
    assert len(admin.get("/api/admin/audit?outcome=refused").get_json()["events"]) == 2
    assert len(admin.get("/api/admin/audit?area=user").get_json()["events"]) == 3
    older = admin.get(f"/api/admin/audit?before={events[2]['id']}").get_json()["events"]
    assert [e["id"] for e in older] == [e["id"] for e in events[3:]]


def test_audit_trail_is_append_only(client, app):
    from backend import jobs
    from backend.db import connect
    client.post("/api/auth/login", {"email": ASAAD, "password": "bad-pass1"})
    for statement in ("UPDATE audit_events SET outcome = 'success'", "DELETE FROM audit_events"):
        with pytest.raises(sqlite3.DatabaseError):
            sql(app, statement)
    # after 12 months the clean-up may delete an event
    sql(app, "INSERT INTO audit_events (created_at, action, outcome) VALUES ('2020-01-01T00:00:00Z', 'old', 'success')")
    with app.app_context():
        db = connect(app.config["DB_PATH"])
        jobs.housekeeping(app, db)
        db.close()
    assert audit(app, "old") == [] and len(audit(app, "auth.login")) == 1
