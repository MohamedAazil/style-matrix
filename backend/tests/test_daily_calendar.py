"""Calendar connections, event classification and outfit plans for events."""
import json
import sys
import types
from datetime import datetime, timedelta, timezone

import pytest

from conftest import as_user
from app.daily.classify import classify_by_rules, classify_event

ALICE = as_user("alice")
REDIRECT = "https://app.example.test/events"


@pytest.fixture
def suggestions(monkeypatch, seeded_wardrobe):
    """Rotating suggestions so swaps have something else to offer."""
    services = sys.modules["app.services"]
    by_slot = seeded_wardrobe["by_slot"]
    calls = []

    def fake(**kwargs):
        calls.append(kwargs)
        return [
            {"score": 0.9, "outfit": {"top": {"id": by_slot["top"][0], "url": "u"}, "bottom": {"id": by_slot["bottom"][0], "url": "u"}}},
            {"score": 0.8, "outfit": {"top": {"id": by_slot["top"][1], "url": "u"}, "bottom": {"id": by_slot["bottom"][1], "url": "u"}}},
        ]

    monkeypatch.setattr(services, "suggest_outfit_from_text", fake)
    return calls


def connect(client, provider="google", headers=ALICE):
    url = client.post(f"/api/daily/calendar/{provider}/connect", headers=headers, json={"redirect_uri": REDIRECT}).json()["authorize_url"]
    assert url.startswith(REDIRECT + "?")
    query = dict(part.split("=", 1) for part in url.split("?", 1)[1].split("&"))
    return client.post(f"/api/daily/calendar/{provider}/callback", headers=headers, json={
        "code": query["code"], "state": query["state"].replace("%2E", "."), "redirect_uri": REDIRECT,
    })


@pytest.mark.parametrize("title,description,expected", [
    ("Team standup", None, ("work", "smart casual")),
    ("Client pitch with Acme Corp", None, ("work", "business")),
    ("Dinner with Sam", None, ("dinner", "smart casual")),
    ("Morning run club", None, ("sport", "athletic")),
    ("Job interview: Senior Designer", None, ("interview", "business")),
    ("Rooftop birthday party", "Cocktail attire", ("party", "cocktail")),
    ("Weekend hike", None, ("outdoor", "casual")),
    ("Friend's wedding", "Garden ceremony, semi-formal", ("wedding", "cocktail")),
    ("Charity gala", "Black tie", ("formal", "formal")),
    ("Something", None, ("casual", "casual")),
])
def test_rules_classifier(title, description, expected):
    result = classify_by_rules(title, description)
    assert (result["occasion"], result["dress_code"]) == expected


def test_mock_llm_classifies_with_rules():
    result, by = classify_event("Client pitch", None, "Office")
    assert result == {"occasion": "work", "dress_code": "business"}
    assert by == "rules"


def test_live_llm_classification_is_validated(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_API_KEY", "key")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    answers = iter([
        json.dumps({"occasion": "party", "dress_code": "formal"}),
        json.dumps({"occasion": "spaceship", "dress_code": "pyjamas"}),
    ])

    class Completions:
        def create(self, **kwargs):
            message = types.SimpleNamespace(content=next(answers), tool_calls=None)
            return types.SimpleNamespace(choices=[types.SimpleNamespace(message=message, finish_reason="stop")])

    class OpenAI:
        def __init__(self, **kwargs):
            self.chat = types.SimpleNamespace(completions=Completions())

    monkeypatch.setitem(sys.modules, "openai", types.SimpleNamespace(OpenAI=OpenAI, OpenAIError=RuntimeError))
    assert classify_event("Mystery evening") == ({"occasion": "party", "dress_code": "formal"}, "llm")
    # Answers outside the allowed lists fall back to the rules, field by field
    assert classify_event("Team standup") == ({"occasion": "work", "dress_code": "smart casual"}, "llm")


