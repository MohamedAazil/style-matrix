"""Ask-friends polls: owner endpoints and the public voting page."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from app.database import engine
from conftest import as_user

ALICE = as_user("alice")
VOTER = {"X-Voter-Token": "browser-token-0001"}


def make_poll(client, seeded_wardrobe, **overrides):
    by_slot = seeded_wardrobe["by_slot"]
    body = {
        "question": "Dinner tonight?",
        "options": [
            {"label": "Casual", "item_ids": [by_slot["top"][0], by_slot["bottom"][0], by_slot["shoes"][0]]},
            {"item_ids": [by_slot["full"][0], by_slot["shoes"][1]]},
        ],
        **overrides,
    }
    response = client.post("/api/social/polls", json=body, headers=ALICE)
    assert response.status_code == 201, response.text
    return response.json()


def token_of(poll):
    return poll["share_url"].rsplit("/", 1)[1]


def test_create_poll_returns_share_link_and_owner_view(client, seeded_wardrobe):
    poll = make_poll(client, seeded_wardrobe)
    assert poll["share_url"].startswith("https://app.example.test/p/poll/")
    assert len(token_of(poll)) >= 32
    assert poll["status"] == "open"
    assert poll["total_votes"] == 0
    assert [option["label"] for option in poll["options"]] == ["Casual", None]
    assert poll["options"][0]["items"][0]["url"] == "https://example.test/items/0.png"
    assert poll["options"][0]["item_ids"] == [seeded_wardrobe["by_slot"]["top"][0], seeded_wardrobe["by_slot"]["bottom"][0],
                                             seeded_wardrobe["by_slot"]["shoes"][0]]


def test_create_poll_from_saved_outfit(client, seeded_wardrobe):
    by_slot = seeded_wardrobe["by_slot"]
    saved = client.post("/api/wardrobe/saved-outfits", json={"name": "Office", "item_ids": [by_slot["top"][1], by_slot["bottom"][1]]},
                        headers=ALICE).json()
    poll = make_poll(client, seeded_wardrobe, options=[
        {"saved_outfit_id": saved["id"]}, {"item_ids": [by_slot["full"][0]]},
    ])
    assert poll["options"][0]["label"] == "Office"
    assert poll["options"][0]["item_ids"] == [by_slot["top"][1], by_slot["bottom"][1]]


def test_create_poll_validation(client, seeded_wardrobe, add_item):
    ids = seeded_wardrobe["ids"]
    one = {"options": [{"item_ids": [ids[0]]}]}
    assert client.post("/api/social/polls", json=one, headers=ALICE).status_code == 422
    five = {"options": [{"item_ids": [item]} for item in ids[:5]]}
    assert client.post("/api/social/polls", json=five, headers=ALICE).status_code == 422
    same = {"options": [{"item_ids": [ids[0], ids[1]]}, {"item_ids": [ids[1], ids[0]]}]}
    assert client.post("/api/social/polls", json=same, headers=ALICE).status_code == 400
    both = {"options": [{"item_ids": [ids[0]], "saved_outfit_id": 1}, {"item_ids": [ids[1]]}]}
    assert client.post("/api/social/polls", json=both, headers=ALICE).status_code == 422
    # Someone else's clothes
    bob_item = add_item("bob")
    stolen = {"options": [{"item_ids": [bob_item]}, {"item_ids": [ids[1]]}]}
    assert client.post("/api/social/polls", json=stolen, headers=ALICE).status_code == 404
    too_long = {"options": [{"item_ids": [ids[0]]}, {"item_ids": [ids[1]]}], "expires_in_hours": 24 * 8}
    assert client.post("/api/social/polls", json=too_long, headers=ALICE).status_code == 422


def test_public_poll_exposes_only_images_and_categories(client, seeded_wardrobe):
    poll = make_poll(client, seeded_wardrobe)
    response = client.get(f"/api/public/social/polls/{token_of(poll)}")
    assert response.status_code == 200
    data = response.json()
    assert data["question"] == "Dinner tonight?"
    assert data["results"] is None and data["total_votes"] is None
    for option in data["options"]:
        for item in option["items"]:
            assert set(item) == {"url", "category"}
    flat = str(data)
    for secret in ("item_ids", "White tee", "user_id", "price", "share_url", "'id'"):
        assert secret not in flat


def test_unknown_token_is_404(client, seeded_wardrobe):
    assert client.get("/api/public/social/polls/not-a-real-token-at-all-xyz").status_code == 404
    assert client.get("/api/public/social/polls/short").status_code == 404


def test_vote_once_per_browser_then_see_results(client, seeded_wardrobe, db):
    poll = make_poll(client, seeded_wardrobe)
    token = token_of(poll)
    response = client.post(f"/api/public/social/polls/{token}/vote", json={"option": 1, "comment": "  The dress!  "}, headers=VOTER)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["my_vote"] == 1
    assert data["total_votes"] == 1
    assert [row["votes"] for row in data["results"]] == [0, 1]

    again = client.post(f"/api/public/social/polls/{token}/vote", json={"option": 0}, headers=VOTER)
    assert again.status_code == 409

    # Reloading the page with the same browser shows the vote
    assert client.get(f"/api/public/social/polls/{token}", headers=VOTER).json()["my_vote"] == 1

    client.post(f"/api/public/social/polls/{token}/vote", json={"option": 0}, headers={"X-Voter-Token": "browser-token-0002"})
    owner = client.get(f"/api/social/polls/{poll['id']}", headers=ALICE).json()
    assert owner["total_votes"] == 2
    assert owner["leader"] is None  # tie
    assert owner["comments"][0]["comment"] == "The dress!"
    assert owner["comments"][0]["position"] == 1

    # The browser token itself is never stored
    with engine.connect() as connection:
        hashes = connection.execute(text("SELECT voter_hash FROM poll_votes")).scalars().all()
    assert all("browser-token" not in value for value in hashes)

    # Owner gets one inbox notification for the first vote
    with engine.connect() as connection:
        kinds = connection.execute(text("SELECT kind FROM notifications")).scalars().all()
    assert kinds == ["poll_result"]


def test_vote_requires_valid_token_and_option(client, seeded_wardrobe):
    token = token_of(make_poll(client, seeded_wardrobe))
    assert client.post(f"/api/public/social/polls/{token}/vote", json={"option": 0}).status_code == 400
    assert client.post(f"/api/public/social/polls/{token}/vote", json={"option": 0}, headers={"X-Voter-Token": "x"}).status_code == 400
    assert client.post(f"/api/public/social/polls/{token}/vote", json={"option": 3}, headers=VOTER).status_code == 400
    long_comment = {"option": 0, "comment": "a" * 281}
    assert client.post(f"/api/public/social/polls/{token}/vote", json=long_comment, headers=VOTER).status_code == 422


def test_closed_and_expired_polls_reject_votes(client, seeded_wardrobe):
    poll = make_poll(client, seeded_wardrobe)
    closed = client.post(f"/api/social/polls/{poll['id']}/close", headers=ALICE).json()
    assert closed["status"] == "closed"
    response = client.post(f"/api/public/social/polls/{token_of(poll)}/vote", json={"option": 0}, headers=VOTER)
    assert response.status_code == 410
    # Results are visible once voting ends
    assert client.get(f"/api/public/social/polls/{token_of(poll)}").json()["total_votes"] == 0

    second = make_poll(client, seeded_wardrobe)
    with engine.begin() as connection:
        connection.execute(text("UPDATE polls SET expires_at = :past WHERE id = :id"),
                           {"past": datetime.now(timezone.utc) - timedelta(minutes=1), "id": second["id"]})
    assert client.get(f"/api/social/polls/{second['id']}", headers=ALICE).json()["status"] == "expired"
    assert client.post(f"/api/public/social/polls/{token_of(second)}/vote", json={"option": 0}, headers=VOTER).status_code == 410


def test_votes_are_rate_limited(client, seeded_wardrobe):
    token = token_of(make_poll(client, seeded_wardrobe))
    statuses = [client.post(f"/api/public/social/polls/{token}/vote", json={"option": 0},
                            headers={"X-Voter-Token": f"browser-token-{index:04d}"}).status_code for index in range(25)]
    assert statuses[:20] == [200] * 20
    assert 429 in statuses[20:]


def test_owner_endpoints_are_scoped(client, seeded_wardrobe):
    poll = make_poll(client, seeded_wardrobe)
    bob = as_user("bob")
    assert client.get(f"/api/social/polls/{poll['id']}", headers=bob).status_code == 404
    assert client.post(f"/api/social/polls/{poll['id']}/close", headers=bob).status_code == 404
    assert client.delete(f"/api/social/polls/{poll['id']}", headers=bob).status_code == 404
    assert client.get("/api/social/polls", headers=bob).json()["results"] == []

    listing = client.get("/api/social/polls", headers=ALICE).json()["results"]
    assert [entry["id"] for entry in listing] == [poll["id"]]
    assert client.delete(f"/api/social/polls/{poll['id']}", headers=ALICE).status_code == 200
    assert client.get(f"/api/public/social/polls/{token_of(poll)}").status_code == 404


def test_deleted_items_fall_back_to_snapshot(client, seeded_wardrobe):
    poll = make_poll(client, seeded_wardrobe)
    full_id = seeded_wardrobe["by_slot"]["full"][0]
    shoes_id = seeded_wardrobe["by_slot"]["shoes"][1]
    for item_id in (full_id, shoes_id):
        assert client.delete(f"/api/wardrobe/items/{item_id}", headers=ALICE).status_code == 200
    owner = client.get(f"/api/social/polls/{poll['id']}", headers=ALICE).json()
    assert len(owner["options"][1]["items"]) == 2
    public = client.get(f"/api/public/social/polls/{token_of(poll)}").json()
    assert len(public["options"][1]["items"]) == 2


def test_polls_feature_flag(client, seeded_wardrobe, monkeypatch):
    poll = make_poll(client, seeded_wardrobe)
    monkeypatch.setenv("FEATURE_POLLS", "false")
    assert client.get("/api/social/polls", headers=ALICE).status_code == 404
    assert client.get(f"/api/public/social/polls/{token_of(poll)}").status_code == 404
