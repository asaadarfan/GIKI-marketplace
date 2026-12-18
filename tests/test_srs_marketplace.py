"""Reserved state, clear-outs, wanted posts, safety rules, moderation and categories."""
import json
from datetime import timedelta

import pytest
from conftest import ADMIN, STUDENT2, ALI, ASAAD, HAMZA, USMAN, listing_form, png_bytes, sql, with_images

from backend.utils import iso, pk_date, utcnow

MODERATOR = "moderator.one@giki.edu.pk"   # a test moderator (conftest)
PAST = "2020-01-01T00:00:00Z"


def state_of(c, lid):
    return c.get(f"/api/listings/{lid}").get_json()["listing"]["state"]


def create(c, **overrides):
    r = c.post("/api/listings", data=with_images(listing_form(**overrides), png_bytes()))
    assert r.status_code == 201, r.get_json()
    return r.get_json()["listing"]["id"]


# ------------------------------------------------------------ FR-17, BR-04

def test_availability_transitions(login_as):
    usman, asaad = login_as(USMAN), login_as(ASAAD)
    assert asaad.post("/api/listings/1/reserve").status_code == 403  # owner only
    assert usman.post("/api/listings/1/release").status_code == 400
    assert usman.post("/api/listings/1/reserve").get_json()["listing"]["state"] == "reserved"
    assert usman.post("/api/listings/1/reserve").status_code == 400
    # still listed, and people can still ask about it
    assert "reserved" in [l["state"] for l in asaad.get("/api/listings?per_page=60").get_json()["listings"]]
    assert login_as(STUDENT2).post("/api/conversations", {"listing_id": 1}).status_code == 201
    assert usman.post("/api/listings/1/release").get_json()["listing"]["state"] == "active"
    usman.post("/api/listings/1/reserve")
    assert usman.post("/api/listings/1/sold").get_json()["listing"]["state"] == "sold"
    # sold is final
    for action in ("reserve", "release", "sold", "renew"):
        assert usman.post(f"/api/listings/1/{action}").status_code == 400, action
    assert state_of(usman, 1) == "sold"


def test_expired_listing_must_be_renewed_first(login_as, app):
    usman = login_as(USMAN)
    sql(app, "UPDATE listings SET expires_at = ? WHERE id = 1", (PAST,))
    for action in ("reserve", "sold", "release"):
        assert usman.post(f"/api/listings/1/{action}").status_code == 400, action
    assert usman.post("/api/listings/1/renew").status_code == 200
    # a reserved listing doesn't expire, and releasing an overdue one gives it a new term
    usman.post("/api/listings/1/reserve")
    sql(app, "UPDATE listings SET expires_at = ? WHERE id = 1", (PAST,))
    assert state_of(usman, 1) == "reserved"
    assert usman.post("/api/listings/1/release").get_json()["listing"]["state"] == "active"


def test_hidden_listing_keeps_its_state(login_as):
    usman, admin = login_as(USMAN), login_as(ADMIN)
    usman.post("/api/listings/1/reserve")
    admin.post("/api/admin/listings/1/remove", {"reason": "Checking"})
    assert usman.post("/api/listings/1/sold").status_code == 403
    assert admin.post("/api/admin/listings/1/restore").get_json()["status"] == "reserved"


# ------------------------------------------------------------ FR-22

def _days(n):
    return pk_date(iso(utcnow() + timedelta(days=n)))


