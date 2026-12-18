from datetime import datetime, timedelta, timezone

from conftest import ADMIN, ALI, ASAAD, HAMZA, STUDENT2, USMAN, sql, user_id


def _iso(**delta):
    return (datetime.now(timezone.utc) + timedelta(**delta)).isoformat()


def test_seeded_conversations_and_unread(login_as, app):
    c = login_as(ASAAD)
    convs = c.get("/api/conversations").get_json()["conversations"]
    assert [x["other"]["name"] for x in convs] == ["Usman Tariq", "Ali Rehman", "Hamza Iqbal"]
    assert [x["unread"] for x in convs] == [1, 0, 0]
    assert convs[0]["role"] == "buyer" and convs[0]["other"]["id"] == user_id(app, USMAN)
    assert "email" not in convs[0]["other"]  # the chat shows a name, not an address
    assert c.get("/api/me/unread").get_json() == {"conversations": 1}
    r = c.get(f"/api/conversations/{convs[0]['id']}").get_json()
    assert len(r["messages"]) == 4 and r["messages"][0]["mine"] is True
    assert c.get("/api/me/unread").get_json() == {"conversations": 0}


def test_full_chat_flow(login_as):
    buyer, seller = login_as(STUDENT2), login_as(ALI)
    r = buyer.post("/api/conversations", {"listing_id": 2})
    assert r.status_code == 201
    cid = r.get_json()["conversation_id"]
    again = buyer.post("/api/conversations", {"listing_id": 2})
    assert again.status_code == 200 and again.get_json() == {"conversation_id": cid, "created": False}
    # empty conversations are hidden from the seller until the first message
    assert cid not in [x["id"] for x in seller.get("/api/conversations").get_json()["conversations"]]
    assert cid in [x["id"] for x in buyer.get("/api/conversations").get_json()["conversations"]]
    assert buyer.post(f"/api/conversations/{cid}/messages", {"body": "  Hi, still available?  "}).status_code == 201
    seller_convs = seller.get("/api/conversations").get_json()["conversations"]
    sc = [x for x in seller_convs if x["id"] == cid][0]
    assert sc["unread"] == 1 and sc["role"] == "seller" and sc["last_message"] == "Hi, still available?"
    msgs = seller.get(f"/api/conversations/{cid}").get_json()["messages"]
    assert msgs[-1]["body"] == "Hi, still available?" and msgs[-1]["mine"] is False
    assert seller.post(f"/api/conversations/{cid}/messages", {"body": "Yes!"}).status_code == 201
    assert buyer.get("/api/me/unread").get_json()["conversations"] == 1
    # validation and access control
    assert buyer.post(f"/api/conversations/{cid}/messages", {"body": "   "}).status_code == 400
    assert buyer.post(f"/api/conversations/{cid}/messages", {"body": "x" * 2001}).status_code == 400
    outsider = login_as(HAMZA)
    assert outsider.get(f"/api/conversations/{cid}").status_code == 404
    assert outsider.post(f"/api/conversations/{cid}/messages", {"body": "hi"}).status_code == 404


def test_cannot_chat_about_own_or_sold_listing(login_as):
    usman = login_as(USMAN)
    assert usman.post("/api/conversations", {"listing_id": 1}).status_code == 400
    assert login_as(STUDENT2).post("/api/conversations", {"listing_id": 5}).status_code == 400  # sold
    assert login_as(STUDENT2).post("/api/conversations", {"listing_id": 999}).status_code == 404
    assert login_as(STUDENT2).post("/api/conversations", {}).status_code == 400


def test_existing_chat_survives_listing_sale_and_deletion(login_as):
    asaad, usman = login_as(ASAAD), login_as(USMAN)
    cid = asaad.post("/api/conversations", {"listing_id": 1}).get_json()["conversation_id"]
    usman.post("/api/listings/1/sold")
    assert asaad.post("/api/conversations", {"listing_id": 1}).get_json()["conversation_id"] == cid
    assert usman.delete("/api/listings/1").status_code == 200
    r = asaad.get(f"/api/conversations/{cid}").get_json()
    assert r["conversation"]["listing"]["state"] == "deleted"
    assert r["conversation"]["listing"]["title"].startswith("Calculus")
    assert asaad.post(f"/api/conversations/{cid}/messages", {"body": "ok"}).status_code == 201


