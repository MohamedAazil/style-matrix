"""Stylist marketplace: demo stylists, paid requests, and the stylist desk."""
from sqlalchemy import text

from app.database import engine
from app.providers import payments
from conftest import as_user

ALICE = as_user("alice")
BOB = as_user("bob")
STYLIST = as_user("stella")

PROFILE = {"name": "Stella Stylist", "headline": "Workwear", "bio": "Hi", "specialties": ["Workwear", " "], "price_cents": 5000}


def demo_stylist(client):
    stylists = client.get("/api/social/stylists", headers=ALICE).json()["results"]
    return next(stylist for stylist in stylists if stylist["is_demo"])


def test_demo_stylists_are_seeded_once_with_fee_breakdown(client):
    first = client.get("/api/social/stylists", headers=ALICE).json()
    second = client.get("/api/social/stylists", headers=ALICE).json()
    assert len(first["results"]) == len(second["results"]) == 4
    assert first["platform_fee_rate"] == 0.2
    stylist = first["results"][0]
    assert stylist["platform_fee_cents"] == round(stylist["price_cents"] * 0.2)
    assert stylist["stylist_payout_cents"] == stylist["price_cents"] - stylist["platform_fee_cents"]
    assert client.get(f"/api/social/stylists/{stylist['id']}", headers=ALICE).json()["name"] == stylist["name"]
    assert client.get("/api/social/stylists/999", headers=ALICE).status_code == 404


def test_request_pay_and_demo_stylist_replies(client, seeded_wardrobe):
    stylist = demo_stylist(client)
    created = client.post("/api/social/stylist-requests", json={
        "stylist_id": stylist["id"], "item_ids": seeded_wardrobe["ids"], "goals": "More office looks"}, headers=ALICE)
    assert created.status_code == 201, created.text
    request = created.json()
    assert request["status"] == "pending_payment"
    assert request["price_cents"] == stylist["price_cents"]
    assert request["platform_fee_cents"] == payments.platform_fee(stylist["price_cents"])

    paid = client.post(f"/api/social/stylist-requests/{request['id']}/pay", headers=ALICE)
    assert paid.status_code == 200, paid.text
    data = paid.json()
    assert data["status"] == "completed"
    assert data["payment_reference"].startswith("ch_demo_")
    assert "More office looks" in data["notes"]
    assert 1 <= len(data["recommended_outfits"]) <= 3
    shared = set(seeded_wardrobe["ids"])
    for outfit in data["recommended_outfits"]:
        assert outfit["items"] and all(item["id"] in shared for item in outfit["items"])
    assert len(payments.get_payments_provider().charges) == 1

    assert client.post(f"/api/social/stylist-requests/{request['id']}/pay", headers=ALICE).status_code == 409
    with engine.connect() as connection:
        kinds = connection.execute(text("SELECT kind FROM notifications")).scalars().all()
    assert kinds == ["stylist_reply"]


def test_request_validation_and_scoping(client, seeded_wardrobe, add_item):
    stylist = demo_stylist(client)
    bob_item = add_item("bob")
    assert client.post("/api/social/stylist-requests", json={"stylist_id": stylist["id"], "item_ids": [bob_item]},
                       headers=ALICE).status_code == 404
    assert client.post("/api/social/stylist-requests", json={"stylist_id": stylist["id"], "item_ids": []},
                       headers=ALICE).status_code == 422
    assert client.post("/api/social/stylist-requests", json={"stylist_id": 999, "item_ids": [seeded_wardrobe["ids"][0]]},
                       headers=ALICE).status_code == 404
    request = client.post("/api/social/stylist-requests", json={"stylist_id": stylist["id"], "item_ids": [seeded_wardrobe["ids"][0]]},
                          headers=ALICE).json()
    assert client.get(f"/api/social/stylist-requests/{request['id']}", headers=BOB).status_code == 404
    assert client.post(f"/api/social/stylist-requests/{request['id']}/pay", headers=BOB).status_code == 404
    assert client.get("/api/social/stylist-requests", headers=BOB).json()["results"] == []
    assert [entry["id"] for entry in client.get("/api/social/stylist-requests", headers=ALICE).json()["results"]] == [request["id"]]

    canceled = client.post(f"/api/social/stylist-requests/{request['id']}/cancel", headers=ALICE)
    assert canceled.json()["status"] == "canceled"
    assert client.post(f"/api/social/stylist-requests/{request['id']}/pay", headers=ALICE).status_code == 409


def become_stylist(client):
    response = client.put("/api/social/stylist-profile", json=PROFILE, headers=STYLIST)
    assert response.status_code == 200, response.text
    return response.json()["profile"]


