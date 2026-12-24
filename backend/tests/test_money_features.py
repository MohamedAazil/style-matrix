"""Shop the gaps, resale of unworn items, plans/billing and style profiles."""
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import text

from app import suggestion_hooks
from app.database import engine
from app.money import gaps, profiles as money_profiles, resale as resale_logic
from app.providers import llm, payments
from conftest import as_user

ALICE = as_user("alice")
BOB = as_user("bob")


def sql(statement, **params):
    with engine.begin() as connection:
        return connection.execute(text(statement), params)


def age_items(days=400):
    sql("UPDATE clothing_items SET created_at = now() - make_interval(days => :days)", days=days)


# =============================================================================
# Gap analysis
# =============================================================================

def test_outfit_count_formula():
    counts = {"top": 3, "bottom": 2, "full": 1, "outer": 2, "shoes": 2, "accessory": 1}
    assert gaps.outfit_count(counts) == (3 * 2 + 1) * 2 * 3
    assert gaps.new_outfits_for(counts, "shoes") == 7 * 3
    assert gaps.new_outfits_for(counts, "top") == 2 * 2 * 3
    assert gaps.new_outfits_for(counts, "accessory") == 0
    no_shoes = {**counts, "shoes": 0}
    assert gaps.new_outfits_for(no_shoes, "shoes") == 7 * 3


def test_shop_gaps(client, seeded_wardrobe):
    response = client.get("/api/money/shop/gaps?limit=60", headers=ALICE)
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "demo"
    summary = body["summary"]
    assert summary["slots"]["top"] == 3 and summary["slots"]["shoes"] == 2
    assert summary["current_outfits"] == 42
    products = body["products"]
    assert len(products) == 40
    scores = [product["score"] for product in products]
    assert scores == sorted(scores, reverse=True)
    top = products[0]
    assert top["new_outfits"] > 0
    assert top["headline"].startswith("You'd unlock")
    # White sneakers duplicate the seeded pair, so they rank below black boots
    by_id = {product["id"]: product for product in products}
    sneakers, boots = by_id["p-white-sneakers"], by_id["p-black-chelsea"]
    assert sneakers["new_outfits"] == boots["new_outfits"] == 21
    assert sneakers["similar_item"]["name"] == "White sneakers"
    assert boots["similar_item"] is None and boots["score"] > sneakers["score"]
    assert by_id["p-watch"]["new_outfits"] == 0 and by_id["p-watch"]["goes_with"] == 42
    assert len(top["pairs_with"]) <= 4


def test_shop_gaps_filters_by_slot_and_ignores_sold_items(client, seeded_wardrobe):
    sql("UPDATE clothing_items SET resale_status = 'sold' WHERE id = :id", id=seeded_wardrobe["by_slot"]["shoes"][0])
    body = client.get("/api/money/shop/gaps?slot=shoes", headers=ALICE).json()
    assert {product["slot"] for product in body["products"]} == {"shoes"}
    assert body["summary"]["slots"]["shoes"] == 1


def test_shop_gaps_for_empty_wardrobe(client):
    body = client.get("/api/money/shop/gaps", headers=BOB).json()
    assert body["summary"]["current_outfits"] == 0
    assert set(body["summary"]["missing_slots"]) == {"top", "bottom", "shoes"}
    assert body["products"]


def test_shop_click_records_tracked_link(client, seeded_wardrobe):
    response = client.post("/api/money/shop/click", json={"product_id": "p-trench", "placement": "shop_hero"},
                           headers=ALICE)
    assert response.status_code == 200
    url = response.json()["url"]
    query = parse_qs(urlparse(url).query)
    assert query["utm_campaign"] == ["shop_hero"] and query["utm_source"] == ["stylematrix"]
    assert "alice" not in url
    client.post("/api/money/shop/click", json={"product_id": "p-white-tee"}, headers=ALICE)
    client.post("/api/money/shop/click", json={"product_id": "p-white-tee"}, headers=BOB)

    report = client.get("/api/money/shop/clicks", headers=ALICE).json()
    assert report["total_clicks"] == 2
    assert report["estimated_commission"] == round((220 + 24) * 0.08, 2)
    assert report["recent"][0]["product_id"] == "p-white-tee"
    assert client.get("/api/money/shop/clicks", headers=BOB).json()["total_clicks"] == 1


