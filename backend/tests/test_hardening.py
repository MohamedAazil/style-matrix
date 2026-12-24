"""Rate limiter, atomic plan limits, resale draft allowance and back-dated wear logging."""
import threading
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import text
from starlette.requests import Request

from app import entitlements, ratelimit
from app.database import SessionLocal, engine
from app.models import User
from app.providers import llm
from app.wardrobe_ops import record_wear
from conftest import as_user

ALICE = as_user("alice")


def make_request(client_host="203.0.113.9", forwarded=None):
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded else []
    return Request({"type": "http", "headers": headers, "client": (client_host, 1234)})


# --- client_ip ----------------------------------------------------------------------

def test_client_ip_ignores_forwarded_header_by_default():
    request = make_request(forwarded="1.2.3.4")
    assert ratelimit.client_ip(request) == "203.0.113.9"


def test_client_ip_trusts_only_configured_proxy_hops(monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXY_COUNT", "1")
    # The client spoofs the first entry; our one proxy appends the real address
    request = make_request(client_host="10.0.0.2", forwarded="6.6.6.6, 198.51.100.7")
    assert ratelimit.client_ip(request) == "198.51.100.7"
    monkeypatch.setenv("TRUSTED_PROXY_COUNT", "2")
    assert ratelimit.client_ip(request) == "6.6.6.6"
    assert ratelimit.client_ip(make_request(client_host="10.0.0.2")) == "10.0.0.2"
    monkeypatch.setenv("TRUSTED_PROXY_COUNT", "nonsense")
    assert ratelimit.client_ip(request) == "10.0.0.2"


def test_spoofed_forwarded_for_does_not_bypass_public_limits(client):
    # Each request claims a different client, but they all come from one connection
    statuses = [
        client.get("/api/public/moat/impact/" + "x" * 20, headers={"X-Forwarded-For": f"9.9.9.{index}"}).status_code
        for index in range(62)
    ]
    assert 429 in statuses


# --- RateLimiter memory -----------------------------------------------------------------

def test_limiter_drops_idle_keys():
    now = [1000.0]
    limiter = ratelimit.RateLimiter(sweep_interval=30, clock=lambda: now[0])
    for index in range(100):
        assert limiter.hit(f"ip:{index}", 5, 10)
    assert limiter.key_count() == 100
    now[0] += 11
    # Pruning a key that empties removes it
    assert limiter.hit("ip:0", 5, 10)
    now[0] += 40
    limiter.hit("fresh", 5, 10)  # triggers the periodic sweep
    assert limiter.key_count() == 1


def test_limiter_caps_tracked_keys():
    now = [0.0]
    limiter = ratelimit.RateLimiter(max_keys=50, sweep_interval=10_000, clock=lambda: now[0])
    for index in range(500):
        limiter.hit(f"k{index}", 1, 60)
    assert limiter.key_count() <= 50
    # Limits still apply to live keys
    assert limiter.hit("k499", 1, 60) is False


# --- Atomic consume -------------------------------------------------------------------------

def make_user(name):
    with engine.begin() as connection:
        return connection.execute(
            text("INSERT INTO users (user_id) VALUES (:n) ON CONFLICT (user_id) DO UPDATE SET user_id = EXCLUDED.user_id "
                 "RETURNING id"), {"n": name}).scalar_one()


def test_consume_is_atomic_under_concurrency(client):
    user_id = make_user("racer")
    limit = entitlements.PLANS["free"]["limits"]["tryons"]
    results, barrier = [], threading.Barrier(10)

    def attempt():
        session = SessionLocal()
        try:
            user = session.get(User, user_id)
            barrier.wait()
            entitlements.consume(session, user, "tryons")
            results.append("ok")
        except HTTPException as error:
            results.append(error.status_code)
        finally:
            session.close()

    threads = [threading.Thread(target=attempt) for _ in range(10)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results.count("ok") == limit
    assert results.count(402) == 10 - limit
    with engine.connect() as connection:
        count = connection.execute(text("SELECT count FROM usage_counters WHERE user_id = :u AND metric = 'tryons'"),
                                   {"u": user_id}).scalar_one()
    assert count == limit


def test_consume_402_shape_and_refund(client, db):
    user = db.get(User, make_user("refunder"))
    limit = entitlements.PLANS["free"]["limits"]["imports"]
    for _ in range(limit):
        entitlements.consume(db, user, "imports")
    with pytest.raises(HTTPException) as error:
        entitlements.consume(db, user, "imports")
    assert error.value.status_code == 402
    detail = error.value.detail
    assert set(detail) == {"code", "message", "metric", "limit", "used", "plan"}
    assert detail["code"] == "limit_reached" and detail["used"] == limit and detail["plan"] == "free"
    entitlements.refund(db, user, "imports")
    assert entitlements.get_usage(db, user, "imports") == limit - 1
    assert entitlements.consume(db, user, "imports") == limit
    with pytest.raises(ValueError):
        entitlements.consume(db, user, "trips")


# --- Resale draft allowance ------------------------------------------------------------------

def test_listing_drafts_fall_back_to_template_when_used_up(client, add_item, db, monkeypatch):
    calls = []

    def fake_chat_json(messages, **kwargs):
        calls.append(messages)
        return {"title": "Model-written title", "description": "Lovely"}, llm.mock_result("")

    monkeypatch.setattr(llm, "chat_json", fake_chat_json)
    first = add_item("alice", category=38, price=200.0, name="Wool coat", color="camel")
    second = add_item("alice", category=4, price=60.0, name="Oxford shirt", color="white")
    written = client.post("/api/money/resale/drafts", json={"item_id": first, "platform": "ebay"}, headers=ALICE).json()
    assert written["title"] == "Model-written title" and len(calls) == 1

    user = db.query(User).filter(User.user_id == "alice").one()
    limit = entitlements.PLANS["free"]["limits"]["listing_drafts"]
    entitlements.increment_usage(db, user, "listing_drafts", limit)
    fallback = client.post("/api/money/resale/drafts", json={"item_id": second, "platform": "ebay"}, headers=ALICE)
    assert fallback.status_code == 200
    assert fallback.json()["generated_by"] == "template"
    assert len(calls) == 1  # no model call past the allowance


def test_pro_listing_drafts_are_unlimited(client, add_item, db, make_pro):
    make_pro("alice")
    item = add_item("alice", category=38, price=200.0, name="Wool coat", color="camel")
    user = db.query(User).filter(User.user_id == "alice").one()
    entitlements.increment_usage(db, user, "listing_drafts", 500)
    draft = client.post("/api/money/resale/drafts", json={"item_id": item, "platform": "ebay"}, headers=ALICE).json()
    assert draft["generated_by"] != "template"


# --- Back-dated wear ---------------------------------------------------------------------------

def test_back_dated_wear_does_not_pull_item_from_wash(seeded_wardrobe, db, client, last_worn):
    top = seeded_wardrobe["by_slot"]["top"][0]
    user_db_id = seeded_wardrobe["user_db_id"]
    recent = record_wear(db, user_db_id, [top])
    worn_recently = last_worn(top)
    older = record_wear(db, user_db_id, [top], worn_at=datetime.now(timezone.utc) - timedelta(days=10))
    assert last_worn(top) == worn_recently
    # Undoing the back-dated wear leaves the recent date alone
    assert client.post("/api/wardrobe/undo-wear", json={"outfit_key": older}, headers=ALICE).status_code == 200
    assert last_worn(top) == worn_recently
    # A newer wear still moves the date forward, and undo restores the previous one
    newer = record_wear(db, user_db_id, [top], worn_at=datetime.now(timezone.utc) + timedelta(minutes=1))
    assert last_worn(top) > worn_recently
    client.post("/api/wardrobe/undo-wear", json={"outfit_key": newer}, headers=ALICE)
    assert last_worn(top) == worn_recently
    client.post("/api/wardrobe/undo-wear", json={"outfit_key": recent}, headers=ALICE)
    assert last_worn(top) is None


# --- Daily: OAuth state, cron secret, overlapping cron runs ---------------------------------

CAL_REDIRECT = "https://app.example.test/events"


def _state_from(url):
    return dict(part.split("=", 1) for part in url.split("?", 1)[1].split("&"))["state"].replace("%2E", ".")


def test_oauth_state_is_keyed_expires_and_binds_redirect(client, monkeypatch):
    import time as time_module

    from app.daily import planner
    from app.tokens import hash_token

    url = client.post("/api/daily/calendar/google/connect", headers=ALICE,
                      json={"redirect_uri": CAL_REDIRECT}).json()["authorize_url"]
    state = _state_from(url)

    def callback(value, redirect=CAL_REDIRECT):
        return client.post("/api/daily/calendar/google/callback", headers=ALICE,
                           json={"code": "demo-google", "state": value, "redirect_uri": redirect})

    # The old unkeyed form (sha256 of user id, provider and nonce) is computable by anyone
    forged = f"nonce123.{hash_token('alice:google:nonce123')}"
    assert callback(forged).status_code == 400
    # A different redirect than the one the flow started with is refused
    assert callback(state, "https://evil.example.test/events").status_code == 400
    # Expired links are refused
    real_time = time_module.time
    monkeypatch.setattr(planner.time, "time", lambda: real_time() + planner.STATE_TTL_SECONDS + 5)
    assert callback(state).status_code == 400
    monkeypatch.setattr(planner.time, "time", real_time)
    assert callback(state).status_code == 200


def test_cron_secret_non_ascii_header_is_401_not_500(client):
    url = "/api/public/daily/cron/send-due-notifications"
    response = client.post(url, headers={"X-Cron-Secret": "caf\u00e9".encode("latin-1")})
    assert response.status_code == 401


def test_cron_refuses_everything_without_secret(client, monkeypatch):
    from conftest import CRON_HEADERS

    monkeypatch.setenv("CRON_SECRET", "")
    url = "/api/public/daily/cron/send-due-notifications"
    assert client.post(url, headers=CRON_HEADERS).status_code == 401
    assert client.post(url, headers={"X-Cron-Secret": ""}).status_code == 401


def test_overlapping_cron_runs_send_once(client, db, monkeypatch):
    from app.daily import morning

    client.put("/api/daily/settings", headers=ALICE, json={"notify_enabled": True, "notify_time": "07:30"})
    now = datetime(2026, 12, 24, 7, 45, tzinfo=timezone.utc)
    assert morning.send_due_notifications(db, now=now)["sent"] == 1
    # A second run working from a snapshot taken before the first one finished still
    # believes the user is due; the atomic claim must stop it sending again
    monkeypatch.setattr(morning, "is_due", lambda settings, when: True)
    other = SessionLocal()
    try:
        second = morning.send_due_notifications(other, now=now)
    finally:
        other.close()
    assert second["sent"] == 0 and second["skipped"] == 1
    with engine.connect() as connection:
        sent = connection.execute(text("SELECT count(*) FROM notifications WHERE kind = 'morning_outfit'")).scalar_one()
    assert sent == 1
