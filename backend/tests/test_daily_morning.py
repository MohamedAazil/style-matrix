"""Morning outfit: settings, push subscriptions, today's outfit, inbox and the cron job."""
import sys
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from conftest import CRON_HEADERS, as_user
from app.database import engine
from app.providers import push

ALICE = as_user("alice")


@pytest.fixture
def suggestions(monkeypatch, seeded_wardrobe):
    """Makes the outfit engine suggest two outfits from alice's wardrobe and records the calls."""
    services = sys.modules["app.services"]
    by_slot = seeded_wardrobe["by_slot"]
    calls = []

    def fake(**kwargs):
        calls.append(kwargs)
        return [
            {"score": 0.9, "outfit": {
                "top": {"id": by_slot["top"][0], "url": "u"}, "bottom": {"id": by_slot["bottom"][0], "url": "u"},
                "shoes": {"id": by_slot["shoes"][0], "url": "u"},
            }},
            {"score": 0.7, "outfit": {
                "top": {"id": by_slot["top"][1], "url": "u"}, "bottom": {"id": by_slot["bottom"][1], "url": "u"},
            }},
        ]

    monkeypatch.setattr(services, "suggest_outfit_from_text", fake)
    return calls


def test_settings_defaults_and_update(client):
    response = client.get("/api/daily/settings", headers=ALICE)
    assert response.status_code == 200
    body = response.json()
    assert body["notify_enabled"] is False
    assert body["notify_time"] == "07:30"
    assert body["timezone"] == "UTC"
    assert body["push_mode"] == "demo"
    assert body["next_notification_at"] is None

    response = client.put("/api/daily/settings", headers=ALICE, json={
        "notify_enabled": True, "notify_time": "06:45", "timezone": "Europe/Paris",
    })
    assert response.status_code == 200
    body = response.json()
    assert (body["notify_enabled"], body["notify_time"], body["timezone"]) == (True, "06:45", "Europe/Paris")
    assert body["next_notification_at"] is not None


@pytest.mark.parametrize("payload", [{"notify_time": "7:30"}, {"notify_time": "24:00"}, {"timezone": "Mars/Olympus"}])
def test_settings_rejects_bad_values(client, payload):
    assert client.put("/api/daily/settings", headers=ALICE, json=payload).status_code == 422


def test_settings_location_geocodes_and_clears(client, weather):
    response = client.put("/api/daily/settings", headers=ALICE, json={"location_name": "paris"})
    body = response.json()
    assert body["location_name"] == "Paris, France"
    assert (body["latitude"], body["longitude"]) == (48.85, 2.35)
    # The place's zone fills in while the user is still on UTC
    assert body["timezone"] == "Europe/Paris"

    assert client.put("/api/daily/settings", headers=ALICE, json={"location_name": "nowhere"}).status_code == 422

    body = client.put("/api/daily/settings", headers=ALICE, json={"latitude": 51.5074, "longitude": -0.1278}).json()
    assert (body["latitude"], body["longitude"], body["location_name"]) == (51.51, -0.13, "Current location")

    body = client.put("/api/daily/settings", headers=ALICE, json={"location_name": None}).json()
    assert body["latitude"] is None and body["location_name"] is None


def test_push_subscribe_is_idempotent_and_scoped(client):
    payload = {"endpoint": "https://push.example.test/abc", "keys": {"p256dh": "k", "auth": "a"}}
    first = client.post("/api/daily/push/subscribe", headers=ALICE, json=payload).json()
    second = client.post("/api/daily/push/subscribe", headers=ALICE, json=payload).json()
    assert first["id"] == second["id"]
    assert client.get("/api/daily/settings", headers=ALICE).json()["push_subscriptions"] == 1
    assert client.get("/api/daily/settings", headers=as_user("bob")).json()["push_subscriptions"] == 0

    bad = client.post("/api/daily/push/subscribe", headers=ALICE, json={"endpoint": "http://insecure.test/x"})
    assert bad.status_code == 422

    client.post("/api/daily/push/unsubscribe", headers=ALICE, json={"endpoint": payload["endpoint"]})
    assert client.get("/api/daily/settings", headers=ALICE).json()["push_subscriptions"] == 0