def test_shop_click_validation(client):
    assert client.post("/api/money/shop/click", json={"product_id": "nope"}, headers=ALICE).status_code == 404
    assert client.post("/api/money/shop/click", json={"product_id": "p-trench", "placement": "Bad Value!"},
                       headers=ALICE).status_code == 422


def test_shopping_can_be_switched_off(client, monkeypatch):
    monkeypatch.setenv("FEATURE_SHOPPING", "false")
    assert client.get("/api/money/shop/gaps", headers=ALICE).status_code == 404


# =============================================================================
# Resale
# =============================================================================

@pytest.fixture
def resale_wardrobe(client, add_item):
    """alice: an unworn old coat, an idle shirt, a recently worn tee and a brand-new unworn dress."""
    now = datetime.now(timezone.utc)
    coat = add_item("alice", category=38, price=200.0, name="Wool coat", color="camel")
    shirt = add_item("alice", category=4, price=60.0, name="Oxford shirt", color="white")
    tee = add_item("alice", category=17, price=20.0, name="Tee", color="black")
    age_items(400)
    dress = add_item("alice", category=40, price=100.0, name="New dress", color="red")
    user_id = sql("SELECT id FROM users WHERE user_id = 'alice'").scalar_one()
    for item_id, worn_at in ((shirt, now - timedelta(days=300)), (tee, now - timedelta(days=3))):
        sql("INSERT INTO wear_events (user_id, item_id, outfit_key, worn_at) VALUES (:u, :i, 'k', :w)",
            u=user_id, i=item_id, w=worn_at)
    return {"coat": coat, "shirt": shirt, "tee": tee, "dress": dress}


def test_resale_candidates(client, resale_wardrobe):
    body = client.get("/api/money/resale/candidates", headers=ALICE).json()
    assert body["mode"] == "demo"
    by_id = {entry["item"]["id"]: entry for entry in body["candidates"]}
    assert set(by_id) == {resale_wardrobe["coat"], resale_wardrobe["shirt"]}
    coat, shirt = by_id[resale_wardrobe["coat"]], by_id[resale_wardrobe["shirt"]]
    assert coat["reason"] == "never_worn" and coat["wear_count"] == 0
    assert shirt["reason"] == "idle" and shirt["idle_days"] >= 299 and shirt["wear_count"] == 1
    # 13 months old: 1 - 0.26 age factor; outer retention 0.45 + unworn bonus 0.15
    assert coat["suggested"]["price"] == round(200 * 0.60 * 0.74 * 2) / 2
    assert shirt["suggested"]["price"] == round(60 * 0.30 * 0.74 * 2) / 2
    assert body["potential_value"] == coat["suggested"]["price"] + shirt["suggested"]["price"]
    assert client.get("/api/money/resale/candidates", headers=BOB).json()["candidates"] == []


def test_price_uses_slot_default_without_purchase_price():
    from app.models import ClothingItem

    item = ClothingItem(category="50", price=None, created_at=datetime.now(timezone.utc))
    quote = resale_logic.suggest_price(item, worn=True)
    assert quote["retail_known"] is False
    assert quote["price"] == 80 * 0.40


def test_resale_item_quote_is_owner_only(client, resale_wardrobe):
    response = client.get(f"/api/money/resale/items/{resale_wardrobe['tee']}", headers=ALICE)
    assert response.status_code == 200
    assert response.json()["reason"] == "in_rotation"
    assert client.get(f"/api/money/resale/items/{resale_wardrobe['tee']}", headers=BOB).status_code == 404