def test_connect_sync_and_disconnect(client):
    response = connect(client, "google")
    assert response.status_code == 200
    body = response.json()
    assert body["connection"]["account_email"] == "demo.user@gmail.com"
    assert body["synced"] == 5
    assert body["connection"]["event_count"] == 5

    connections = client.get("/api/daily/calendar/connections", headers=ALICE).json()
    assert connections["mode"] == "demo"
    assert [c["provider"] for c in connections["connections"]] == ["google"]

    events = client.get("/api/daily/events", headers=ALICE).json()["events"]
    assert len(events) == 5
    assert all(event["source"] == "google" and event["occasion"] for event in events)
    assert {event["classified_by"] for event in events} == {"rules"}

    # Syncing again doesn't duplicate
    assert client.post("/api/daily/calendar/sync", headers=ALICE).json() == {"synced": 5}
    assert len(client.get("/api/daily/events", headers=ALICE).json()["events"]) == 5

    connect(client, "outlook")
    assert len(client.get("/api/daily/events", headers=ALICE).json()["events"]) == 10
    assert client.get("/api/daily/events", headers=as_user("bob")).json()["events"] == []

    assert client.delete("/api/daily/calendar/google", headers=ALICE).status_code == 204
    events = client.get("/api/daily/events", headers=ALICE).json()["events"]
    assert {event["source"] for event in events} == {"outlook"}
    assert client.delete("/api/daily/calendar/google", headers=ALICE).status_code == 404


def test_callback_rejects_forged_state(client):
    url = client.post("/api/daily/calendar/google/connect", headers=ALICE, json={"redirect_uri": REDIRECT}).json()["authorize_url"]
    state = dict(part.split("=", 1) for part in url.split("?", 1)[1].split("&"))["state"]
    # Bob can't finish alice's flow, and made-up states fail
    for headers, value in ((as_user("bob"), state), (ALICE, "abc.def"), (ALICE, "nodot")):
        response = client.post("/api/daily/calendar/google/callback", headers=headers,
                               json={"code": "demo-google", "state": value, "redirect_uri": REDIRECT})
        assert response.status_code == 400


def test_unknown_provider_and_bad_redirect(client):
    assert client.post("/api/daily/calendar/yahoo/connect", headers=ALICE, json={"redirect_uri": REDIRECT}).status_code == 404
    assert client.post("/api/daily/calendar/google/connect", headers=ALICE, json={"redirect_uri": "javascript:alert(1)"}).status_code == 422


def test_manual_events_crud(client):
    start = (datetime.now(timezone.utc) + timedelta(days=2)).replace(hour=18, minute=0, second=0, microsecond=0)
    response = client.post("/api/daily/events", headers=ALICE, json={
        "title": "Anniversary dinner", "starts_at": start.isoformat(), "location": "Le Bistro",
    })
    assert response.status_code == 201
    event = response.json()
    assert (event["occasion"], event["dress_code"], event["source"]) == ("date", "smart casual", "manual")
    assert event["plan_status"] == "none"

    bad = client.post("/api/daily/events", headers=ALICE, json={
        "title": "x", "starts_at": start.isoformat(), "ends_at": (start - timedelta(hours=1)).isoformat(),
    })
    assert bad.status_code == 422

    updated = client.patch(f"/api/daily/events/{event['id']}", headers=ALICE, json={"occasion": "formal", "dress_code": "formal"}).json()
    assert (updated["occasion"], updated["classified_by"]) == ("formal", "user")
    assert client.patch(f"/api/daily/events/{event['id']}", headers=ALICE, json={"occasion": "spaceship"}).status_code == 422

    retitled = client.patch(f"/api/daily/events/{event['id']}", headers=ALICE, json={"title": "Gym session"}).json()
    # The user's own classification sticks
    assert retitled["occasion"] == "formal"

    assert client.patch(f"/api/daily/events/{event['id']}", headers=as_user("bob"), json={"title": "x"}).status_code == 404
    assert client.delete(f"/api/daily/events/{event['id']}", headers=as_user("bob")).status_code == 404
    assert client.delete(f"/api/daily/events/{event['id']}", headers=ALICE).status_code == 204


def test_synced_events_are_read_only_except_classification(client):
    connect(client)
    event = client.get("/api/daily/events", headers=ALICE).json()["events"][0]
    assert client.patch(f"/api/daily/events/{event['id']}", headers=ALICE, json={"title": "x"}).status_code == 400
    assert client.delete(f"/api/daily/events/{event['id']}", headers=ALICE).status_code == 400
    assert client.patch(f"/api/daily/events/{event['id']}", headers=ALICE, json={"dress_code": "formal"}).status_code == 200


