"""Tests for the shared foundation: config, providers, entitlements, hooks and helpers."""
import json
import sys
import types
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import entitlements, ratelimit, suggestion_hooks, tokens, weather as weather_module
from app.config import features_status, get_settings
from app.database import engine
from app.deps import require_cron_secret, require_feature
from app.models import User
from app.providers import affiliate, calendar, llm, payments, push, resale, tryon
from app import services
from app.wardrobe_ops import record_wear
from conftest import CRON_HEADERS, CRON_SECRET, as_user


# --- Health and features ----------------------------------------------------

def test_health_needs_no_login(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_features_default_to_demo_mode(client):
    response = client.get("/api/features")
    assert response.status_code == 200
    features = response.json()["features"]
    assert features["chat_stylist"] == {"enabled": True, "mode": "demo", "provider": "mock"}
    assert features["try_on"]["mode"] == "not_configured"
    assert features["billing"]["mode"] == "demo"
    assert features["trips"]["mode"] == "live"
    assert response.json()["llm"] == {"provider": "mock", "configured": False}


def test_features_reflect_configuration(client, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("LLM_API_KEY", "key")
    monkeypatch.setenv("LLM_MODEL", "some-model")
    monkeypatch.setenv("TRYON_API_TOKEN", "token")
    monkeypatch.setenv("TRYON_MODEL_VERSION", "version")
    monkeypatch.setenv("FEATURE_POLLS", "false")
    features = client.get("/api/features").json()["features"]
    assert features["chat_stylist"]["mode"] == "live"
    assert features["chat_stylist"]["provider"] == "anthropic"
    assert features["try_on"]["mode"] == "live"
    assert features["polls"]["enabled"] is False


def test_llm_without_model_stays_mock(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_API_KEY", "key")
    assert llm.provider_name() == "mock"
    assert features_status()["features"]["order_import"]["mode"] == "demo"


def test_unknown_llm_provider_falls_back_to_mock(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "something-else")
    assert get_settings().llm_provider == "mock"


# --- Dependencies -----------------------------------------------------------

def make_app():
    app = FastAPI()

    @app.get("/job", dependencies=[Depends(require_cron_secret)])
    def job():
        return {"ran": True}

    @app.get("/polls", dependencies=[Depends(require_feature("polls"))])
    def polls():
        return {"ok": True}

    return TestClient(app)


def test_cron_secret_required():
    client = make_app()
    assert client.get("/job").status_code == 401
    assert client.get("/job", headers={"X-Cron-Secret": "wrong"}).status_code == 401
    assert client.get("/job", headers=CRON_HEADERS).json() == {"ran": True}


def test_cron_refused_when_secret_unset(monkeypatch):
    monkeypatch.delenv("CRON_SECRET")
    assert make_app().get("/job", headers={"X-Cron-Secret": ""}).status_code == 401


def test_feature_flag_turns_endpoint_off(monkeypatch):
    client = make_app()
    assert client.get("/polls").status_code == 200
    monkeypatch.setenv("FEATURE_POLLS", "off")
    assert client.get("/polls").status_code == 404


# --- Tokens and rate limiting -----------------------------------------------

def test_tokens_are_unguessable_and_hashable():
    first, second = tokens.new_token(), tokens.new_token()
    assert first != second and len(first) >= 32
    assert tokens.tokens_match(first, tokens.hash_token(first))
    assert not tokens.tokens_match(second, tokens.hash_token(first))


def test_rate_limiter():
    for _ in range(3):
        ratelimit.enforce("voter", limit=3, window_seconds=60)
    with pytest.raises(HTTPException) as error:
        ratelimit.enforce("voter", limit=3, window_seconds=60)
    assert error.value.status_code == 429
    ratelimit.enforce("someone-else", limit=3, window_seconds=60)


# --- Weather ----------------------------------------------------------------

def test_weather_uses_the_fake(weather):
    weather.temperature = 4.0
    weather.weather_code = 61
    assert weather_module.current_weather(51.5, -0.12) == {"temperature": 4.0, "condition": "rain"}
    place = weather_module.geocode("lisbon")
    assert place["name"] == "Lisbon" and place["latitude"] == 48.85
    assert weather_module.geocode("nowhere") is None
    days = weather_module.daily_forecast(48.85, 2.35, date(2027, 1, 1), date(2027, 1, 3))
    assert [day["date"] for day in days] == ["2027-01-01", "2027-01-02", "2027-01-03"]
    assert days[0]["condition"] == "clear"


def test_weather_codes():
    assert weather_module.condition_for(0) == "clear"
    assert weather_module.condition_for(3) == "cloudy"
    assert weather_module.condition_for(73) == "snow"
    assert weather_module.condition_for(95) == "rain"


# --- LLM adapter ------------------------------------------------------------

def test_mock_default_answer():
    result = llm.chat([{"role": "user", "content": "hi"}])
    assert result.provider == "mock"
    assert "Demo mode" in result.text


def test_mock_handler_and_tool_loop(monkeypatch):
    monkeypatch.setattr(llm, "_mock_handlers", {})

    def handler(request: llm.MockRequest):
        results = request.tool_results()
        if not results:
            return llm.mock_result(tool_calls=[llm.tool_call("get_weather", {"city": "Paris"})])
        return f"It is {json.loads(results[0]['content'])['temperature']} degrees"

    llm.register_mock_handler("weather_chat", handler)
    tools = [llm.Tool("get_weather", "Weather now", {"type": "object", "properties": {"city": {"type": "string"}}})]
    outcome = llm.run_tool_loop(
        [{"role": "user", "content": "weather?"}], tools,
        {"get_weather": lambda args: {"temperature": 12, "city": args["city"]}},
        task="weather_chat",
    )
    assert outcome.text == "It is 12 degrees"
    assert outcome.tool_runs == [{"name": "get_weather", "arguments": {"city": "Paris"}, "result": {"temperature": 12, "city": "Paris"}}]
    assert [message["role"] for message in outcome.new_messages] == ["assistant", "tool", "assistant"]


def test_tool_errors_reach_the_model(monkeypatch):
    monkeypatch.setattr(llm, "_mock_handlers", {})
    llm.register_mock_handler("t", lambda r: "done" if r.tool_results() else llm.mock_result(tool_calls=[llm.tool_call("boom")]))

    def boom(_):
        raise ValueError("broken")

    outcome = llm.run_tool_loop([{"role": "user", "content": "x"}], [], {"boom": boom}, task="t")
    assert outcome.tool_runs[0]["result"] == {"error": "broken"}
    assert outcome.text == "done"


def test_parse_json():
    assert llm.parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert llm.parse_json("[1, 2]") == [1, 2]
    assert llm.parse_json("no json here") is None


def install_fake_anthropic(monkeypatch, captured):
    module = types.ModuleType("anthropic")

    class APIError(Exception):
        pass

    def block(**fields):
        obj = types.SimpleNamespace(**fields)
        obj.model_dump = lambda **_: dict(fields)
        return obj

    class Messages:
        def create(self, **request):
            captured.append(request)
            return types.SimpleNamespace(
                stop_reason="tool_use",
                content=[
                    block(type="text", text="Let me check."),
                    block(type="tool_use", id="toolu_1", name="search_wardrobe", input={"query": "jeans"}),
                ],
            )

    class Anthropic:
        def __init__(self, **options):
            captured.append({"client": options})
            self.messages = Messages()

    module.Anthropic = Anthropic
    module.APIError = APIError
    monkeypatch.setitem(sys.modules, "anthropic", module)


def test_anthropic_branch_converts_both_ways(monkeypatch):
    captured = []
    install_fake_anthropic(monkeypatch, captured)
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("LLM_API_KEY", "secret")
    monkeypatch.setenv("LLM_MODEL", "configured-model")
    messages = [
        {"role": "user", "content": [{"type": "text", "text": "Find jeans"}, {"type": "image_url", "url": "https://x.test/a.png"}]},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "a", "name": "t1", "arguments": {}}, {"id": "b", "name": "t2", "arguments": {}}]},
        {"role": "tool", "tool_call_id": "a", "name": "t1", "content": "1"},
        {"role": "tool", "tool_call_id": "b", "name": "t2", "content": "2"},
    ]
    result = llm.chat(messages, tools=[{"name": "search_wardrobe", "description": "d", "parameters": {"type": "object"}}], system="sys")
    request = captured[1]
    assert captured[0]["client"]["api_key"] == "secret"
    assert request["model"] == "configured-model"
    assert request["system"] == "sys"
    assert request["tools"][0]["input_schema"] == {"type": "object"}
    assert request["messages"][0]["content"][1] == {"type": "image", "source": {"type": "url", "url": "https://x.test/a.png"}}
    assert request["messages"][1]["content"][0]["type"] == "tool_use"
    # Both tool results share one user message
    assert [b["tool_use_id"] for b in request["messages"][2]["content"]] == ["a", "b"]
    assert result.provider == "anthropic"
    assert result.stop_reason == "tool_use"
    assert result.text == "Let me check."
    assert result.tool_calls[0].to_dict() == {"id": "toolu_1", "name": "search_wardrobe", "arguments": {"query": "jeans"}}
    # The exact blocks are replayed on the next turn
    replayed = llm._to_anthropic_messages([result.assistant_message()])
    assert replayed[0]["content"][1]["id"] == "toolu_1"