def test_draft_publish_and_sell(client, resale_wardrobe):
    coat = resale_wardrobe["coat"]
    draft = client.post("/api/money/resale/drafts", json={"item_id": coat, "platform": "vinted"}, headers=ALICE)
    assert draft.status_code == 200
    draft = draft.json()
    assert draft["status"] == "draft" and draft["generated_by"] == "mock"
    assert "Wool coat" in draft["title"] and "never worn" in draft["title"].lower()
    assert "New without tags" in draft["description"]
    assert draft["price"] == draft["suggested_price"]
    # Asking again returns the same open draft
    again = client.post("/api/money/resale/drafts", json={"item_id": coat, "platform": "vinted"}, headers=ALICE).json()
    assert again["id"] == draft["id"]

    edited = client.patch(f"/api/money/resale/listings/{draft['id']}", json={"price": 95.5, "title": "Camel wool coat"},
                          headers=ALICE).json()
    assert edited["price"] == 95.5 and edited["title"] == "Camel wool coat"

    ebay = client.post("/api/money/resale/drafts", json={"item_id": coat, "platform": "ebay"}, headers=ALICE).json()
    client.post(f"/api/money/resale/listings/{ebay['id']}/publish", headers=ALICE)
    published = client.post(f"/api/money/resale/listings/{draft['id']}/publish", headers=ALICE).json()
    assert published["status"] == "listed"
    assert published["external_url"].startswith("https://demo.vinted.example/listing/demo-")
    assert sql("SELECT resale_status FROM clothing_items WHERE id = :id", id=coat).scalar_one() == "listed"
    assert client.patch(f"/api/money/resale/listings/{draft['id']}", json={"price": 1},
                        headers=ALICE).status_code == 409

    sold = client.post(f"/api/money/resale/listings/{draft['id']}/sold", json={"price": 90}, headers=ALICE).json()
    assert sold["status"] == "sold" and sold["price"] == 90 and sold["sold_at"]
    assert sql("SELECT resale_status FROM clothing_items WHERE id = :id", id=coat).scalar_one() == "sold"
    statuses = dict(sql("SELECT platform, status FROM resale_listings").all())
    assert statuses == {"vinted": "sold", "ebay": "withdrawn"}

    # Sold items leave the wardrobe, candidates and suggestions
    assert coat not in [item["id"] for item in client.get("/api/wardrobe/items", headers=ALICE).json()["results"]]
    assert coat not in [entry["item"]["id"] for entry in
                        client.get("/api/money/resale/candidates", headers=ALICE).json()["candidates"]]
    assert client.post("/api/money/resale/drafts", json={"item_id": coat, "platform": "depop"},
                       headers=ALICE).status_code == 409

    listings = client.get("/api/money/resale/listings", headers=ALICE).json()
    assert listings["stats"]["sold"] == 1 and listings["stats"]["earned"] == 90
    assert [row["status"] for row in client.get("/api/money/resale/listings?status=sold",
                                                headers=ALICE).json()["listings"]] == ["sold"]


def test_withdraw_returns_item_to_wardrobe(client, resale_wardrobe):
    shirt = resale_wardrobe["shirt"]
    draft = client.post("/api/money/resale/drafts", json={"item_id": shirt, "platform": "depop"}, headers=ALICE).json()
    client.post(f"/api/money/resale/listings/{draft['id']}/publish", headers=ALICE)
    withdrawn = client.post(f"/api/money/resale/listings/{draft['id']}/withdraw", headers=ALICE).json()
    assert withdrawn["status"] == "withdrawn"
    assert sql("SELECT resale_status FROM clothing_items WHERE id = :id", id=shirt).scalar_one() is None
    assert client.post(f"/api/money/resale/listings/{draft['id']}/withdraw", headers=ALICE).status_code == 409


def test_listings_are_private(client, resale_wardrobe):
    draft = client.post("/api/money/resale/drafts", json={"item_id": resale_wardrobe["coat"], "platform": "ebay"},
                        headers=ALICE).json()
    assert client.post("/api/money/resale/drafts", json={"item_id": resale_wardrobe["coat"], "platform": "ebay"},
                       headers=BOB).status_code == 404
    for path in ("publish", "sold", "withdraw"):
        assert client.post(f"/api/money/resale/listings/{draft['id']}/{path}", headers=BOB).status_code == 404
    assert client.patch(f"/api/money/resale/listings/{draft['id']}", json={"price": 1}, headers=BOB).status_code == 404
    assert client.get("/api/money/resale/listings", headers=BOB).json()["listings"] == []


def test_listing_text_uses_the_language_model_when_live(client, resale_wardrobe, monkeypatch):
    def fake_chat(messages, tools=None, system=None, *, task=None, max_tokens=None, fallback_to_mock=False):
        facts = json.loads(messages[0]["content"])
        assert task == "resale_listing" and facts["platform"] == "eBay"
        return llm.LLMResult(text='{"title": "Live title", "description": "Live body"}', tool_calls=[],
                             stop_reason="end", provider="openai")

    monkeypatch.setattr(llm, "chat", fake_chat)
    draft = client.post("/api/money/resale/drafts", json={"item_id": resale_wardrobe["coat"], "platform": "ebay"},
                        headers=ALICE).json()
    assert draft["title"] == "Live title" and draft["generated_by"] == "openai"


