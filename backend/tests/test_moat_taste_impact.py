"""Taste model and sustainability dashboard (f6)."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from app import services, suggestion_hooks
from app.database import engine
from app.moat import impact_factors, taste
from app.suggestion_hooks import SuggestionContext
from conftest import as_user

ALICE = as_user("alice")


@pytest.fixture(autouse=True)
def fresh_taste_state():
    taste.reset_state()
    yield
    taste.reset_state()


def like(client, item_ids, liked=True, user=ALICE):
    response = client.post("/api/feedback/", json={"item_ids": item_ids, "liked": liked}, headers=user)
    assert response.status_code == 200


def wear(client, item_ids, user=ALICE):
    response = client.post("/api/wardrobe/wear-today", json={"item_ids": item_ids}, headers=user)
    assert response.status_code == 200
    return response.json()["outfit_key"]


def insert_wear(user_db_id, item_id, worn_at):
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO wear_events (user_id, item_id, outfit_key, worn_at) VALUES (:u, :i, :k, :w)"
        ), {"u": user_db_id, "i": item_id, "k": f"k-{item_id}-{worn_at.isoformat()}", "w": worn_at})


def outfit(score, *ids):
    slots = ["top", "bottom", "shoes"]
    return {"score": score, "outfit": {slots[n]: {"id": item_id, "url": f"u{item_id}"} for n, item_id in enumerate(ids)}}


# --- Taste model ----------------------------------------------------------------

def test_taste_not_ready_without_signals(seeded_wardrobe, client):
    response = client.get("/api/moat/taste", headers=ALICE)
    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is False
    assert body["signals"] == {"likes": 0, "dislikes": 0, "saved_outfits": 0, "wears": 0}
    assert body["loved_items"] == []
    assert body["personalization_enabled"] is True


def test_taste_learns_categories_colors_and_vector(seeded_wardrobe, client):
    tee, oxford, sweater = seeded_wardrobe["by_slot"]["top"]
    jeans, chinos = seeded_wardrobe["by_slot"]["bottom"]
    like(client, [tee, jeans])
    like(client, [oxford, jeans])
    like(client, [sweater, chinos], liked=False)
    client.post("/api/wardrobe/saved-outfits", json={"name": "Weekend", "item_ids": [tee, jeans]}, headers=ALICE)

    body = client.get("/api/moat/taste", headers=ALICE).json()
    assert body["ready"] is True
    assert body["signals"]["likes"] == 2 and body["signals"]["dislikes"] == 1 and body["signals"]["saved_outfits"] == 1
    assert body["top_categories"][0]["category"] == "25"  # jeans: liked twice and saved
    assert body["top_categories"][0]["name"] == "Jeans"
    avoided = {entry["category"] for entry in body["avoided_categories"]}
    assert {"15", "21"} <= avoided
    assert body["top_colors"][0]["color"] == "indigo"
    assert body["loved_items"][0]["id"] in (tee, jeans)
    assert {item["id"] for item in body["avoided_items"]} & {sweater, chinos}
    assert 0 < body["confidence"] <= 1

    with engine.connect() as connection:
        row = connection.execute(text("SELECT positive_count, negative_count, vector IS NOT NULL FROM taste_profiles")).one()
    assert row == (3, 1, True)


def test_taste_is_scoped_to_user(seeded_wardrobe, client, add_item):
    tee, oxford, _ = seeded_wardrobe["by_slot"]["top"]
    jeans, _ = seeded_wardrobe["by_slot"]["bottom"]
    like(client, [tee, jeans])
    like(client, [oxford, jeans])
    like(client, [tee, oxford])
    add_item("bob", category="40")
    body = client.get("/api/moat/taste", headers=as_user("bob")).json()
    assert body["ready"] is False
    assert body["top_categories"] == []


def test_profile_recomputes_when_signals_change(seeded_wardrobe, client, db):
    tee = seeded_wardrobe["by_slot"]["top"][0]
    jeans = seeded_wardrobe["by_slot"]["bottom"][0]
    user_db_id = seeded_wardrobe["user_db_id"]
    first = taste.ensure_profile(db, user_db_id)
    assert first.positive_count == 0
    key = wear(client, [tee, jeans])
    db.expire_all()
    assert taste.ensure_profile(db, user_db_id).positive_count == 2
    client.post("/api/wardrobe/undo-wear", json={"outfit_key": key}, headers=ALICE)
    db.expire_all()
    assert taste.ensure_profile(db, user_db_id).positive_count == 0


def test_recompute_endpoint(seeded_wardrobe, client):
    like(client, [seeded_wardrobe["by_slot"]["top"][0]])
    response = client.post("/api/moat/taste/recompute", headers=ALICE)
    assert response.status_code == 200
    assert response.json()["signals"]["likes"] == 1


def train_jeans_lover(client, seeded_wardrobe):
    tee, oxford, sweater = seeded_wardrobe["by_slot"]["top"]
    jeans, chinos = seeded_wardrobe["by_slot"]["bottom"]
    for _ in range(3):
        like(client, [tee, jeans])
        like(client, [oxford, jeans])
    like(client, [sweater, chinos], liked=False)
    for _ in range(4):
        wear(client, [jeans])
    return jeans, chinos, sweater, tee


def test_reranker_lifts_outfits_matching_taste(seeded_wardrobe, client, db):
    jeans, chinos, sweater, tee = train_jeans_lover(client, seeded_wardrobe)
    ctx = SuggestionContext(db=db, user_db_id=seeded_wardrobe["user_db_id"], prompt="casual")
    outfits = [outfit(0.71, sweater, chinos), outfit(0.70, tee, jeans)]
    result = taste.taste_reranker(ctx, outfits)
    assert result[0]["outfit"]["top"]["id"] == tee
    assert result[0]["previous_rank"] == 1
    assert result[0]["taste_adjustment"] > 0 > result[1]["taste_adjustment"]
    assert abs(result[0]["taste_adjustment"]) <= taste.TASTE_WEIGHT
    assert ctx.extras["taste"]["moved"] == 2 and ctx.extras["taste"]["top_changed"] is True
    assert outfits[0]["score"] == 0.71  # input untouched

    impact = client.get("/api/moat/taste", headers=ALICE).json()["recent_impact"]
    assert impact["runs"] == 1 and impact["top_changed_share"] == 1.0


def test_reranker_respects_personalize_flags(seeded_wardrobe, client, db, monkeypatch):
    jeans, chinos, sweater, tee = train_jeans_lover(client, seeded_wardrobe)
    outfits = [outfit(0.71, sweater, chinos), outfit(0.70, tee, jeans)]
    user_db_id = seeded_wardrobe["user_db_id"]

    # Through the hook: personalize=False skips every reranker
    monkeypatch.setattr(suggestion_hooks, "_rerankers", [taste.taste_reranker])
    off = SuggestionContext(db=db, user_db_id=user_db_id, prompt="x", personalize=False)
    assert suggestion_hooks.rerank(off, outfits) == outfits

    # Server-side setting off
    response = client.put("/api/moat/taste/settings", json={"personalization_enabled": False}, headers=ALICE)
    assert response.json() == {"personalization_enabled": False}
    db.expire_all()
    ctx = SuggestionContext(db=db, user_db_id=user_db_id, prompt="x")
    assert suggestion_hooks.rerank(ctx, outfits) == outfits
    assert client.get("/api/moat/taste", headers=ALICE).json()["personalization_enabled"] is False

    # Feature flag off
    client.put("/api/moat/taste/settings", json={"personalization_enabled": True}, headers=ALICE)
    db.expire_all()
    monkeypatch.setenv("FEATURE_TASTE_MODEL", "false")
    assert taste.taste_reranker(ctx, outfits) == outfits


def test_reranker_waits_for_enough_signals(seeded_wardrobe, client, db):
    like(client, [seeded_wardrobe["by_slot"]["top"][0]])
    ctx = SuggestionContext(db=db, user_db_id=seeded_wardrobe["user_db_id"], prompt="x")
    outfits = [outfit(0.5, seeded_wardrobe["by_slot"]["top"][1])]
    assert taste.taste_reranker(ctx, outfits) == outfits
    assert ctx.extras["taste"]["reason"] == "not_enough_signals"


def test_taste_reranker_is_registered():
    assert taste.taste_reranker in suggestion_hooks._rerankers


def test_compare_shows_shift(seeded_wardrobe, client, monkeypatch):
    jeans, chinos, sweater, tee = train_jeans_lover(client, seeded_wardrobe)
    calls = []

    def fake_suggest(**kwargs):
        calls.append(kwargs)
        return [outfit(0.71, sweater, chinos), outfit(0.70, tee, jeans)]

    monkeypatch.setattr(services, "suggest_outfit_from_text", fake_suggest)
    response = client.post("/api/moat/taste/compare", json={"prompt": "date night"}, headers=ALICE)
    assert response.status_code == 200
    body = response.json()
    assert calls[0]["personalize"] is False and calls[0]["prompt"] == "date night" and calls[0]["user_id"] == "alice"
    assert body["ready"] is True
    assert body["baseline"][0]["outfit"]["top"]["id"] == sweater
    assert body["personalized"][0]["outfit"]["top"]["id"] == tee
    assert body["stats"]["top_changed"] is True


def test_compare_before_ready_returns_baseline(seeded_wardrobe, client, monkeypatch):
    monkeypatch.setattr(services, "suggest_outfit_from_text", lambda **kwargs: [outfit(0.5, 1)])
    body = client.post("/api/moat/taste/compare", json={"prompt": ""}, headers=ALICE).json()
    assert body["ready"] is False
    assert body["personalized"] == body["baseline"]


def test_taste_endpoints_need_login_and_feature(client, monkeypatch):
    assert client.get("/api/moat/taste").status_code == 422
    monkeypatch.setenv("FEATURE_TASTE_MODEL", "false")
    assert client.get("/api/moat/taste", headers=ALICE).status_code == 404


# --- Sustainability -------------------------------------------------------------

def test_impact_empty_wardrobe(client):
    response = client.get("/api/moat/impact", headers=ALICE)
    assert response.status_code == 200
    body = response.json()
    assert body["estimate"] is True
    assert body["totals"]["items"] == 0
    assert body["totals"]["average_cost_per_wear"] is None
    assert len(body["monthly"]) == 12
    assert body["share"] == {"enabled": False, "url": None}
    assert body["sources"]


def test_impact_numbers(seeded_wardrobe, client):
    user_db_id = seeded_wardrobe["user_db_id"]
    tee = seeded_wardrobe["by_slot"]["top"][0]          # $20
    jeans = seeded_wardrobe["by_slot"]["bottom"][0]     # $90
    now = datetime.now(timezone.utc)
    for days_ago in (200, 40, 10, 2):
        insert_wear(user_db_id, jeans, now - timedelta(days=days_ago))
    insert_wear(user_db_id, tee, now - timedelta(days=1))

    body = client.get("/api/moat/impact", headers=ALICE).json()
    totals = body["totals"]
    assert totals["items"] == 11
    assert totals["wardrobe_value"] == 945.0
    assert totals["total_wears"] == 5
    assert totals["rewears"] == 3
    assert totals["average_cost_per_wear"] == round(110 / 5, 2)
    assert totals["utilisation_rate"] == round(2 / 11, 3)
    jeans_factor = impact_factors.SLOT_FACTORS["bottom"]
    expected_co2 = jeans_factor["co2e_kg"] * 3 / impact_factors.TYPICAL_WEARS_PER_GARMENT
    assert totals["co2e_saved_kg"] == round(expected_co2, 1)
    assert totals["water_saved_l"] == round(jeans_factor["water_l"] * 3 / impact_factors.TYPICAL_WEARS_PER_GARMENT)
    assert totals["unworn_value"] == 945.0 - 110.0
    assert body["best_cost_per_wear"][0]["id"] == tee  # 20/1 = 20 vs jeans 90/4 = 22.5
    assert body["worst_cost_per_wear"][0]["id"] == jeans
    assert body["worst_cost_per_wear"][0]["cost_per_wear"] == 22.5
    assert body["unworn_items"][0]["name"] == "Navy blazer"
    assert sum(month["wears"] for month in body["monthly"]) == 5
    assert sum(month["rewears"] for month in body["monthly"]) == 3
    bottoms = next(slot for slot in body["by_slot"] if slot["slot"] == "bottom")
    assert bottoms["rewears"] == 3 and bottoms["items"] == 2
    assert body["equivalents"]["km_not_driven"] > 0


def test_impact_excludes_sold_items_from_value(seeded_wardrobe, client):
    blazer = seeded_wardrobe["by_slot"]["outer"][0]
    with engine.begin() as connection:
        connection.execute(text("UPDATE clothing_items SET resale_status = 'sold' WHERE id = :id"), {"id": blazer})
    totals = client.get("/api/moat/impact", headers=ALICE).json()["totals"]
    assert totals["items"] == 10
    assert totals["wardrobe_value"] == 795.0
    assert totals["sold_items"] == 1


def test_impact_share_card_lifecycle(seeded_wardrobe, client):
    jeans = seeded_wardrobe["by_slot"]["bottom"][0]
    wear(client, [jeans])
    created = client.post("/api/moat/impact/share", headers=ALICE).json()
    assert created["enabled"] is True
    assert created["url"].startswith("https://app.example.test/p/impact/")
    token = created["url"].rsplit("/", 1)[1]
    assert len(token) >= 32
    # Idempotent
    assert client.post("/api/moat/impact/share", headers=ALICE).json()["url"] == created["url"]
    assert client.get("/api/moat/impact", headers=ALICE).json()["share"]["url"] == created["url"]

    public = client.get(f"/api/public/moat/impact/{token}")
    assert public.status_code == 200
    body = public.json()
    assert body["totals"]["total_wears"] == 1
    serialized = str(body)
    for private in ("wardrobe_value", "price", "Dark jeans", "example.test/items", "alice", "cost_per_wear"):
        assert private not in serialized

    assert client.delete("/api/moat/impact/share", headers=ALICE).json() == {"enabled": False, "url": None}
    assert client.get(f"/api/public/moat/impact/{token}").status_code == 404


def test_public_impact_unknown_token_and_rate_limit(client):
    assert client.get("/api/public/moat/impact/short").status_code == 404
    statuses = [client.get("/api/public/moat/impact/" + "x" * 32).status_code for _ in range(61)]
    assert statuses[0] == 404 and statuses[-1] == 429


def test_impact_feature_flag(client, monkeypatch):
    monkeypatch.setenv("FEATURE_SUSTAINABILITY", "false")
    assert client.get("/api/moat/impact", headers=ALICE).status_code == 404
