"""Test setup.

Needs a real PostgreSQL database with pgvector, set through DATABASE_URL, that
has been migrated with `alembic upgrade head`. All its tables are
emptied between tests, so never point this at a database you care about.

The AI models and Supabase login are replaced with stubs, so the tests run
quickly and without downloading anything.
"""
import os
import sys
import types

from fastapi import Header
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import text

SUPABASE_URL = "https://project.supabase.test"
os.environ["SUPABASE_URL"] = SUPABASE_URL


def fake_current_user(x_test_user: str = Header()):
    return x_test_user


services = types.ModuleType("app.services")
services.get_current_user = fake_current_user
services.recommend_calls = []


def fake_suggest(**kwargs):
    services.recommend_calls.append(kwargs)
    return []


services.suggest_outfit_from_text = fake_suggest
sys.modules["app.services"] = services

util = types.ModuleType("app.util")
util.predict_category = lambda image: 17
util.get_clip_embedding = lambda image: [1.0] + [0.0] * 511
sys.modules["app.util"] = util

from app.database import engine  # noqa: E402
from app.main import app  # noqa: E402


from app.database import Base, SessionLocal  # noqa: E402
from app import ratelimit, weather as weather_module  # noqa: E402
from app.providers import affiliate, calendar, payments, push, resale  # noqa: E402

# Every table, so new ones are emptied too
ALL_TABLES = [table.name for table in Base.metadata.sorted_tables]
CRON_SECRET = "test-cron-secret"
CRON_HEADERS = {"X-Cron-Secret": CRON_SECRET}


def touched_tables(connection):
    """Tables whose id sequence has been used since the last reset. Truncating only
    these keeps each test fast while ids still start from 1."""
    used = connection.execute(text(
        "SELECT sequencename FROM pg_sequences WHERE schemaname = 'public' AND last_value IS NOT NULL"
    )).scalars().all()
    return [table for table in ALL_TABLES if f"{table}_id_seq" in used]


@pytest.fixture
def client():
    with engine.begin() as connection:
        tables = touched_tables(connection)
        if tables:
            connection.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    return TestClient(app)


def as_user(name):
    return {"X-Test-User": name}


def unit_vector(index, size=512):
    """A 512-dim embedding pointing along one axis, so similarities are easy to predict."""
    vector = [0.0] * size
    vector[index % size] = 1.0
    return vector


def pgvector(vector):
    return "[" + ",".join(map(str, vector)) + "]"


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch):
    """Demo-mode providers with empty state, no rate-limit carry-over, and a known cron secret."""
    for name in ("LLM_API_KEY", "LLM_MODEL", "LLM_BASE_URL", "TRYON_API_TOKEN", "TRYON_MODEL_VERSION",
                 "PAYMENTS_WEBHOOK_SECRET", "PAYMENTS_WEBHOOK_INSECURE_DEMO", "TRUSTED_PROXY_COUNT"):
        monkeypatch.delenv(name, raising=False)
    for name in ("LLM_PROVIDER", "PUSH_PROVIDER", "CALENDAR_PROVIDER", "PAYMENTS_PROVIDER",
                 "AFFILIATE_PROVIDER", "RESALE_PROVIDER"):
        monkeypatch.setenv(name, "mock")
    monkeypatch.setenv("CRON_SECRET", CRON_SECRET)
    monkeypatch.setenv("APP_PUBLIC_URL", "https://app.example.test")
    for module in (affiliate, calendar, payments, push, resale):
        module.registry.reset()
    ratelimit.limiter.reset()
    yield


class FakeWeather:
    """Stands in for Open-Meteo. Change the attributes in a test to steer the forecast."""

    def __init__(self):
        self.temperature = 18.0
        self.weather_code = 2
        self.temp_max = 21.0
        self.temp_min = 12.0
        self.daily_code = 1
        # Place name (lower case) -> result; anything else geocodes to Paris
        self.places = {"nowhere": None}
        self.calls = []

    def __call__(self, url, params):
        from datetime import date, timedelta

        self.calls.append((url, dict(params)))
        if url == weather_module.GEOCODING_URL:
            name = params["name"]
            place = self.places.get(name.lower(), {"latitude": 48.85, "longitude": 2.35, "country": "France", "timezone": "Europe/Paris"})
            return {"results": [] if place is None else [{"name": name.title(), **place}]}
        data = {}
        if "current" in params:
            data["current"] = {"temperature_2m": self.temperature, "weather_code": self.weather_code}
        if "daily" in params:
            start = date.fromisoformat(params["start_date"])
            end = date.fromisoformat(params["end_date"])
            days = [(start + timedelta(days=offset)).isoformat() for offset in range((end - start).days + 1)][:weather_module.MAX_FORECAST_DAYS]
            data["daily"] = {
                "time": days,
                "temperature_2m_max": [self.temp_max] * len(days),
                "temperature_2m_min": [self.temp_min] * len(days),
                "weather_code": [self.daily_code] * len(days),
                "precipitation_probability_max": [10] * len(days),
            }
        return data