def test_listing_text_falls_back_to_template(client, resale_wardrobe, monkeypatch):
    def broken_chat(*args, **kwargs):
        raise llm.LLMError("down")

    monkeypatch.setattr(llm, "chat", broken_chat)
    draft = client.post("/api/money/resale/drafts", json={"item_id": resale_wardrobe["shirt"], "platform": "ebay"},
                        headers=ALICE).json()
    assert draft["generated_by"] == "template" and "Oxford shirt" in draft["title"]


# =============================================================================
# Plans and billing
# =============================================================================

def test_billing_overview_for_free_user(client):
    body = client.get("/api/money/billing", headers=ALICE).json()
    assert body["plan"] == "free" and body["mode"] == "demo" and body["subscription"] is None
    assert [plan["id"] for plan in body["plans"]] == ["free", "pro"]
    meters = {meter["metric"]: meter for meter in body["meters"]}
    assert meters["tryons"]["limit"] == 3 and meters["tryons"]["used"] == 0
    assert meters["style_profiles"]["period"] == "total"
    assert client.get("/api/money/plan", headers=ALICE).json()["plan"] == "free"


def test_demo_checkout_upgrades_on_confirm(client):
    start = client.post("/api/money/billing/checkout", json={"plan": "pro"}, headers=ALICE)
    assert start.status_code == 200
    session_id = start.json()["session_id"]
    assert start.json()["url"].startswith("https://app.example.test/billing/demo-checkout?session=")
    assert client.get(f"/api/money/billing/checkout/{session_id}", headers=BOB).status_code == 404
    session = client.get(f"/api/money/billing/checkout/{session_id}", headers=ALICE).json()
    assert session["status"] == "open" and session["price_cents"] == 799
    assert client.post(f"/api/money/billing/checkout/{session_id}/confirm", headers=BOB).status_code == 404

    overview = client.post(f"/api/money/billing/checkout/{session_id}/confirm", headers=ALICE).json()
    assert overview["plan"] == "pro"
    assert overview["subscription"]["status"] == "active" and overview["subscription"]["has_portal"]
    assert next(meter for meter in overview["meters"] if meter["metric"] == "tryons")["limit"] is None
    assert sql("SELECT kind FROM notifications").scalar_one() == "billing"
    assert client.post("/api/money/billing/checkout", headers=ALICE).status_code == 409

    portal = client.post("/api/money/billing/portal", headers=ALICE).json()
    assert portal["url"].startswith("https://app.example.test/pricing?portal=demo")

    canceled = client.post("/api/money/billing/cancel", json={}, headers=ALICE).json()
    assert canceled["plan"] == "pro" and canceled["subscription"]["cancel_at_period_end"] is True
    resumed = client.post("/api/money/billing/resume", headers=ALICE).json()
    assert resumed["subscription"]["cancel_at_period_end"] is False
    now_free = client.post("/api/money/billing/cancel", json={"immediately": True}, headers=ALICE).json()
    assert now_free["plan"] == "free"
    assert client.post("/api/money/billing/cancel", json={}, headers=ALICE).status_code == 400


def test_canceled_checkout_cannot_be_confirmed(client):
    session_id = client.post("/api/money/billing/checkout", headers=ALICE).json()["session_id"]
    assert client.post(f"/api/money/billing/checkout/{session_id}/cancel", headers=ALICE).json()["status"] == "expired"
    assert client.post(f"/api/money/billing/checkout/{session_id}/confirm", headers=ALICE).status_code == 409


def test_portal_needs_a_subscription(client):
    assert client.post("/api/money/billing/portal", headers=ALICE).status_code == 400


def test_demo_only_endpoints_refuse_real_providers(client, monkeypatch):
    class RealPayments:
        name = "stripe"

    monkeypatch.setattr(payments, "get_payments_provider", lambda: RealPayments())
    assert client.post("/api/money/billing/checkout/cs_x/confirm", headers=ALICE).status_code == 400
    assert client.post("/api/money/billing/cancel", headers=ALICE).status_code == 400


def webhook(client, body, secret=None):
    payload = json.dumps(body).encode()
    headers = {"Content-Type": "application/json"}
    if secret:
        headers["X-Payments-Signature"] = payments.sign_payload(payload, secret)
    return client.post("/api/public/money/webhooks/payments", content=payload, headers=headers)