def test_today_uses_weather_events_and_suggestions(client, suggestions, weather, seeded_wardrobe, add_item):
    client.put("/api/daily/settings", headers=ALICE, json={"location_name": "paris", "timezone": "UTC"})
    now = datetime.now(timezone.utc)
    client.post("/api/daily/events", headers=ALICE, json={
        "title": "Job interview at Acme", "starts_at": now.replace(hour=23, minute=0).isoformat(),
    })
    # One item in the wash
    add_item("alice", category="17", name="Worn tee", last_worn=now - timedelta(days=1))
    weather.temperature = 9.0
    weather.weather_code = 61

    response = client.get("/api/daily/today", headers=ALICE)
    assert response.status_code == 200
    body = response.json()
    assert body["weather"]["temperature"] == 9.0
    assert body["weather"]["condition"] == "rain"
    assert body["weather"]["location_name"] == "Paris, France"
    assert [event["occasion"] for event in body["events"]] == ["interview"]
    assert "interview" in body["prompt"]
    assert body["laundry"] == {"available": 11, "in_wash": 1}
    assert body["total_items"] == 12
    assert len(body["outfits"]) == 2
    assert [item["name"] for item in body["outfits"][0]["items"]] == ["White tee", "Dark jeans", "White sneakers"]
    assert body["headline"].startswith("9°C and rain")

    call = suggestions[-1]
    assert call["weather"] == {"temperature": 9.0, "condition": "rain"}
    assert call["user_id"] == "alice"
    assert call["personalize"] is True


def test_today_without_location_or_clothes(client, weather):
    body = client.get("/api/daily/today", headers=ALICE).json()
    assert body["weather"] is None
    assert body["outfits"] == []
    assert body["total_items"] == 0
    assert weather.calls == []


def test_today_query_location_overrides(client, weather):
    weather.temperature = 30.0
    body = client.get("/api/daily/today?lat=40.71&lon=-74.0", headers=ALICE).json()
    assert body["weather"]["temperature"] == 30.0
    assert client.get("/api/daily/today?lat=100&lon=0", headers=ALICE).status_code == 422


def test_today_drops_items_that_are_not_owned(client, monkeypatch, add_item):
    other = add_item("bob", name="Bob's shirt")
    services = sys.modules["app.services"]
    monkeypatch.setattr(services, "suggest_outfit_from_text",
                        lambda **kwargs: [{"score": 1, "outfit": {"top": {"id": other, "url": "u"}}}])
    assert client.get("/api/daily/today", headers=ALICE).json()["outfits"] == []


def test_wear_today_outfit(client, seeded_wardrobe, last_worn):
    item_id = seeded_wardrobe["by_slot"]["top"][0]
    response = client.post("/api/daily/today/wear", headers=ALICE, json={"item_ids": [item_id]})
    assert response.status_code == 200
    assert response.json()["outfit_key"]
    assert last_worn(item_id) is not None
    assert client.post("/api/daily/today/wear", headers=as_user("bob"), json={"item_ids": [item_id]}).status_code == 404


def test_push_test_creates_inbox_entry_and_pushes(client, suggestions):
    client.post("/api/daily/push/subscribe", headers=ALICE, json={"endpoint": "https://push.example.test/1"})
    response = client.post("/api/daily/push/test", headers=ALICE)
    assert response.status_code == 200
    body = response.json()
    assert body["kind"] == "morning_outfit"
    assert body["channel"] == "push"
    assert body["push_status"] == "sent"
    assert "White tee" in body["body"]
    assert body["data"]["url"] == "/today"
    assert len(body["data"]["image_urls"]) == 3

    sent = push.get_push_provider().sent
    assert len(sent) == 1
    assert sent[0][1].endpoint == "https://push.example.test/1"
    assert sent[0][1].url == "/today"