@pytest.fixture(autouse=True)
def weather(monkeypatch):
    """Open-Meteo is never called in tests. Request this fixture to adjust the fake."""
    fake = FakeWeather()
    monkeypatch.setattr(weather_module, "_get_json", fake)
    return fake


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def add_item():
    def _add_item(owner, category="17", embedding=None, price=None, name=None, color=None,
                  image_url="https://example.test/item.png", last_worn=None):
        with engine.begin() as connection:
            user_id = connection.execute(
                text(
                    "INSERT INTO users (user_id) VALUES (:owner) "
                    "ON CONFLICT (user_id) DO UPDATE SET user_id = EXCLUDED.user_id RETURNING id"
                ),
                {"owner": owner},
            ).scalar_one()
            return connection.execute(
                text(
                    "INSERT INTO clothing_items (user_id, category, image_url, embedding, price, name, color, last_worn_date) "
                    "VALUES (:user_id, :category, :image_url, CAST(:embedding AS vector), :price, :name, :color, :last_worn) "
                    "RETURNING id"
                ),
                {
                    "user_id": user_id, "category": str(category), "image_url": image_url,
                    "embedding": pgvector(embedding) if embedding is not None else None,
                    "price": price, "name": name, "color": color, "last_worn": last_worn,
                },
            ).scalar_one()

    return _add_item


# (slot, category, name, color, price) for seeded_wardrobe
SEED_ITEMS = [
    ("top", 17, "White tee", "white", 20.0),
    ("top", 4, "Blue oxford shirt", "light blue", 60.0),
    ("top", 15, "Navy sweater", "navy", 80.0),
    ("bottom", 25, "Dark jeans", "indigo", 90.0),
    ("bottom", 21, "Stone chinos", "stone", 70.0),
    ("outer", 1, "Navy blazer", "navy", 150.0),
    ("outer", 10, "Denim jacket", "blue", 85.0),
    ("full", 40, "Black dress", "black", 120.0),
    ("shoes", 50, "White sneakers", "white", 90.0),
    ("shoes", 50, "Brown boots", "brown", 140.0),
    ("accessory", 51, "Leather belt", "brown", 40.0),
]


@pytest.fixture
def seeded_wardrobe(client, add_item):
    """Gives "alice" a small wardrobe across every slot, each item with its own embedding.

    Returns {"owner": "alice", "user_db_id": int, "items": [{"id", "slot", "category", "name", ...}],
    "by_slot": {slot: [ids]}, "ids": [all ids]}. Depends on `client`, so tables start empty.
    """
    items = []
    for index, (slot, category, name, color, price) in enumerate(SEED_ITEMS):
        item_id = add_item("alice", category=category, embedding=unit_vector(index), price=price,
                           name=name, color=color, image_url=f"https://example.test/items/{index}.png")
        items.append({"id": item_id, "slot": slot, "category": str(category), "name": name, "color": color,
                      "price": price, "embedding_axis": index})
    with engine.connect() as connection:
        user_db_id = connection.execute(text("SELECT id FROM users WHERE user_id = 'alice'")).scalar_one()
    by_slot = {}
    for item in items:
        by_slot.setdefault(item["slot"], []).append(item["id"])
    return {"owner": "alice", "user_db_id": user_db_id, "items": items, "by_slot": by_slot,
            "ids": [item["id"] for item in items]}


@pytest.fixture
def make_pro(client):
    """Puts a user on the Pro plan: make_pro("alice")."""
    def _make_pro(owner):
        with engine.begin() as connection:
            user_id = connection.execute(
                text(
                    "INSERT INTO users (user_id) VALUES (:owner) "
                    "ON CONFLICT (user_id) DO UPDATE SET user_id = EXCLUDED.user_id RETURNING id"
                ),
                {"owner": owner},
            ).scalar_one()
            connection.execute(
                text(
                    "INSERT INTO subscriptions (user_id, plan, status, cancel_at_period_end) "
                    "VALUES (:user_id, 'pro', 'active', false) "
                    "ON CONFLICT (user_id) DO UPDATE SET plan = 'pro', status = 'active'"
                ),
                {"user_id": user_id},
            )
            return user_id

    return _make_pro


@pytest.fixture
def last_worn():
    def _last_worn(item_id):
        with engine.connect() as connection:
            return connection.execute(
                text("SELECT last_worn_date FROM clothing_items WHERE id = :id"), {"id": item_id}
            ).scalar_one()

    return _last_worn


@pytest.fixture
def item_count():
    def _item_count():
        with engine.connect() as connection:
            return connection.execute(text("SELECT count(*) FROM clothing_items")).scalar_one()

    return _item_count