def test_clear_out_sale(login_as, app):
    asaad, ajwa = login_as(ASAAD), login_as(STUDENT2)

    def catalogue():
        return [s["tag"] for s in ajwa.get("/api/clear-outs").get_json()["sales"]]

    a, b = create(asaad, title="Table lamp"), create(asaad, title="Room heater")
    sale = {"tag": "Leaving Hostel 5", "pickup_start": _days(0), "pickup_end": _days(5), "listing_ids": [a, b]}
    r = asaad.post("/api/clear-outs", sale)
    assert r.status_code == 201, r.get_json()
    sid = r.get_json()["sale"]["id"]
    assert catalogue() == ["Leaving Hostel 5", "Graduating, everything must go"]
    detail = ajwa.get(f"/api/clear-outs/{sid}").get_json()["sale"]
    assert {l["id"] for l in detail["listings"]} == {a, b} and detail["pickup_end"] == _days(5)
    assert ajwa.get(f"/api/listings/{a}").get_json()["listing"]["clear_out"]["tag"] == "Leaving Hostel 5"
    # rejected: someone else's listing, one that isn't visible, none at all, bad dates
    r = asaad.post("/api/clear-outs", dict(sale, listing_ids=[a, 1]))
    assert r.status_code == 403 and "listing_ids" in r.get_json()["fields"]
    c = create(asaad)
    sql(app, "UPDATE listings SET expires_at = ? WHERE id = ?", (PAST, c))
    assert asaad.post("/api/clear-outs", dict(sale, listing_ids=[c])).status_code == 403
    for bad in ({"listing_ids": []}, {"pickup_end": _days(-1)}, {"pickup_start": _days(6)}, {"tag": "ab"},
                {"pickup_end": _days(90)}, {"pickup_end": "soon"}, {"listing_ids": [True]}):
        assert asaad.post("/api/clear-outs", dict(sale, **bad)).status_code == 400, bad
    # only its owner can change it; items sold meanwhile may stay in it
    assert ajwa.put(f"/api/clear-outs/{sid}", json=sale).status_code == 403
    assert ajwa.delete(f"/api/clear-outs/{sid}").status_code == 403
    asaad.post(f"/api/listings/{a}/sold")
    assert asaad.put(f"/api/clear-outs/{sid}", json=dict(sale, tag="Last week")).status_code == 200
    assert "Last week" in catalogue()
    # without listings it disappears from the catalogue but stays with its owner
    asaad.delete(f"/api/listings/{a}")
    asaad.delete(f"/api/listings/{b}")
    assert "Last week" not in catalogue()
    assert "Last week" in [s["tag"] for s in asaad.get("/api/clear-outs").get_json()["mine"]]
    assert asaad.delete(f"/api/clear-outs/{sid}").status_code == 200


def test_clear_out_disappears_once_everything_is_sold(login_as):
    c = login_as("ahmed.butt@demo.invalid")
    assert len(c.get("/api/clear-outs").get_json()["sales"]) == 1
    c.post("/api/listings/11/sold")
    assert c.get("/api/clear-outs").get_json()["sales"] == []


def test_clear_out_ends_with_its_pickup_period(login_as, app):
    sql(app, "UPDATE clear_out_sales SET pickup_start = '2020-01-01', pickup_end = '2020-01-02'")
    assert login_as(ASAAD).get("/api/clear-outs").get_json()["sales"] == []


# ------------------------------------------------------------ FR-46