def test_inbox_read_delete_and_scoping(client):
    client.post("/api/daily/push/test", headers=ALICE)
    client.post("/api/daily/push/test", headers=ALICE)
    inbox = client.get("/api/daily/notifications", headers=ALICE).json()
    assert inbox["unread"] == 2
    assert inbox["items"][0]["channel"] == "in_app"
    first, second = inbox["items"]

    assert client.get("/api/daily/notifications", headers=as_user("bob")).json() == {"items": [], "unread": 0}
    assert client.post(f"/api/daily/notifications/{first['id']}/read", headers=as_user("bob")).status_code == 404
    assert client.delete(f"/api/daily/notifications/{first['id']}", headers=as_user("bob")).status_code == 404

    read = client.post(f"/api/daily/notifications/{first['id']}/read", headers=ALICE).json()
    assert read["read_at"] is not None
    assert client.get("/api/daily/notifications?unread_only=true", headers=ALICE).json()["unread"] == 1
    assert client.post("/api/daily/notifications/read-all", headers=ALICE).json() == {"updated": 1}

    assert client.delete(f"/api/daily/notifications/{second['id']}", headers=ALICE).status_code == 204
    assert len(client.get("/api/daily/notifications", headers=ALICE).json()["items"]) == 1


def test_cron_requires_secret(client):
    url = "/api/public/daily/cron/send-due-notifications"
    assert client.post(url).status_code == 401
    assert client.post(url, headers={"X-Cron-Secret": "wrong"}).status_code == 401


def test_cron_sends_once_per_local_day_in_window(client, suggestions):
    client.put("/api/daily/settings", headers=ALICE, json={
        "notify_enabled": True, "notify_time": "07:30", "timezone": "Asia/Kolkata",
    })
    client.put("/api/daily/settings", headers=as_user("bob"), json={"notify_enabled": False})
    client.post("/api/daily/push/subscribe", headers=ALICE, json={"endpoint": "https://push.example.test/a"})
    url = "/api/public/daily/cron/send-due-notifications"

    # 07:00 in Kolkata (UTC+5:30): too early
    early = client.post(url, headers=CRON_HEADERS, json={"now": "2026-12-24T01:30:00+00:00"}).json()
    assert early == {"checked": 1, "sent": 0, "skipped": 1, "failed": 0}

    # 07:45 local: due
    due = client.post(url, headers=CRON_HEADERS, json={"now": "2026-12-24T02:15:00+00:00"}).json()
    assert due["sent"] == 1
    # Same local day again: nothing
    again = client.post(url, headers=CRON_HEADERS, json={"now": "2026-12-24T02:30:00+00:00"}).json()
    assert again["sent"] == 0
    # Next day: sent again
    tomorrow = client.post(url, headers=CRON_HEADERS, json={"now": "2026-12-25T02:00:00+00:00"}).json()
    assert tomorrow["sent"] == 1

    assert len(push.get_push_provider().sent) == 2
    inbox = client.get("/api/daily/notifications", headers=ALICE).json()
    assert [item["kind"] for item in inbox["items"]] == ["morning_outfit", "morning_outfit"]
    with engine.connect() as connection:
        notified = connection.execute(text("SELECT last_notified_on FROM user_settings WHERE notify_enabled")).scalar_one()
    assert notified == date(2026, 12, 25)


def test_cron_skips_late_runs_and_removes_expired_subscriptions(client, monkeypatch):
    client.put("/api/daily/settings", headers=ALICE, json={"notify_enabled": True, "notify_time": "07:00"})
    client.post("/api/daily/push/subscribe", headers=ALICE, json={"endpoint": "https://push.example.test/gone"})
    url = "/api/public/daily/cron/send-due-notifications"
    # More than three hours late: wait for tomorrow
    late = client.post(url, headers=CRON_HEADERS, json={"now": "2026-12-24T11:00:00+00:00"}).json()
    assert late["sent"] == 0

    provider = push.get_push_provider()
    monkeypatch.setattr(provider, "send", lambda message: push.PushResult(id="x", status="expired", provider="mock"))
    sent = client.post(url, headers=CRON_HEADERS, json={"now": "2026-12-24T07:05:00+00:00"}).json()
    assert sent["sent"] == 1
    assert client.get("/api/daily/settings", headers=ALICE).json()["push_subscriptions"] == 0
    assert client.get("/api/daily/notifications", headers=ALICE).json()["items"][0]["push_status"] == "expired"


def test_feature_flag_turns_daily_off(client, monkeypatch):
    monkeypatch.setenv("FEATURE_DAILY_PUSH", "false")
    assert client.get("/api/daily/today", headers=ALICE).status_code == 404
    assert client.get("/api/daily/notifications", headers=ALICE).status_code == 404
