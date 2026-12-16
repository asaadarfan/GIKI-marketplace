from datetime import datetime, timedelta, timezone

from conftest import AJWA, ALI, ASAAD, HAMZA, USMAN


def _iso(**delta):
    return (datetime.now(timezone.utc) + timedelta(**delta)).isoformat()


def test_seeded_conversations_and_unread(login_as):
    c = login_as(ASAAD)
    convs = c.get("/api/conversations").get_json()["conversations"]
    assert [x["other"]["name"] for x in convs] == ["Usman Tariq", "Ali Rehman"]
    assert convs[0]["unread"] == 1 and convs[1]["unread"] == 0
    assert convs[0]["role"] == "buyer" and convs[0]["other"]["email"] == USMAN
    assert c.get("/api/me/unread").get_json() == {"conversations": 1}
    r = c.get(f"/api/conversations/{convs[0]['id']}").get_json()
    assert len(r["messages"]) == 4 and r["messages"][0]["mine"] is True
    assert c.get("/api/me/unread").get_json() == {"conversations": 0}


def test_full_chat_flow(login_as):
    buyer, seller = login_as(AJWA), login_as(ALI)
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
    assert login_as(AJWA).post("/api/conversations", {"listing_id": 5}).status_code == 400  # sold
    assert login_as(AJWA).post("/api/conversations", {"listing_id": 999}).status_code == 404
    assert login_as(AJWA).post("/api/conversations", {}).status_code == 400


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
    buyer, seller = login_as(AJWA), login_as(ALI)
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


def test_reviews_require_a_conversation(login_as):
    ajwa = login_as(AJWA)
    r = ajwa.post("/api/reviews", {"seller_email": ALI, "product": "Calculator", "stars": 5})
    assert r.status_code == 403
    ajwa.post("/api/conversations", {"listing_id": 2})
    # still 403: the conversation has no messages yet
    assert ajwa.post("/api/reviews", {"seller_email": ALI, "product": "Calculator", "stars": 5}).status_code == 403


def test_review_create_update_and_rating(login_as):
    asaad = login_as(ASAAD)  # has a seeded chat with Usman
    before = asaad.get("/api/users/6/reviews").get_json()["rating"]
    assert before["count"] == 7
    r = asaad.post("/api/reviews", {"seller_email": USMAN.upper(), "product": "Calculus book", "stars": 1,
                                    "satisfaction": "Poor", "comment": "Late to meetup", "listing_id": 1})
    assert r.status_code == 201, r.get_json()
    rid = r.get_json()["id"]
    data = asaad.get("/api/users/6/reviews").get_json()
    assert data["rating"]["count"] == 8
    mine = [x for x in data["reviews"] if x["is_mine"]][0]
    assert mine["from"] == "Asaad Arfan" and mine["dept"] == "CS·Y3" and mine["listing_id"] == 1
    # same product again updates instead of duplicating
    r = asaad.post("/api/reviews", {"seller_id": 6, "product": "CALCULUS BOOK", "stars": 4})
    assert r.status_code == 200 and r.get_json() == {"id": rid, "updated": True, "seller": {"id": 6, "name": "Usman Tariq"}}
    data = asaad.get("/api/users/6/reviews").get_json()
    assert data["rating"]["count"] == 8 and [x for x in data["reviews"] if x["is_mine"]][0]["stars"] == 4
    # the listing card rating reflects it
    card = [l for l in asaad.get("/api/listings").get_json()["listings"] if l["id"] == 1][0]
    assert card["seller"]["rating"]["count"] == 8
    # other users can't delete it; the author can
    assert login_as(AJWA).delete(f"/api/reviews/{rid}").status_code == 403
    assert asaad.delete(f"/api/reviews/{rid}").status_code == 200
    assert asaad.get("/api/users/6/reviews").get_json()["rating"]["count"] == 7


def test_review_validation(login_as):
    asaad = login_as(ASAAD)
    assert asaad.post("/api/reviews", {"seller_email": ASAAD, "product": "x y", "stars": 5}).status_code == 400
    r = asaad.post("/api/reviews", {"seller_email": "ghost@giki.edu.pk", "product": "Thing", "stars": 5})
    assert r.status_code == 404
    r = asaad.post("/api/reviews", {"seller_email": USMAN, "product": "", "stars": 0})
    assert r.status_code == 400 and {"product", "stars"} <= set(r.get_json()["fields"])
    r = asaad.post("/api/reviews", {"seller_email": USMAN, "product": "Book", "stars": 6})
    assert r.status_code == 400
    r = asaad.post("/api/reviews", {"seller_email": USMAN, "product": "Book", "stars": 5, "satisfaction": "Meh"})
    assert r.status_code == 400
    assert asaad.post("/api/reviews", {"product": "Book", "stars": 5}).status_code == 400