def test_wanted_posts(login_as):
    asaad, ajwa, hamza = login_as(ASAAD), login_as(STUDENT2), login_as(HAMZA)
    r = asaad.post("/api/wanted", {"title": "Drawing board", "max_price": 1500})
    assert r.status_code == 201
    wid = r.get_json()["post"]["id"]
    assert asaad.post("/api/wanted", {"title": "Desk chair"}).get_json()["post"]["max_price"] is None
    assert asaad.post("/api/wanted", {"title": "ab"}).status_code == 400
    assert asaad.post("/api/wanted", {"title": "Vodka"}).status_code == 400  # BR-06
    assert wid in [p["id"] for p in ajwa.get("/api/wanted").get_json()["posts"]]
    # answering one opens a chat in which the author is the buyer
    assert asaad.post("/api/conversations", {"wanted_id": wid}).status_code == 400
    r = ajwa.post("/api/conversations", {"wanted_id": wid})
    assert r.status_code == 201
    cid = r.get_json()["conversation_id"]
    assert ajwa.post("/api/conversations", {"wanted_id": wid}).get_json() == {"conversation_id": cid, "created": False}
    assert cid not in [x["id"] for x in asaad.get("/api/conversations").get_json()["conversations"]]
    assert cid in [x["id"] for x in ajwa.get("/api/conversations").get_json()["conversations"]]
    ajwa.post(f"/api/conversations/{cid}/messages", {"body": "I have one"})
    conv = [x for x in asaad.get("/api/conversations").get_json()["conversations"] if x["id"] == cid][0]
    assert conv["role"] == "buyer" and conv["listing"]["title"] == "Wanted: Drawing board"
    assert conv["listing"]["state"] == "wanted" and conv["unread"] == 1
    # closing
    assert ajwa.post(f"/api/wanted/{wid}/close").status_code == 403
    assert asaad.post(f"/api/wanted/{wid}/close").get_json()["post"]["status"] == "closed"
    assert asaad.post(f"/api/wanted/{wid}/close").status_code == 400
    assert wid not in [p["id"] for p in ajwa.get("/api/wanted").get_json()["posts"]]
    assert wid in [p["id"] for p in asaad.get("/api/wanted").get_json()["mine"]]
    assert hamza.post("/api/conversations", {"wanted_id": wid}).status_code == 400
    for bad in ("x", [], 999):
        assert hamza.post("/api/conversations", {"wanted_id": bad}).status_code == 404


def test_moderator_can_close_a_wanted_post(login_as, app):
    moderator = login_as(MODERATOR)
    pid = moderator.get("/api/wanted").get_json()["posts"][0]["id"]
    assert moderator.post(f"/api/wanted/{pid}/close").status_code == 200
    assert sql(app, "SELECT target_id FROM audit_events WHERE action = 'wanted.close'") == [(pid,)]


# ------------------------------------------------------------ SAF-01 to SAF-03, BR-06

def test_first_listing_needs_prohibited_items_acknowledged(login_as):
    c = login_as(ASAAD)
    assert c.get("/api/auth/me").get_json()["user"]["prohibited_ack"] is False
    r = c.post("/api/listings", data=with_images(listing_form(prohibited_ack=""), png_bytes()))
    assert r.status_code == 400 and list(r.get_json()["fields"]) == ["prohibited_ack"]
    create(c)
    assert c.get("/api/auth/me").get_json()["user"]["prohibited_ack"] is True
    create(c, prohibited_ack="")  # asked only once


@pytest.mark.parametrize("title,allowed", [
    ("Vodka, sealed", False), ("Air RIFLE", False), ("Beer & Johnston Statics", True),
    ("Gunmetal desk lamp", True)])
def test_prohibited_titles(login_as, title, allowed):
    r = login_as(ASAAD).post("/api/listings", data=with_images(listing_form(title=title), png_bytes()))
    assert (r.status_code == 201) is allowed, r.get_json()


def test_meta_carries_safety_content(client):
    m = client.get("/api/meta").get_json()
    assert m["prohibited_items"] and m["meeting_points"]
    assert {"Prohibited item", "Unsafe item"} <= set(m["report_reasons"])


def test_priority_reports_come_first(login_as):
    login_as(ASAAD).post("/api/listings/2/report", {"reason": "Unsafe item"})
    login_as(ASAAD).post("/api/listings/3/report", {"reason": "Already sold"})
    login_as(STUDENT2).post("/api/listings/4/report", {"reason": "Prohibited item"})
    reports = login_as(ADMIN).get("/api/admin/reports").get_json()["reports"]
    assert [r["priority"] for r in reports] == [True, True, False, False]
    assert reports[0]["reference"].startswith("R-000")


# ------------------------------------------------------------ FR-25, FR-26, FR-41, FR-42, BR-07, BR-10