def test_meetups(login_as):
    buyer, seller = login_as(STUDENT2), login_as(ALI)
    cid = buyer.post("/api/conversations", {"listing_id": 2}).get_json()["conversation_id"]
    r = buyer.post(f"/api/conversations/{cid}/meetups", {"spot": "Cafe", "meet_at": _iso(hours=-1)})
    assert r.status_code == 400 and "meet_at" in r.get_json()["fields"]
    r = buyer.post(f"/api/conversations/{cid}/meetups", {"spot": "Cafe", "meet_at": "tomorrow"})
    assert r.status_code == 400
    r = buyer.post(f"/api/conversations/{cid}/meetups", {"spot": "Cafe", "meet_at": _iso(days=90)})
    assert r.status_code == 400
    r = buyer.post(f"/api/conversations/{cid}/meetups", {"spot": "Cafe", "meet_at": _iso(days=1)})
    assert r.status_code == 201
    mid = r.get_json()["meetup_id"]
    # proposer can't accept their own proposal
    assert buyer.post(f"/api/meetups/{mid}/respond", {"action": "accept"}).status_code == 403
    assert seller.post(f"/api/meetups/{mid}/respond", {"action": "maybe"}).status_code == 400
    assert seller.post(f"/api/meetups/{mid}/respond", {"action": "accept"}).get_json() == {"status": "accepted"}
    assert seller.post(f"/api/meetups/{mid}/respond", {"action": "decline"}).status_code == 400
    msgs = buyer.get(f"/api/conversations/{cid}").get_json()["messages"]
    card = [m for m in msgs if m["kind"] == "meetup"][0]
    assert card["meetup"]["status"] == "accepted" and card["meetup"]["spot"] == "Cafe" and card["meetup"]["mine"]
    assert msgs[-1]["kind"] == "system" and "Accepted" in msgs[-1]["body"]
    # either side can cancel an accepted meetup
    assert buyer.post(f"/api/meetups/{mid}/respond", {"action": "cancel"}).get_json() == {"status": "cancelled"}
    # a new proposal supersedes a pending one
    m1 = seller.post(f"/api/conversations/{cid}/meetups", {"spot": "TUC", "meet_at": _iso(days=2)}).get_json()["meetup_id"]
    m2 = seller.post(f"/api/conversations/{cid}/meetups", {"spot": "Lab Block", "meet_at": _iso(days=3)}).get_json()["meetup_id"]
    statuses = {m["meetup"]["id"]: m["meetup"]["status"] for m in buyer.get(f"/api/conversations/{cid}").get_json()["messages"] if m.get("meetup")}
    assert statuses[m1] == "cancelled" and statuses[m2] == "proposed"
    assert login_as(HAMZA).post(f"/api/meetups/{m2}/respond", {"action": "accept"}).status_code == 404


def _conversation_with(client, app, email):
    other = user_id(app, email)
    return [x for x in client.get("/api/conversations").get_json()["conversations"] if x["other"]["id"] == other][0]["id"]