def test_openai_branch_converts_both_ways(monkeypatch):
    captured = []
    module = types.ModuleType("openai")

    class OpenAIError(Exception):
        pass

    class Completions:
        def create(self, **request):
            captured.append(request)
            call = types.SimpleNamespace(id="call_1", function=types.SimpleNamespace(name="log_wear", arguments='{"item_ids": [1]}'))
            message = types.SimpleNamespace(content=None, tool_calls=[call])
            return types.SimpleNamespace(choices=[types.SimpleNamespace(message=message, finish_reason="tool_calls")])

    class OpenAI:
        def __init__(self, **options):
            self.chat = types.SimpleNamespace(completions=Completions())

    module.OpenAI = OpenAI
    module.OpenAIError = OpenAIError
    monkeypatch.setitem(sys.modules, "openai", module)
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_API_KEY", "secret")
    monkeypatch.setenv("LLM_MODEL", "configured-model")
    result = llm.chat([{"role": "user", "content": "wore it"}], tools=[{"name": "log_wear", "description": "d", "parameters": {}}], system="sys")
    request = captured[0]
    assert request["messages"][0] == {"role": "system", "content": "sys"}
    assert request["tools"][0]["function"]["name"] == "log_wear"
    assert result.tool_calls[0].arguments == {"item_ids": [1]}
    assert result.stop_reason == "tool_use"