def test_moderator_permissions(login_as):
    m = login_as(MODERATOR)
    for path in ("stats", "reports", "listings"):
        assert m.get(f"/api/admin/{path}").status_code == 200, path
    for path in ("users", "audit", "categories", "deletion-requests"):
        assert m.get(f"/api/admin/{path}").status_code == 403, path
    assert m.patch("/api/admin/users/1", {"role": "admin"}).status_code == 403
    assert "email" not in m.get("/api/admin/reports").get_json()["reports"][0]["reporter"]
    # private conversations stay private (FR-34)
    cid = login_as(ASAAD).get("/api/conversations").get_json()["conversations"][0]["id"]
    assert m.get(f"/api/conversations/{cid}").status_code == 404


def test_decision_needs_a_reason_and_happens_once(login_as, app):
    m = login_as(MODERATOR)
    rid = m.get("/api/admin/reports").get_json()["reports"][0]["id"]
    assert m.post(f"/api/admin/reports/{rid}", {"action": "uphold"}).status_code == 400
    assert m.post(f"/api/admin/reports/{rid}", {"action": "resolve", "note": "okay"}).status_code == 400
    r = m.post(f"/api/admin/reports/{rid}", {"action": "uphold", "note": "Wrong photo", "hide_listing": True})
    assert r.status_code == 200 and r.get_json()["report"]["listing"]["status"] == "removed"
    assert m.post(f"/api/admin/reports/{rid}", {"action": "dismiss", "note": "Not so"}).status_code == 400
    assert [a for a, in sql(app, "SELECT action FROM audit_events ORDER BY id")] == ["listing.hide", "report.uphold"]


def test_nobody_moderates_their_own_listing_or_account(login_as, app):
    m, ajwa, admin = login_as(MODERATOR), login_as(STUDENT2), login_as(ADMIN)
    uid = m.get("/api/auth/me").get_json()["user"]["id"]
    reason = ajwa.get("/api/meta").get_json()["user_report_reasons"][0]
    lid = create(m)
    ajwa.post(f"/api/listings/{lid}/report", {"reason": "Prohibited item"})
    assert ajwa.post(f"/api/users/{uid}/report", {"reason": reason}).status_code == 201
    own = {r["id"] for r in admin.get("/api/admin/reports").get_json()["reports"] if r["subject"]["id"] == uid}
    assert len(own) == 2
    assert own.isdisjoint(r["id"] for r in m.get("/api/admin/reports?status=all").get_json()["reports"])
    assert m.get("/api/admin/stats").get_json()["open_reports"] == 1
    for rid in own:
        assert m.post(f"/api/admin/reports/{rid}", {"action": "dismiss", "note": "Not true"}).status_code == 403
    assert m.post(f"/api/admin/listings/{lid}/remove", {"reason": "test"}).status_code == 403
    admin.post(f"/api/admin/listings/{lid}/remove", {"reason": "test"})
    assert m.post(f"/api/admin/listings/{lid}/restore").status_code == 403
    refused = sql(app, "SELECT COUNT(*) FROM audit_events WHERE action = 'report.decide' AND outcome = 'refused'")
    assert refused == [(2,)]


def test_user_reports(login_as):
    asaad = login_as(ASAAD)
    reason = asaad.get("/api/meta").get_json()["user_report_reasons"][0]
    r = asaad.post("/api/users/4/report", {"reason": reason, "details": "Rude"})
    assert r.status_code == 201 and r.get_json()["reference"].startswith("R-")
    assert asaad.post("/api/users/4/report", {"reason": reason}).status_code == 409
    assert asaad.post("/api/users/2/report", {"reason": reason}).status_code == 400
    assert asaad.get("/api/users/4").get_json()["user"]["has_reported"] is True