def test_rating_needs_a_sold_listing_and_both_people_writing(login_as, app):
    buyer, seller = login_as(STUDENT2), login_as(ALI)
    ali = user_id(app, ALI)
    cid = buyer.post("/api/conversations", {"listing_id": 2}).get_json()["conversation_id"]

    def status(who):
        return who.get(f"/api/conversations/{cid}").get_json()["conversation"]["rating"]

    assert buyer.post("/api/ratings", {"conversation_id": cid, "score": 5}).status_code == 403
    buyer.post(f"/api/conversations/{cid}/messages", {"body": "Is it still available?"})
    seller.post("/api/listings/2/reserve")
    seller.post("/api/listings/2/sold")
    r = buyer.post("/api/ratings", {"conversation_id": cid, "score": 5})
    assert r.status_code == 403 and "both written" in r.get_json()["error"]  # the seller never replied
    seller.post(f"/api/conversations/{cid}/messages", {"body": "Yes, see you at the Cafe."})
    assert status(buyer) == {"can_rate": True, "reason": "", "given": None}
    before = buyer.get(f"/api/users/{ali}/ratings").get_json()["rating"]["count"]
    r = buyer.post("/api/ratings", {"conversation_id": cid, "score": 4, "comment": "Smooth trade"})
    assert r.status_code == 201, r.get_json()
    rating = r.get_json()["rating"]
    assert r.get_json()["ratee_id"] == ali and rating["as"] == "seller" and rating["listing_id"] == 2
    assert rating["from"] == "Second Student" and rating["score"] == 4 and rating["is_mine"] is True
    # once each: no second rating, and no changing it
    assert buyer.post("/api/ratings", {"conversation_id": cid, "score": 1}).status_code == 409
    assert status(buyer)["given"] == {"score": 4, "comment": "Smooth trade", "to_this_person": True}
    assert buyer.get(f"/api/users/{ali}/ratings").get_json()["rating"]["count"] == before + 1
    card = buyer.get(f"/api/users/{ali}").get_json()["user"]
    assert card["rating"]["count"] == before + 1
    # the seller rates the buyer too
    r = seller.post("/api/ratings", {"conversation_id": cid, "score": 5})
    assert r.status_code == 201 and r.get_json()["rating"]["as"] == "buyer"
    data = seller.get(f"/api/users/{user_id(app, STUDENT2)}/ratings").get_json()
    assert data["rating"] == {"avg": 5.0, "count": 1} and data["ratings"][0]["listing_title"] == buyer.get("/api/listings/2").get_json()["listing"]["title"]


def test_seeded_sale_can_be_rated_by_the_buyer(login_as, app):
    asaad, hamza = login_as(ASAAD), login_as(HAMZA)
    cid = _conversation_with(asaad, app, HAMZA)
    assert asaad.get(f"/api/conversations/{cid}").get_json()["conversation"]["rating"]["can_rate"] is True
    # Hamza rated Asaad when the demo data was made
    theirs = hamza.get(f"/api/conversations/{cid}").get_json()["conversation"]["rating"]
    assert theirs["can_rate"] is False and theirs["given"]["score"] == 5
    assert asaad.post("/api/ratings", {"conversation_id": cid, "score": 4}).status_code == 201
    # an ordinary chat about a listing that isn't sold can't be rated
    usman_chat = _conversation_with(asaad, app, USMAN)
    r = asaad.get(f"/api/conversations/{usman_chat}").get_json()["conversation"]["rating"]
    assert r["can_rate"] is False and "marked as sold" in r["reason"]


def test_rating_validation(login_as, app):
    asaad = login_as(ASAAD)
    cid = _conversation_with(asaad, app, HAMZA)
    for score in (0, 6, "five", None):
        r = asaad.post("/api/ratings", {"conversation_id": cid, "score": score})
        assert r.status_code == 400 and "score" in r.get_json()["fields"], score
    r = asaad.post("/api/ratings", {"conversation_id": cid, "score": 5, "comment": "x" * 2001})
    assert r.status_code == 400 and "comment" in r.get_json()["fields"]
    assert asaad.post("/api/ratings", {"score": 5}).status_code == 400
    assert asaad.post("/api/ratings", {"conversation_id": 99999, "score": 5}).status_code == 404
    # someone else's conversation
    other = login_as(STUDENT2)
    assert other.post("/api/ratings", {"conversation_id": cid, "score": 5}).status_code == 404


def test_only_admins_delete_ratings(login_as, app):
    asaad, admin = login_as(ASAAD), login_as(ADMIN)
    cid = _conversation_with(asaad, app, HAMZA)
    rid = asaad.post("/api/ratings", {"conversation_id": cid, "score": 1, "comment": "rude"}).get_json()["rating"]["id"]
    assert asaad.delete(f"/api/ratings/{rid}").status_code == 403
    assert admin.delete(f"/api/ratings/{rid}").status_code == 200
    assert admin.delete(f"/api/ratings/{rid}").status_code == 404
    assert sql(app, "SELECT action, target_id FROM audit_events WHERE action = 'rating.delete'") == [("rating.delete", rid)]