def test_provider_error_can_fall_back_to_mock(monkeypatch):
    module = types.ModuleType("openai")

    class OpenAIError(Exception):
        pass

    class Completions:
        def create(self, **request):
            raise OpenAIError("service unavailable")

    class Broken:
        def __init__(self, **options):
            self.chat = types.SimpleNamespace(completions=Completions())

    module.OpenAI = Broken
    module.OpenAIError = OpenAIError
    monkeypatch.setitem(sys.modules, "openai", module)
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_MODEL", "m")

    with pytest.raises(llm.LLMError):
        llm.chat([{"role": "user", "content": "x"}])
    result = llm.chat([{"role": "user", "content": "x"}], fallback_to_mock=True)
    assert result.provider == "mock"


# --- Try-on -----------------------------------------------------------------

def test_tryon_not_configured():
    assert tryon.status() == "not_configured"
    with pytest.raises(tryon.TryOnNotConfigured):
        tryon.create_job("https://x.test/me.png", "https://x.test/top.png")


def test_tryon_create_and_poll(monkeypatch):
    monkeypatch.setenv("TRYON_API_TOKEN", "token")
    monkeypatch.setenv("TRYON_MODEL_VERSION", "v1")
    seen = []

    def handler(request: httpx.Request):
        seen.append(request)
        if request.method == "POST":
            return httpx.Response(201, json={"id": "pred_1", "status": "starting"})
        return httpx.Response(200, json={"id": "pred_1", "status": "succeeded", "output": ["https://cdn.test/out.png"]})

    client = httpx.Client(base_url="https://api.test/v1", transport=httpx.MockTransport(handler))
    job = tryon.create_job("https://x.test/me.png", "https://x.test/top.png", description="white tee", client=client)
    assert job.status == "queued" and job.external_id == "pred_1"
    body = json.loads(seen[0].content)
    assert body["version"] == "v1"
    assert body["input"] == {"human_img": "https://x.test/me.png", "garm_img": "https://x.test/top.png",
                             "garment_des": "white tee", "category": "upper_body"}
    done = tryon.get_job("pred_1", client=client)
    assert done.status == "succeeded" and done.result_url == "https://cdn.test/out.png"