def test_stylist_profile_role(client):
    assert client.get("/api/social/stylist-profile", headers=STYLIST).json()["profile"] is None
    assert client.get("/api/social/desk/requests", headers=STYLIST).status_code == 403
    profile = become_stylist(client)
    assert profile["is_demo"] is False
    assert profile["specialties"] == ["Workwear"]
    # Listed for others, not for themselves
    assert profile["id"] in [stylist["id"] for stylist in client.get("/api/social/stylists", headers=ALICE).json()["results"]]
    assert profile["id"] not in [stylist["id"] for stylist in client.get("/api/social/stylists", headers=STYLIST).json()["results"]]
    assert client.put("/api/social/stylist-profile", json={**PROFILE, "price_cents": 10}, headers=STYLIST).status_code == 422


def test_full_lifecycle_with_a_real_stylist(client, seeded_wardrobe, add_item):
    profile = become_stylist(client)
    ids = seeded_wardrobe["ids"]
    shared = ids[:4]
    request = client.post("/api/social/stylist-requests", json={"stylist_id": profile["id"], "item_ids": shared, "goals": "Help"},
                          headers=ALICE).json()

    # Not visible to the stylist until paid
    assert client.get("/api/social/desk/requests", headers=STYLIST).json()["results"] == []
    assert client.get(f"/api/social/desk/requests/{request['id']}", headers=STYLIST).status_code == 404

    assert client.post(f"/api/social/stylist-requests/{request['id']}/pay", headers=ALICE).json()["status"] == "paid"
    desk = client.get("/api/social/desk/requests", headers=STYLIST).json()
    assert desk["stats"]["open"] == 1
    entry = desk["results"][0]
    assert entry["client_label"].startswith("Client #")
    assert [item["id"] for item in entry["items"]] == shared
    assert entry["items"][0]["name"] == "White tee"
    assert "stylist" not in entry

    # Another stylist can't see it
    client.put("/api/social/stylist-profile", json={**PROFILE, "name": "Other"}, headers=BOB)
    assert client.get(f"/api/social/desk/requests/{request['id']}", headers=BOB).status_code == 404
    assert client.post(f"/api/social/desk/requests/{request['id']}/reply", json={"notes": "x"}, headers=BOB).status_code == 404

    assert client.post(f"/api/social/desk/requests/{request['id']}/start", headers=STYLIST).json()["status"] == "in_review"
    assert client.post(f"/api/social/desk/requests/{request['id']}/start", headers=STYLIST).status_code == 409
    # Client can't cancel once started
    assert client.post(f"/api/social/stylist-requests/{request['id']}/cancel", headers=ALICE).status_code == 409

    # Outfits may only use shared items
    bad = {"notes": "Try this", "outfits": [{"name": "Bad", "item_ids": [shared[0], ids[6]]}]}
    assert client.post(f"/api/social/desk/requests/{request['id']}/reply", json=bad, headers=STYLIST).status_code == 400

    good = {"notes": "Lovely basics", "outfits": [{"name": "Office", "item_ids": [shared[0], shared[3], shared[0]]}]}
    replied = client.post(f"/api/social/desk/requests/{request['id']}/reply", json=good, headers=STYLIST)
    assert replied.status_code == 200, replied.text
    assert replied.json()["status"] == "completed"
    assert client.post(f"/api/social/desk/requests/{request['id']}/reply", json=good, headers=STYLIST).status_code == 409

    mine = client.get(f"/api/social/stylist-requests/{request['id']}", headers=ALICE).json()
    assert mine["notes"] == "Lovely basics"
    assert [item["id"] for item in mine["recommended_outfits"][0]["items"]] == [shared[0], shared[3]]
    stats = client.get("/api/social/desk/requests", headers=STYLIST).json()["stats"]
    assert stats == {"open": 0, "completed": 1, "earned_cents": 5000 - payments.platform_fee(5000)}

    with engine.connect() as connection:
        kinds = connection.execute(text("SELECT kind FROM notifications ORDER BY id")).scalars().all()
    assert kinds == ["stylist_request", "stylist_reply"]


def test_cannot_book_yourself(client, add_item):
    profile = become_stylist(client)
    item = add_item("stella")
    response = client.post("/api/social/stylist-requests", json={"stylist_id": profile["id"], "item_ids": [item]}, headers=STYLIST)
    assert response.status_code == 400


def test_stylists_feature_flag(client, monkeypatch):
    monkeypatch.setenv("FEATURE_STYLISTS", "false")
    assert client.get("/api/social/stylists", headers=ALICE).status_code == 404
