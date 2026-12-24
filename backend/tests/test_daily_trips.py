"""Trip packing: capsule, day plans, checklist and the public share link."""
from datetime import date, datetime, timedelta, timezone

import pytest

from conftest import as_user
from app.daily.packing import best_split, build_trip_plan
from app.models import ClothingItem

ALICE = as_user("alice")


def trip_payload(days=5, start_in=3, destination="Paris", activities=("sightseeing", "dinner")):
    start = date.today() + timedelta(days=start_in)
    return {
        "destination": destination,
        "start_date": start.isoformat(),
        "end_date": (start + timedelta(days=days - 1)).isoformat(),
        "activities": list(activities),
    }


@pytest.mark.parametrize("budget,tops,bottoms,expected", [
    (6, 5, 5, (3, 3)),
    (5, 5, 5, (3, 2)),
    (6, 5, 1, (5, 1)),
    (4, 0, 3, (0, 3)),
    (3, 2, 2, (2, 1)),
])
def test_best_split_maximises_combinations(budget, tops, bottoms, expected):
    assert best_split(budget, tops, bottoms) == expected


def test_build_trip_plan_rotates_and_layers():
    items = [
        ClothingItem(id=1, category="17", name="White tee", color="white"),
        ClothingItem(id=2, category="4", name="Pink shirt", color="pink"),
        ClothingItem(id=3, category="15", name="Navy sweater", color="navy"),
        ClothingItem(id=4, category="25", name="Jeans", color="indigo"),
        ClothingItem(id=5, category="21", name="Chinos", color="stone"),
        ClothingItem(id=6, category="1", name="Blazer", color="navy"),
        ClothingItem(id=7, category="50", name="Sneakers", color="white"),
    ]
    start = date(2027, 1, 10)
    forecast = [{"date": (start + timedelta(days=i)).isoformat(), "temp_max": 8, "temp_min": 2, "condition": "rain"} for i in range(4)]
    plan = build_trip_plan(items, start, start + timedelta(days=3), ["sightseeing"], forecast)
    assert set(plan.capsule_ids) >= {4, 5, 6, 7}
    assert plan.combinations >= 4
    pairs = [tuple(day["item_ids"][:2]) for day in plan.day_plans]
    # Four days, four different top/bottom pairs
    assert len(set(pairs)) == 4
    assert all(6 in day["item_ids"] for day in plan.day_plans)
    assert "Umbrella" in plan.extras and "Warm hat & gloves" in plan.extras


def test_create_trip_builds_capsule_plan_and_checklist(client, seeded_wardrobe, weather):
    by_slot = seeded_wardrobe["by_slot"]
    weather.temp_min = 9.0
    response = client.post("/api/daily/trips", headers=ALICE, json=trip_payload(days=5, activities=["sightseeing", "dinner"]))
    assert response.status_code == 201
    trip = response.json()
    assert trip["destination"] == "Paris, France"
    assert trip["country"] == "France"
    assert trip["days"] == 5
    assert len(trip["forecast"]) == 5
    assert trip["forecast_note"] is None

    capsule_ids = [item["id"] for item in trip["capsule"]]
    assert set(capsule_ids) <= set(seeded_wardrobe["ids"])
    # Dinner calls for the dress, the cold calls for a layer
    assert by_slot["full"][0] in capsule_ids
    assert any(item["slot"] == "outer" for item in trip["capsule"])
    assert trip["stats"]["outfit_combinations"] == 3 * 2 + 1
    assert [day["activity"] for day in trip["day_plans"]] == ["sightseeing", "dinner", "sightseeing", "dinner", "sightseeing"]
    assert trip["day_plans"][1]["items"][0]["id"] == by_slot["full"][0]
    assert trip["day_plans"][0]["weather"]["temp_min"] == 9.0

    labels = [row["label"] for row in trip["packing_items"]]
    assert "White tee" in labels and "Phone charger" in labels and "Underwear & socks × 5" in labels
    assert trip["stats"]["packed"] == 0
    assert trip["stats"]["total"] == len(labels)
    assert trip["share_url"] is None

    summary = client.get("/api/daily/trips", headers=ALICE).json()["trips"]
    assert len(summary) == 1 and summary[0]["total"] == len(labels) and len(summary[0]["cover_urls"]) == 4
    assert client.get("/api/daily/trips", headers=as_user("bob")).json()["trips"] == []
    assert client.get(f"/api/daily/trips/{trip['id']}", headers=as_user("bob")).status_code == 404


def test_items_in_the_wash_stay_home_unless_clean_by_departure(client, add_item):
    now = datetime.now(timezone.utc)
    worn = add_item("alice", category="17", name="Worn tee", last_worn=now - timedelta(days=1))
    add_item("alice", category="25", name="Jeans")
    soon = client.post("/api/daily/trips", headers=ALICE, json=trip_payload(days=2, start_in=1)).json()
    assert worn not in [item["id"] for item in soon["capsule"]]

    client.delete(f"/api/daily/trips/{soon['id']}", headers=ALICE)
    later = client.post("/api/daily/trips", headers=ALICE, json=trip_payload(days=2, start_in=10)).json()
    assert worn in [item["id"] for item in later["capsule"]]