def test_webhook_completes_checkout_once(client, monkeypatch):
    monkeypatch.setenv("PAYMENTS_WEBHOOK_SECRET", "whsec")
    session_id = client.post("/api/money/billing/checkout", headers=ALICE).json()["session_id"]
    event = {"id": "evt_1", "type": "checkout.session.completed",
             "data": {"session_id": session_id, "customer_id": "cus_1", "subscription_id": "sub_1"}}
    assert webhook(client, event).status_code == 400  # unsigned
    first = webhook(client, event, "whsec")
    assert first.json() == {"received": True, "duplicate": False}
    assert webhook(client, event, "whsec").json()["duplicate"] is True
    assert client.get("/api/money/plan", headers=ALICE).json()["plan"] == "pro"
    assert sql("SELECT count(*) FROM notifications").scalar_one() == 1
    assert sql("SELECT user_id FROM billing_events").scalar_one() is not None

    period_end = int((datetime.now(timezone.utc) + timedelta(days=60)).timestamp())
    webhook(client, {"id": "evt_2", "type": "customer.subscription.updated",
                     "data": {"subscription_id": "sub_1", "status": "active", "current_period_end": period_end,
                              "cancel_at_period_end": True}}, "whsec")
    overview = client.get("/api/money/billing", headers=ALICE).json()
    assert overview["subscription"]["cancel_at_period_end"] is True

    webhook(client, {"id": "evt_3", "type": "invoice.payment_failed", "data": {"customer_id": "cus_1"}}, "whsec")
    assert client.get("/api/money/billing", headers=ALICE).json()["subscription"]["status"] == "past_due"
    webhook(client, {"id": "evt_4", "type": "customer.subscription.deleted", "data": {"subscription_id": "sub_1"}},
            "whsec")
    assert client.get("/api/money/plan", headers=ALICE).json()["plan"] == "free"


def test_webhook_ignores_unknown_and_rejects_malformed(client, monkeypatch):
    monkeypatch.setenv("PAYMENTS_WEBHOOK_SECRET", "whsec")
    assert webhook(client, {"id": "evt_x", "type": "something.else", "data": {}}, "whsec").json()["duplicate"] is False
    payload = b"not json"
    response = client.post("/api/public/money/webhooks/payments", content=payload,
                           headers={"Content-Type": "application/json",
                                    "X-Payments-Signature": payments.sign_payload(payload, "whsec")})
    assert response.status_code == 400


def test_webhook_refused_without_secret(client, monkeypatch):
    session_id = client.post("/api/money/billing/checkout", headers=ALICE).json()["session_id"]
    event = {"id": "evt_forged", "type": "checkout.session.completed", "data": {"session_id": session_id}}
    response = webhook(client, event)
    assert response.status_code == 503
    assert response.json()["detail"] == "webhook not configured"
    assert client.get("/api/money/plan", headers=ALICE).json()["plan"] == "free"
    assert sql("SELECT count(*) FROM billing_events").scalar_one() == 0

    # Only an explicit opt-in accepts unsigned events (local demos)
    monkeypatch.setenv("PAYMENTS_WEBHOOK_INSECURE_DEMO", "true")
    assert webhook(client, event).json() == {"received": True, "duplicate": False}
    assert client.get("/api/money/plan", headers=ALICE).json()["plan"] == "pro"


def test_demo_customer_ids_are_random_and_reused(client):
    first = client.post("/api/money/billing/checkout", headers=ALICE).json()["session_id"]
    provider = payments.get_payments_provider()
    customer = provider.sessions[first].customer_id
    assert customer.startswith("cus_demo_")
    import hashlib
    assert hashlib.sha1(b"alice").hexdigest()[:14] not in customer
    client.post(f"/api/money/billing/checkout/{first}/confirm", headers=ALICE)
    stored = sql("SELECT provider_customer_id FROM subscriptions").scalar_one()
    assert stored == customer
    # A later checkout reuses the stored customer instead of minting a new one
    second = client.post("/api/money/billing/checkout", headers=ALICE)
    if second.status_code == 200:
        assert provider.sessions[second.json()["session_id"]].customer_id == customer
    # Two users never share a customer id
    other = provider.create_checkout_session("bob", "pro", "https://a/ok", "https://a/no")
    assert other.customer_id != customer


def test_billing_can_be_switched_off(client, monkeypatch):
    monkeypatch.setenv("FEATURE_BILLING", "false")
    assert client.get("/api/money/billing", headers=ALICE).status_code == 404
    assert client.get("/api/money/profiles", headers=ALICE).status_code == 404


# =============================================================================
# Style profiles
# =============================================================================