# --- Mock providers ---------------------------------------------------------

def test_push_mock_records():
    provider = push.get_push_provider()
    result = provider.send(push.PushMessage(endpoint="https://push.test/1", title="Today's outfit"))
    assert result.status == "sent"
    assert provider.sent[0][1].title == "Today's outfit"
    push.registry.reset()
    assert push.get_push_provider().sent == []


def test_calendar_mock_gives_upcoming_events():
    provider = calendar.get_calendar_provider()
    assert "code=demo-google" in provider.authorize_url("google", "https://app.test/cb", "s1")
    info = provider.exchange_code("google", "demo-google", "https://app.test/cb")
    start = datetime(2027, 3, 1, 8, tzinfo=timezone.utc)
    google = provider.list_events("google", info, start, start + timedelta(days=14))
    outlook = provider.list_events("outlook", info, start, start + timedelta(days=14))
    assert google and outlook
    assert {e.external_id for e in google}.isdisjoint({e.external_id for e in outlook})
    # Stable ids, so syncing twice doesn't duplicate
    assert [e.external_id for e in google] == [e.external_id for e in provider.list_events("google", info, start, start + timedelta(days=14))]


def test_payments_mock_flow(monkeypatch):
    provider = payments.get_payments_provider()
    session = provider.create_checkout_session("alice", "pro", "https://app/ok", "https://app/cancel")
    assert session.url.startswith("https://app.example.test/billing/demo-checkout?session=cs_demo_")
    assert provider.complete_checkout_session(session.id).status == "completed"
    charge = provider.charge(5000, "USD", "Wardrobe review", "alice")
    assert charge.fee_cents == 1000

    monkeypatch.setenv("PAYMENTS_WEBHOOK_SECRET", "whsec")
    payload = json.dumps({"id": "evt_1", "type": "checkout.session.completed", "data": {"session": session.id}}).encode()
    with pytest.raises(payments.InvalidSignature):
        provider.parse_webhook(payload, "bad")
    event = provider.parse_webhook(payload, payments.sign_payload(payload, "whsec"))
    assert event.type == "checkout.session.completed"


def test_affiliate_catalog():
    catalog = affiliate.get_affiliate_catalog()
    products = catalog.list_products()
    assert len(products) >= 40
    assert {p.slot for p in products} >= {"top", "bottom", "outer", "full", "shoes", "accessory"}
    sneakers = catalog.get_product("p-white-sneakers")
    url = catalog.tracking_url(sneakers, "alice", "gap_analysis")
    assert "utm_campaign=gap_analysis" in url and "alice" not in url


def test_resale_mock():
    provider = resale.get_resale_provider()
    result = provider.publish(resale.ListingDraft("vinted", "Blue shirt", "Worn once", 20.0, "USD", []))
    assert result.url.startswith("https://demo.vinted.example/listing/")
    assert provider.get_status("vinted", result.external_id) == "listed"
    with pytest.raises(resale.ResaleError):
        provider.publish(resale.ListingDraft("myspace", "x", "y", 1.0, "USD", []))


# --- Entitlements -----------------------------------------------------------

def test_free_plan_limits(client, db):
    from app.crud import get_user
    user = get_user(db, "alice")
    assert entitlements.get_plan(db, user) == "free"
    for _ in range(3):
        entitlements.consume(db, user, "tryons")
    with pytest.raises(HTTPException) as error:
        entitlements.consume(db, user, "tryons")
    assert error.value.status_code == 402
    assert error.value.detail["code"] == "limit_reached"
    with pytest.raises(HTTPException):
        entitlements.check_limit(db, user, "trips", current=1)
    assert entitlements.entitlements_summary(db, user)["usage"]["tryons"] == 3


def test_pro_plan_is_unlimited(client, db, make_pro):
    make_pro("bob")
    user = db.query(User).filter(User.user_id == "bob").one()
    assert entitlements.is_pro(db, user)
    for _ in range(5):
        entitlements.consume(db, user, "tryons")
    entitlements.check_limit(db, user, "trips", current=50)