@pytest.mark.parametrize("payload,status", [
    ({"destination": "nowhere"}, 422),
    ({"end_date": (date.today() - timedelta(days=5)).isoformat()}, 422),
    ({"end_date": (date.today() + timedelta(days=60)).isoformat()}, 422),
])
def test_create_trip_validation(client, payload, status):
    assert client.post("/api/daily/trips", headers=ALICE, json={**trip_payload(), **payload}).status_code == status


def test_free_plan_allows_one_active_trip(client, make_pro):
    assert client.post("/api/daily/trips", headers=ALICE, json=trip_payload()).status_code == 201
    response = client.post("/api/daily/trips", headers=ALICE, json=trip_payload(destination="Rome"))
    assert response.status_code == 402
    assert response.json()["detail"]["code"] == "limit_reached"
    make_pro("alice")
    assert client.post("/api/daily/trips", headers=ALICE, json=trip_payload(destination="Rome")).status_code == 201


def test_far_future_trip_has_no_forecast_yet(client, weather):
    trip = client.post("/api/daily/trips", headers=ALICE, json=trip_payload(days=3, start_in=40)).json()
    assert trip["forecast"] == []
    assert "16 days" in trip["forecast_note"]
    assert not any("start_date" in params and url.endswith("forecast") for url, params in weather.calls)


def test_partial_forecast_note(client):
    trip = client.post("/api/daily/trips", headers=ALICE, json=trip_payload(days=10, start_in=10)).json()
    assert len(trip["forecast"]) == 6
    assert trip["forecast_note"] == "Forecast covers 6 of 10 days so far"


def test_packing_checklist(client, seeded_wardrobe):
    trip = client.post("/api/daily/trips", headers=ALICE, json=trip_payload()).json()
    first = trip["packing_items"][0]
    base = f"/api/daily/trips/{trip['id']}/packing"

    packed = client.patch(f"{base}/{first['id']}", headers=ALICE, json={"packed": True}).json()
    assert packed["packed"] is True and packed["image_url"]
    assert client.patch(f"{base}/{first['id']}", headers=as_user("bob"), json={"packed": True}).status_code == 404

    custom = client.post(base, headers=ALICE, json={"label": "Camera"})
    assert custom.status_code == 201
    custom = custom.json()
    assert custom["position"] == len(trip["packing_items"])

    regenerated = client.post(f"/api/daily/trips/{trip['id']}/regenerate", headers=ALICE).json()
    rows = {row["label"]: row for row in regenerated["packing_items"]}
    # Packed state and custom lines survive a regenerate, with no duplicates
    assert rows[first["label"]]["packed"] is True
    assert "Camera" in rows
    assert len(regenerated["packing_items"]) == len(trip["packing_items"]) + 1
    assert regenerated["stats"]["packed"] == 1

    assert client.delete(f"{base}/{custom['id']}", headers=ALICE).status_code == 204
    assert client.delete(f"{base}/{custom['id']}", headers=ALICE).status_code == 404


def test_share_link_is_public_read_only_and_revocable(client, seeded_wardrobe):
    trip = client.post("/api/daily/trips", headers=ALICE, json=trip_payload()).json()
    assert client.post(f"/api/daily/trips/{trip['id']}/share", headers=as_user("bob")).status_code == 404
    shared = client.post(f"/api/daily/trips/{trip['id']}/share", headers=ALICE).json()
    token = shared["token"]
    assert len(token) >= 32
    assert shared["share_url"] == f"https://app.example.test/p/trip/{token}"
    # Sharing again keeps the same link
    assert client.post(f"/api/daily/trips/{trip['id']}/share", headers=ALICE).json()["token"] == token

    public = client.get(f"/api/public/daily/trips/{token}")
    assert public.status_code == 200
    body = public.json()
    assert body["destination"] == "Paris, France"
    assert body["day_plans"][0]["items"]
    serialized = str(body)
    assert "'id'" not in serialized and "item_id" not in serialized and "user" not in serialized
    assert set(body["day_plans"][0]["items"][0]) == {"url", "category", "name", "slot"}

    assert client.get("/api/public/daily/trips/not-a-real-token-at-all").status_code == 404
    assert client.delete(f"/api/daily/trips/{trip['id']}/share", headers=ALICE).status_code == 204
    assert client.get(f"/api/public/daily/trips/{token}").status_code == 404


def test_public_trip_rate_limited(client):
    for _ in range(60):
        client.get("/api/public/daily/trips/x" * 1)
    assert client.get("/api/public/daily/trips/x").status_code == 429


def test_delete_trip(client):
    trip = client.post("/api/daily/trips", headers=ALICE, json=trip_payload()).json()
    assert client.delete(f"/api/daily/trips/{trip['id']}", headers=as_user("bob")).status_code == 404
    assert client.delete(f"/api/daily/trips/{trip['id']}", headers=ALICE).status_code == 204
    assert client.get(f"/api/daily/trips/{trip['id']}", headers=ALICE).status_code == 404


def test_trips_feature_flag(client, monkeypatch):
    monkeypatch.setenv("FEATURE_TRIPS", "false")
    assert client.get("/api/daily/trips", headers=ALICE).status_code == 404
