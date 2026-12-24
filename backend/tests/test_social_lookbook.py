"""Public profile, lookbook and style twins."""
from conftest import as_user, unit_vector

ALICE = as_user("alice")
BOB = as_user("bob")
CAROL = as_user("carol")


def save_outfit(client, headers, item_ids, name="Look"):
    response = client.post("/api/wardrobe/saved-outfits", json={"name": name, "item_ids": item_ids}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["id"]


def set_profile(client, headers, handle, **fields):
    body = {"handle": handle, "is_public": True, "show_in_twins": True, **fields}
    return client.put("/api/social/profile", json=body, headers=headers)


def test_profile_defaults_to_private(client):
    data = client.get("/api/social/profile", headers=ALICE).json()
    assert data["exists"] is False
    assert data["is_public"] is False and data["show_in_twins"] is False


def test_save_profile_and_handle_rules(client):
    response = set_profile(client, ALICE, "  @Alice.Style ", display_name="Alice", bio="Minimal", is_public=False, show_in_twins=True)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["handle"] == "alice.style"
    # Twins need a public profile
    assert data["show_in_twins"] is False
    assert data["public_url"] == "https://app.example.test/p/u/alice.style"

    assert set_profile(client, BOB, "alice.style").status_code == 409
    assert set_profile(client, BOB, "admin").status_code == 400
    assert set_profile(client, BOB, "a b").status_code == 400
    assert set_profile(client, BOB, "_bad").status_code == 400

    check = client.get("/api/social/handles/alice.style/available", headers=BOB).json()
    assert check["available"] is False
    assert client.get("/api/social/handles/alice.style/available", headers=ALICE).json()["available"] is True
    assert client.get("/api/social/handles/bobby/available", headers=BOB).json()["available"] is True


def test_lookbook_entries_crud_and_public_page(client, seeded_wardrobe):
    by_slot = seeded_wardrobe["by_slot"]
    first = save_outfit(client, ALICE, [by_slot["top"][0], by_slot["bottom"][0]], "Weekend")
    second = save_outfit(client, ALICE, [by_slot["full"][0]], "Party")
    set_profile(client, ALICE, "alice", is_public=False, show_in_twins=False)

    one = client.post("/api/social/lookbook", json={"saved_outfit_id": first, "caption": "Saturday coffee"}, headers=ALICE)
    assert one.status_code == 201
    two = client.post("/api/social/lookbook", json={"saved_outfit_id": second}, headers=ALICE)
    assert client.post("/api/social/lookbook", json={"saved_outfit_id": first}, headers=ALICE).status_code == 409

    # Private profile: the public page is hidden
    assert client.get("/api/public/social/u/alice").status_code == 404

    set_profile(client, ALICE, "alice", bio="Hello", show_in_twins=False)
    public = client.get("/api/public/social/u/ALICE").json()
    assert public["handle"] == "alice"
    assert [entry["caption"] for entry in public["entries"]] == ["Saturday coffee", None]
    for entry in public["entries"]:
        for item in entry["items"]:
            assert set(item) == {"url", "category"}
    assert "price" not in str(public) and "'id'" not in str(public)

    order = client.put("/api/social/lookbook/order", json={"entry_ids": [two.json()["id"], one.json()["id"]]}, headers=ALICE)
    assert order.status_code == 200
    assert client.put("/api/social/lookbook/order", json={"entry_ids": [one.json()["id"]]}, headers=ALICE).status_code == 400
    assert [entry["name"] for entry in client.get("/api/social/lookbook", headers=ALICE).json()["results"]] == ["Party", "Weekend"]

    assert client.patch(f"/api/social/lookbook/{one.json()['id']}", json={"caption": "New"}, headers=ALICE).json()["caption"] == "New"
    assert client.patch(f"/api/social/lookbook/{one.json()['id']}", json={"caption": "x"}, headers=BOB).status_code == 404
    assert client.delete(f"/api/social/lookbook/{one.json()['id']}", headers=BOB).status_code == 404
    assert client.delete(f"/api/social/lookbook/{one.json()['id']}", headers=ALICE).status_code == 200
    assert len(client.get("/api/public/social/u/alice").json()["entries"]) == 1


def test_cannot_publish_someone_elses_outfit(client, seeded_wardrobe):
    outfit = save_outfit(client, ALICE, [seeded_wardrobe["ids"][0]])
    assert client.post("/api/social/lookbook", json={"saved_outfit_id": outfit}, headers=BOB).status_code == 404


def test_delete_profile_unpublishes_everything(client, seeded_wardrobe):
    outfit = save_outfit(client, ALICE, [seeded_wardrobe["ids"][0]])
    set_profile(client, ALICE, "alice")
    client.post("/api/social/lookbook", json={"saved_outfit_id": outfit}, headers=ALICE)
    assert client.delete("/api/social/profile", headers=ALICE).status_code == 200
    assert client.get("/api/public/social/u/alice").status_code == 404
    assert client.get("/api/social/lookbook", headers=ALICE).json()["results"] == []


def wardrobe(add_item, owner, axes):
    return [add_item(owner, embedding=unit_vector(axis), image_url=f"https://example.test/{owner}/{axis}.png") for axis in axes]


def test_style_twins_rank_by_wardrobe_similarity(client, add_item):
    wardrobe(add_item, "alice", [0, 1, 2])
    bob_items = wardrobe(add_item, "bob", [0, 1, 3])     # close to alice
    wardrobe(add_item, "carol", [7, 8, 9])               # far from alice
    wardrobe(add_item, "dave", [0, 1, 2])                # identical but opted out
    set_profile(client, ALICE, "alice")
    set_profile(client, BOB, "bob")
    set_profile(client, CAROL, "carol")
    set_profile(client, as_user("dave"), "dave", show_in_twins=False)
    bob_outfit = save_outfit(client, BOB, bob_items[:2], "Bob look")
    client.post("/api/social/lookbook", json={"saved_outfit_id": bob_outfit, "caption": "Monday"}, headers=BOB)

    twins = client.get("/api/social/twins", headers=ALICE).json()["results"]
    assert [twin["handle"] for twin in twins] == ["bob", "carol"]
    assert twins[0]["match"] > twins[1]["match"]
    assert twins[0]["preview"][0] == {"url": "https://example.test/bob/0.png", "category": "17"}

    feed = client.get("/api/social/twins/feed", headers=ALICE).json()["results"]
    assert [(post["handle"], post["caption"]) for post in feed] == [("bob", "Monday")]
    assert all(set(item) == {"url", "category"} for post in feed for item in post["items"])


def test_twins_require_opt_in_and_enough_clothes(client, add_item):
    assert client.get("/api/social/twins", headers=ALICE).status_code == 403
    set_profile(client, ALICE, "alice", show_in_twins=False)
    assert client.get("/api/social/twins/feed", headers=ALICE).status_code == 403
    wardrobe(add_item, "alice", [0])
    set_profile(client, ALICE, "alice")
    data = client.get("/api/social/twins", headers=ALICE).json()
    assert data["results"] == [] and data["wardrobe_size"] == 1


def test_private_profiles_never_show_as_twins(client, add_item):
    wardrobe(add_item, "alice", [0, 1, 2])
    wardrobe(add_item, "bob", [0, 1, 2])
    set_profile(client, ALICE, "alice")
    set_profile(client, BOB, "bob")
    set_profile(client, BOB, "bob", is_public=False)
    assert client.get("/api/social/twins", headers=ALICE).json()["results"] == []


def test_lookbook_feature_flag(client, monkeypatch):
    set_profile(client, ALICE, "alice")
    monkeypatch.setenv("FEATURE_LOOKBOOK", "false")
    assert client.get("/api/social/profile", headers=ALICE).status_code == 404
    assert client.get("/api/public/social/u/alice").status_code == 404