def test_require_pro_dependency(client, make_pro):
    app = FastAPI()

    @app.get("/pro-only")
    def pro_only(user=Depends(entitlements.require_pro)):
        return {"user": user.user_id}

    test_client = TestClient(app)
    response = test_client.get("/pro-only", headers=as_user("carol"))
    assert response.status_code == 402
    assert response.json()["detail"]["code"] == "pro_required"
    make_pro("carol")
    assert test_client.get("/pro-only", headers=as_user("carol")).json() == {"user": "carol"}


# --- Suggestion hooks -------------------------------------------------------

def test_suggestion_hooks(monkeypatch):
    monkeypatch.setattr(suggestion_hooks, "_context_providers", [])
    monkeypatch.setattr(suggestion_hooks, "_rerankers", [])

    @suggestion_hooks.context_provider
    def work(ctx):
        return "smart business casual"

    @suggestion_hooks.context_provider
    def broken(ctx):
        raise RuntimeError("bug")

    @suggestion_hooks.reranker
    def reverse(ctx, outfits):
        return list(reversed(outfits))

    ctx = suggestion_hooks.SuggestionContext(db=None, user_db_id=1, prompt="office")
    assert suggestion_hooks.extra_context(ctx) == "smart business casual"
    assert suggestion_hooks.rerank(ctx, [1, 2]) == [2, 1]
    ctx.personalize = False
    assert suggestion_hooks.extra_context(ctx) == ""
    assert suggestion_hooks.rerank(ctx, [1, 2]) == [1, 2]


def test_recommend_passes_personalize(client):
    services.recommend_calls.clear()
    client.post("/api/recommendation/recommend", json={"prompt": "x", "personalize": False}, headers=as_user("alice"))
    client.post("/api/recommendation/recommend", json={"prompt": "y"}, headers=as_user("alice"))
    assert [call["personalize"] for call in services.recommend_calls] == [False, True]


# --- Shared wardrobe helpers ------------------------------------------------

def test_record_wear_matches_wear_today(seeded_wardrobe, db, client, last_worn):
    top, shoes = seeded_wardrobe["by_slot"]["top"][0], seeded_wardrobe["by_slot"]["shoes"][0]
    outfit_key = record_wear(db, seeded_wardrobe["user_db_id"], [top, shoes])
    assert last_worn(top) is not None
    history = client.get("/api/wardrobe/history", headers=as_user("alice")).json()["results"]
    assert history[0]["outfit_key"] == outfit_key
    assert client.post("/api/wardrobe/undo-wear", json={"outfit_key": outfit_key}, headers=as_user("alice")).status_code == 200
    assert last_worn(top) is None


def test_record_wear_rejects_other_users_items(seeded_wardrobe, db, add_item):
    other = add_item("mallory")
    with pytest.raises(HTTPException) as error:
        record_wear(db, seeded_wardrobe["user_db_id"], [other])
    assert error.value.status_code == 404


def test_sold_items_leave_the_wardrobe(seeded_wardrobe, client):
    sold = seeded_wardrobe["ids"][0]
    with engine.begin() as connection:
        connection.execute(text("UPDATE clothing_items SET resale_status = 'sold' WHERE id = :id"), {"id": sold})
    items = client.get("/api/wardrobe/items", params={"limit": 100}, headers=as_user("alice")).json()
    assert sold not in [item["id"] for item in items["results"]]
    assert items["total"] == len(seeded_wardrobe["ids"]) - 1
    insights = client.get("/api/wardrobe/insights", headers=as_user("alice")).json()
    assert insights["total_items"] == len(seeded_wardrobe["ids"]) - 1


def test_seeded_wardrobe_shape(seeded_wardrobe):
    assert set(seeded_wardrobe["by_slot"]) == {"top", "bottom", "outer", "full", "shoes", "accessory"}
    with engine.connect() as connection:
        count = connection.execute(text("SELECT count(*) FROM clothing_items WHERE embedding IS NOT NULL")).scalar_one()
    assert count == len(seeded_wardrobe["ids"])


def test_cron_secret_constant_matches_env():
    assert get_settings().cron_secret == CRON_SECRET