def test_plan_swap_accept(client, suggestions, seeded_wardrobe):
    by_slot = seeded_wardrobe["by_slot"]
    connect(client)
    response = client.post("/api/daily/events/plan", headers=ALICE, json={"days": 14})
    assert response.status_code == 200
    body = response.json()
    assert body["planned"] == 5
    event = body["events"][0]
    assert event["plan_status"] == "suggested"
    assert [item["id"] for item in event["planned_items"]] == [by_slot["top"][0], by_slot["bottom"][0]]
    assert suggestions[0]["prompt"]

    # Planning again only fills events without a plan
    assert client.post("/api/daily/events/plan", headers=ALICE, json={}).json()["planned"] == 0

    swapped = client.post(f"/api/daily/events/{event['id']}/swap", headers=ALICE).json()
    assert [item["id"] for item in swapped["planned_items"]] == [by_slot["top"][1], by_slot["bottom"][1]]

    accepted = client.post(f"/api/daily/events/{event['id']}/accept", headers=ALICE).json()
    assert accepted["plan_status"] == "accepted"
    # Accepted plans survive a replan
    replanned = client.post("/api/daily/events/plan", headers=ALICE, json={"replan": True}).json()
    assert replanned["planned"] == 4

    manual = client.put(f"/api/daily/events/{event['id']}/outfit", headers=ALICE, json={"item_ids": [by_slot["full"][0]]}).json()
    assert [item["id"] for item in manual["planned_items"]] == [by_slot["full"][0]]
    assert client.post(f"/api/daily/events/{event['id']}/swap", headers=as_user("bob")).status_code == 404


def test_plan_uses_event_occasion_and_forecast(client, suggestions, weather):
    client.put("/api/daily/settings", headers=ALICE, json={"location_name": "paris", "timezone": "UTC"})
    start = (datetime.now(timezone.utc) + timedelta(days=1)).replace(hour=12)
    event = client.post("/api/daily/events", headers=ALICE, json={"title": "Friend's wedding", "starts_at": start.isoformat()}).json()
    weather.temp_max, weather.temp_min, weather.daily_code = 10.0, 4.0, 63
    planned = client.post(f"/api/daily/events/{event['id']}/plan", headers=ALICE).json()
    assert planned["plan_status"] == "suggested"
    call = suggestions[-1]
    assert "wedding" in call["prompt"]
    assert call["weather"] == {"temperature": 7.0, "condition": "rain"}


def test_swap_and_plan_without_outfits(client, seeded_wardrobe, monkeypatch):
    services = sys.modules["app.services"]
    monkeypatch.setattr(services, "suggest_outfit_from_text", lambda **kwargs: [])
    start = datetime.now(timezone.utc) + timedelta(hours=3)
    event = client.post("/api/daily/events", headers=ALICE, json={"title": "Party", "starts_at": start.isoformat()}).json()
    assert client.post(f"/api/daily/events/{event['id']}/plan", headers=ALICE).status_code == 409
    assert client.post(f"/api/daily/events/{event['id']}/swap", headers=ALICE).status_code == 409
    assert client.post(f"/api/daily/events/{event['id']}/accept", headers=ALICE).status_code == 409
    assert client.post("/api/daily/events/plan", headers=ALICE).json()["planned"] == 0


def test_events_window_excludes_past_and_far_future(client):
    now = datetime.now(timezone.utc)
    for title, when in (("Past", now - timedelta(days=3)), ("Soon", now + timedelta(days=1)), ("Far", now + timedelta(days=40))):
        client.post("/api/daily/events", headers=ALICE, json={"title": title, "starts_at": when.isoformat()})
    titles = [event["title"] for event in client.get("/api/daily/events", headers=ALICE).json()["events"]]
    assert titles == ["Soon"]
    assert "Far" in [event["title"] for event in client.get("/api/daily/events?days=60", headers=ALICE).json()["events"]]


def test_calendar_feature_flag(client, monkeypatch):
    monkeypatch.setenv("FEATURE_CALENDAR_SYNC", "false")
    assert client.get("/api/daily/events", headers=ALICE).status_code == 404