def test_moderator_suspends_repeat_offenders_only(login_as, app):
    m = login_as(MODERATOR)
    for i, reporter in enumerate((ASAAD, STUDENT2, HAMZA)):
        assert m.post("/api/admin/users/4/suspend").status_code == 403
        login_as(reporter).post("/api/listings/2/report", {"reason": "Unsafe item"})
        rid = m.get("/api/admin/reports").get_json()["reports"][0]["id"]
        r = m.post(f"/api/admin/reports/{rid}", {"action": "uphold", "note": "Confirmed"}).get_json()
        assert r["report"]["subject"]["upheld_reports"] == i + 1
    assert r["report"]["subject"]["repeat_offender"] is True
    # reports upheld more than 180 days ago don't count
    recent = sql(app, "SELECT resolved_at FROM reports WHERE id = ?", (rid,))[0][0]
    sql(app, "UPDATE reports SET resolved_at = ? WHERE id = ?", (PAST, rid))
    assert m.post("/api/admin/users/4/suspend").status_code == 403
    sql(app, "UPDATE reports SET resolved_at = ? WHERE id = ?", (recent, rid))
    ali = login_as(ALI)
    assert m.post("/api/admin/users/4/suspend").status_code == 200
    assert ali.get("/api/auth/me").status_code == 401
    assert m.post("/api/admin/users/4/suspend").status_code == 400
    rows = sql(app, "SELECT outcome FROM audit_events WHERE action = 'user.suspend' ORDER BY id")
    assert rows == [("refused",)] * 4 + [("success",)]


def test_report_survives_listing_deletion(login_as):
    login_as("mustafa.qureshi@demo.invalid").delete("/api/listings/8")
    report = login_as(ADMIN).get("/api/admin/reports").get_json()["reports"][0]
    assert report["listing"] == {"id": None, "title": "Basketball Official Size", "status": "deleted"}
    assert report["subject"]["name"] == "Mustafa Qureshi"


# ------------------------------------------------------------ FR-30

def test_category_management(login_as, app):
    admin, asaad = login_as(ADMIN), login_as(ASAAD)
    r = admin.post("/api/admin/categories", {"name": "Bicycles", "icon": "🚲"})
    assert r.status_code == 201
    url = "/api/admin/categories/" + str([c["id"] for c in r.get_json()["categories"] if c["name"] == "Bicycles"][0])
    assert admin.post("/api/admin/categories", {"name": "bicycles"}).status_code == 409
    assert admin.post("/api/admin/categories", {"name": "All"}).status_code == 400
    lid = create(asaad, category="Bicycles")
    assert asaad.get(f"/api/listings/{lid}").get_json()["listing"]["icon"] == "🚲"
    # renaming moves its listings along, also when only the case changes
    for name in ("bicycles", "Bikes & Parts"):
        r = admin.patch(url, {"name": name})
        assert r.status_code == 200, r.get_json()
        assert asaad.get(f"/api/listings/{lid}").get_json()["listing"]["category"] == name
    # deactivated: not for new listings; existing ones can still be found and edited
    admin.patch(url, {"active": False})
    assert "Bikes & Parts" not in asaad.get("/api/meta").get_json()["categories"]
    r = asaad.post("/api/listings", data=with_images(listing_form(category="Bikes & Parts"), png_bytes()))
    assert r.status_code == 400 and "category" in r.get_json()["fields"]
    found = asaad.get("/api/listings?category=Bikes%20%26%20Parts").get_json()["listings"]
    assert [l["id"] for l in found] == [lid]
    images = asaad.get(f"/api/listings/{lid}").get_json()["listing"]["images"]
    form = dict(listing_form(category="Bikes & Parts", title="New chain"), keep_images=json.dumps([images[0]["id"]]))
    assert asaad.put(f"/api/listings/{lid}", data=form).status_code == 200
    assert admin.patch(url, {"name": "Other"}).status_code == 409
    for c in admin.get("/api/admin/categories").get_json()["categories"]:
        last = admin.patch(f"/api/admin/categories/{c['id']}", {"active": False})
    # one always stays active
    active = [c for c in admin.get("/api/admin/categories").get_json()["categories"] if c["active"]]
    assert len(active) == 1 and admin.get("/api/meta").get_json()["categories"] == [active[0]["name"]]
    assert last.status_code in (200, 400)
    actions = {a for a, in sql(app, "SELECT DISTINCT action FROM audit_events")}
    assert {"category.create", "category.rename", "category.deactivate"} <= actions