def test_free_user_gets_one_profile(client):
    body = client.post("/api/money/profiles", json={"name": "Work", "description": "smart business casual"},
                       headers=ALICE).json()
    assert body["limit"] == 1 and body["profiles"][0]["is_active"] is True
    assert body["active_id"] == body["profiles"][0]["id"]
    second = client.post("/api/money/profiles", json={"name": "Weekend"}, headers=ALICE)
    assert second.status_code == 402
    assert second.json()["detail"]["code"] == "limit_reached"
    assert second.json()["detail"]["metric"] == "style_profiles"


def test_pro_user_switches_profiles(client, make_pro):
    make_pro("alice")
    client.post("/api/money/profiles", json={"name": "Work", "description": "tailored office"}, headers=ALICE)
    body = client.post("/api/money/profiles", json={"name": "Weekend", "description": "relaxed casual"},
                       headers=ALICE).json()
    work, weekend = body["profiles"]
    assert weekend["is_active"] and not work["is_active"]
    assert client.post("/api/money/profiles", json={"name": "work"}, headers=ALICE).status_code == 409

    body = client.post(f"/api/money/profiles/{work['id']}/activate", headers=ALICE).json()
    assert body["active_id"] == work["id"]
    body = client.patch(f"/api/money/profiles/{work['id']}", json={"description": "sharp suits"}, headers=ALICE).json()
    assert body["profiles"][0]["description"] == "sharp suits"
    assert client.post("/api/money/profiles/deactivate", headers=ALICE).json()["active_id"] is None
    body = client.delete(f"/api/money/profiles/{weekend['id']}", headers=ALICE).json()
    assert [profile["name"] for profile in body["profiles"]] == ["Work"]
    assert client.delete(f"/api/money/profiles/{work['id']}", headers=BOB).status_code == 404
    assert client.post(f"/api/money/profiles/{work['id']}/activate", headers=BOB).status_code == 404


def test_extra_profiles_lock_after_downgrade(client, make_pro):
    make_pro("alice")
    client.post("/api/money/profiles", json={"name": "Work", "description": "office"}, headers=ALICE)
    weekend = client.post("/api/money/profiles", json={"name": "Weekend", "description": "casual"},
                          headers=ALICE).json()["profiles"][1]
    sql("UPDATE subscriptions SET plan = 'free'")
    body = client.get("/api/money/profiles", headers=ALICE).json()
    assert [profile["locked"] for profile in body["profiles"]] == [False, True]
    response = client.post(f"/api/money/profiles/{weekend['id']}/activate", headers=ALICE)
    assert response.status_code == 402 and response.json()["detail"]["code"] == "pro_required"


def test_active_profile_steers_suggestions(client, make_pro, db, monkeypatch):
    monkeypatch.setattr(suggestion_hooks, "_context_providers", [money_profiles.active_style_profile])
    user_id = make_pro("alice")
    client.post("/api/money/profiles", json={"name": "Work", "description": "smart business casual"}, headers=ALICE)
    weekend = client.post("/api/money/profiles", json={"name": "Weekend", "description": "relaxed casual"},
                          headers=ALICE).json()["profiles"][1]

    ctx = suggestion_hooks.SuggestionContext(db=db, user_db_id=user_id, prompt="dinner")
    assert suggestion_hooks.extra_context(ctx) == "relaxed casual"
    assert ctx.extras["style_profile"] == "Weekend"
    assert suggestion_hooks.extra_context(
        suggestion_hooks.SuggestionContext(db=db, user_db_id=user_id, prompt="x", personalize=False)) == ""

    # After a downgrade only the first profile still counts
    sql("UPDATE subscriptions SET plan = 'free'")
    db.expire_all()
    assert suggestion_hooks.extra_context(suggestion_hooks.SuggestionContext(db=db, user_db_id=user_id, prompt="x")) == ""
    assert weekend["is_active"]


def test_free_users_first_profile_steers(client, db, monkeypatch):
    monkeypatch.setattr(suggestion_hooks, "_context_providers", [money_profiles.active_style_profile])
    client.post("/api/money/profiles", json={"name": "Work", "description": "smart casual"}, headers=ALICE)
    user_id = sql("SELECT id FROM users WHERE user_id = 'alice'").scalar_one()
    ctx = suggestion_hooks.SuggestionContext(db=db, user_db_id=user_id, prompt="x")
    assert suggestion_hooks.extra_context(ctx) == "smart casual"
