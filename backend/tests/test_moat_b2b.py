"""Developer key management, the B2B API and SSRF-safe fetching (f6)."""
from io import BytesIO

import httpx
import pytest
from PIL import Image
from sqlalchemy import text

from app import tokens
from app.database import engine
from app.moat import b2b, safe_fetch
from conftest import as_user

ALICE = as_user("alice")


def png_bytes(color="red"):
    buffer = BytesIO()
    Image.new("RGB", (8, 8), color).save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture
def fake_fetch(monkeypatch):
    fetched = []

    def _fetch(url, **kwargs):
        fetched.append(url)
        if "broken" in url:
            raise safe_fetch.FetchFailed("Could not download the image")
        if "private" in url:
            raise safe_fetch.UnsafeUrl("Image host resolves to a private address")
        if "notimage" in url:
            return b"not an image"
        return png_bytes()

    monkeypatch.setattr(safe_fetch, "fetch_image_bytes", _fetch)
    return fetched


def create_key(client, name="Shop", user=ALICE, **extra):
    response = client.post("/api/moat/developer/keys", json={"name": name, **extra}, headers=user)
    assert response.status_code == 201, response.text
    return response.json()


def key_headers(key):
    return {"X-API-Key": key["key"]}


def usage_rows():
    with engine.connect() as connection:
        return connection.execute(text("SELECT endpoint, status_code FROM api_usage ORDER BY id")).fetchall()


# --- Key management ---------------------------------------------------------------

def test_developer_overview_starts_empty(client):
    body = client.get("/api/moat/developer", headers=ALICE).json()
    assert body["organization"] is None
    assert body["keys"] == []
    assert body["base_url"] == "/api/b2b/v1"


def test_create_key_is_shown_once_and_hashed(client):
    key = create_key(client, rate_limit_per_minute=20, monthly_quota=400)
    assert key["key"].startswith("sm_live_")
    assert key["prefix"] == key["key"][:12]
    assert key["rate_limit_per_minute"] == 20 and key["monthly_quota"] == 400
    with engine.connect() as connection:
        stored = connection.execute(text("SELECT key_hash, organization_id FROM api_keys")).one()
    assert stored.key_hash == tokens.hash_token(key["key"])
    assert key["key"] not in stored.key_hash
    assert stored.organization_id is not None

    listed = client.get("/api/moat/developer", headers=ALICE).json()
    assert listed["organization"]["name"] == "My organization"
    assert "key" not in listed["keys"][0]
    assert listed["keys"][0]["active"] is True


def test_rename_organization(client):
    response = client.put("/api/moat/developer/organization", json={"name": "  Acme Retail "}, headers=ALICE)
    assert response.status_code == 200
    assert response.json()["name"] == "Acme Retail"
    assert client.put("/api/moat/developer/organization", json={"name": ""}, headers=ALICE).status_code == 422


def test_key_validation_and_limit(client):
    assert client.post("/api/moat/developer/keys", json={"name": "x", "rate_limit_per_minute": 0}, headers=ALICE).status_code == 422
    assert client.post("/api/moat/developer/keys", json={"name": "x", "rate_limit_per_minute": 10_000}, headers=ALICE).status_code == 422
    free = b2b.PLAN_KEY_CAPS["free"]
    for index in range(free["max_active_keys"]):
        create_key(client, name=f"k{index}")
    response = client.post("/api/moat/developer/keys", json={"name": "one too many"}, headers=ALICE)
    assert response.status_code == 400


def test_free_keys_are_capped_server_side(client):
    free = b2b.PLAN_KEY_CAPS["free"]
    # Omitted limits take the plan default: never "unlimited"
    default = create_key(client, name="default")
    assert default["monthly_quota"] == free["monthly_quota"]
    assert default["rate_limit_per_minute"] <= free["rate_limit_per_minute"]
    # Asking for more than the plan allows is clamped
    greedy = create_key(client, name="greedy", rate_limit_per_minute=600, monthly_quota=10_000_000)
    assert greedy["rate_limit_per_minute"] == free["rate_limit_per_minute"]
    assert greedy["monthly_quota"] == free["monthly_quota"]
    with engine.connect() as connection:
        stored = connection.execute(text("SELECT rate_limit_per_minute, monthly_quota FROM api_keys ORDER BY id")).fetchall()
    assert all(row.monthly_quota is not None for row in stored)
    assert max(row.rate_limit_per_minute for row in stored) <= free["rate_limit_per_minute"]
    limits = client.get("/api/moat/developer", headers=ALICE).json()["limits"]
    assert limits["plan"] == "free" and limits["max_active_keys"] == free["max_active_keys"]


def test_pro_caps_and_downgrade(client, make_pro):
    make_pro("alice")
    pro = b2b.PLAN_KEY_CAPS["pro"]
    key = create_key(client, rate_limit_per_minute=600, monthly_quota=50_000)
    assert key["rate_limit_per_minute"] == min(600, pro["rate_limit_per_minute"])
    assert key["monthly_quota"] == 50_000
    me = client.get("/api/b2b/v1/me", headers=key_headers(key)).json()
    assert me["rate_limit_per_minute"] == key["rate_limit_per_minute"]
    # After a downgrade the same key is held to the Free caps
    with engine.begin() as connection:
        connection.execute(text("UPDATE subscriptions SET plan = 'free'"))
    me = client.get("/api/b2b/v1/me", headers=key_headers(key)).json()
    assert me["rate_limit_per_minute"] == b2b.PLAN_KEY_CAPS["free"]["rate_limit_per_minute"]
    assert me["monthly_quota"] == b2b.PLAN_KEY_CAPS["free"]["monthly_quota"]


def test_revoke_key_blocks_api(client, fake_fetch):
    key = create_key(client)
    assert client.get("/api/b2b/v1/me", headers=key_headers(key)).status_code == 200
    # Another user cannot revoke it
    assert client.delete(f"/api/moat/developer/keys/{key['id']}", headers=as_user("mallory")).status_code == 404
    revoked = client.delete(f"/api/moat/developer/keys/{key['id']}", headers=ALICE)
    assert revoked.status_code == 200 and revoked.json()["active"] is False
    assert client.get("/api/b2b/v1/me", headers=key_headers(key)).status_code == 401
    # A revoked key frees its slot
    assert client.get("/api/moat/developer", headers=ALICE).json()["keys"][0]["revoked_at"] is not None


def test_keys_are_scoped_to_user(client):
    create_key(client)
    assert client.get("/api/moat/developer", headers=as_user("bob")).json()["keys"] == []


def test_developer_feature_flag(client, monkeypatch):
    key = create_key(client)
    monkeypatch.setenv("FEATURE_B2B_API", "false")
    assert client.get("/api/moat/developer", headers=ALICE).status_code == 404
    assert client.get("/api/b2b/v1/me", headers=key_headers(key)).status_code == 404


# --- Authentication, metering, limits ------------------------------------------------

def test_api_needs_valid_key(client):
    assert client.get("/api/b2b/v1/me").status_code == 401
    assert client.get("/api/b2b/v1/me", headers={"X-API-Key": "sm_live_nope"}).status_code == 401
    # A user session is not enough
    assert client.get("/api/b2b/v1/me", headers=ALICE).status_code == 401
    assert usage_rows() == []


def test_usage_is_metered_including_errors(client, fake_fetch):
    key = create_key(client)
    headers = key_headers(key)
    assert client.get("/api/b2b/v1/me", headers=headers).status_code == 200
    assert client.post("/api/b2b/v1/categorize", json={"image_url": "https://cdn.test/broken.png"}, headers=headers).status_code == 422
    assert client.post("/api/b2b/v1/categorize", json={}, headers=headers).status_code == 422
    rows = usage_rows()
    assert [row.status_code for row in rows] == [200, 422, 422]
    assert rows[0].endpoint == "/api/b2b/v1/me"
    assert rows[1].endpoint == "/api/b2b/v1/categorize"

    me = client.get("/api/b2b/v1/me", headers=headers).json()
    assert me["usage_this_month"] == 3

    usage = client.get("/api/moat/developer/usage?days=7", headers=ALICE).json()
    assert usage["total_requests"] == 4
    assert usage["total_errors"] == 2
    assert usage["daily"][-1]["requests"] == 4
    assert len(usage["daily"]) == 7
    categorize = next(entry for entry in usage["endpoints"] if entry["endpoint"] == "/api/b2b/v1/categorize")
    assert categorize == {**categorize, "requests": 2, "errors": 2}
    assert usage["by_key"] == [{"key_id": key["id"], "requests": 4}]
    assert client.get("/api/moat/developer", headers=ALICE).json()["keys"][0]["last_used_at"] is not None
    # Other users see none of it
    assert client.get("/api/moat/developer/usage", headers=as_user("bob")).json()["total_requests"] == 0


def test_rate_limit_per_key(client):
    key = create_key(client, rate_limit_per_minute=2)
    headers = key_headers(key)
    statuses = [client.get("/api/b2b/v1/me", headers=headers).status_code for _ in range(3)]
    assert statuses == [200, 200, 429]
    assert [row.status_code for row in usage_rows()] == [200, 200, 429]
    other = create_key(client, name="other", rate_limit_per_minute=2)
    assert client.get("/api/b2b/v1/me", headers=key_headers(other)).status_code == 200


def test_monthly_quota(client):
    key = create_key(client, monthly_quota=2)
    headers = key_headers(key)
    statuses = [client.get("/api/b2b/v1/me", headers=headers).status_code for _ in range(3)]
    assert statuses == [200, 200, 429]


# --- Endpoints ------------------------------------------------------------------------

def test_categorize(client, fake_fetch):
    key = create_key(client)
    response = client.post("/api/b2b/v1/categorize", json={"image_url": "https://cdn.test/tee.png"}, headers=key_headers(key))
    assert response.status_code == 200
    assert response.json() == {"image_url": "https://cdn.test/tee.png", "category": 17, "name": "Tee",
                               "slot": "top", "garment_type": "clothing"}
    assert fake_fetch == ["https://cdn.test/tee.png"]


def test_categorize_shoes_are_not_clothing(client, fake_fetch, monkeypatch):
    from app import util

    monkeypatch.setattr(util, "predict_category", lambda image: 50)
    key = create_key(client)
    body = client.post("/api/b2b/v1/categorize", json={"image_url": "https://cdn.test/s.png"}, headers=key_headers(key)).json()
    assert body["garment_type"] == "shoes" and body["slot"] == "shoes"


def test_categorize_rejects_unsafe_and_unreadable(client, fake_fetch):
    headers = key_headers(create_key(client))
    assert client.post("/api/b2b/v1/categorize", json={"image_url": "https://private.test/x"}, headers=headers).status_code == 400
    assert client.post("/api/b2b/v1/categorize", json={"image_url": "https://cdn.test/notimage"}, headers=headers).status_code == 422


def test_remove_background(client, fake_fetch, monkeypatch):
    from app import background

    monkeypatch.setattr(background, "remove_background", lambda data: b"\x89PNG-cut-out")
    headers = key_headers(create_key(client))
    response = client.post("/api/b2b/v1/remove-background", json={"image_url": "https://cdn.test/a.png"}, headers=headers)
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content == b"\x89PNG-cut-out"


def test_compatibility(client, fake_fetch, monkeypatch):
    from app import util

    embeddings = iter([[1.0, 0.0], [1.0, 0.0], [0.0, 1.0]])
    monkeypatch.setattr(util, "get_clip_embedding", lambda image: next(embeddings))
    headers = key_headers(create_key(client))
    urls = ["https://cdn.test/a.png", "https://cdn.test/b.png", "https://cdn.test/c.png"]
    response = client.post("/api/b2b/v1/compatibility", json={"image_urls": urls}, headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert [pair["score"] for pair in body["pairs"]] == [1.0, 0.5, 0.5]
    assert body["score"] == round(2 / 3, 4)
    assert body["verdict"] == "good"
    assert [item["image_url"] for item in body["items"]] == urls


def test_compatibility_validation(client, fake_fetch):
    headers = key_headers(create_key(client))
    assert client.post("/api/b2b/v1/compatibility", json={"image_urls": ["https://cdn.test/a.png"]}, headers=headers).status_code == 422
    same = ["https://cdn.test/a.png", "https://cdn.test/a.png"]
    assert client.post("/api/b2b/v1/compatibility", json={"image_urls": same}, headers=headers).status_code == 400


def test_openapi_documents_b2b(client):
    schema = client.get("/openapi.json").json()
    operation = schema["paths"]["/api/b2b/v1/categorize"]["post"]
    assert operation["tags"] == ["B2B API v1"]
    assert "APIKeyHeader" in schema["components"]["securitySchemes"]


# --- SSRF-safe fetching -------------------------------------------------------------------

def public_resolver(host):
    return ["93.184.216.34"]


@pytest.mark.parametrize("url", [
    "http://cdn.test/a.png",
    "https://user:pw@cdn.test/a.png",
    "https://cdn.test:8443/a.png",
    "https://localhost/a.png",
    "https://127.0.0.1/a.png",
    "https://169.254.169.254/latest/meta-data",
    "https://10.0.0.5/a.png",
    "https://[::1]/a.png",
    "https://[::ffff:127.0.0.1]/a.png",
    "file:///etc/passwd",
    "https://" + "a" * 3000 + ".test/x",
])
def test_validate_url_rejects_unsafe(url):
    with pytest.raises(safe_fetch.UnsafeUrl):
        safe_fetch.validate_url(url, resolver=public_resolver)


def test_validate_url_rejects_hosts_resolving_privately():
    with pytest.raises(safe_fetch.UnsafeUrl):
        safe_fetch.validate_url("https://sneaky.test/a.png", resolver=lambda host: ["93.184.216.34", "192.168.1.4"])
    assert safe_fetch.validate_url("https://cdn.test/a.png", resolver=public_resolver) == ("cdn.test", "93.184.216.34")


def test_allow_list(monkeypatch):
    monkeypatch.setenv("B2B_ALLOWED_IMAGE_HOSTS", ".shopcdn.test, images.brand.test")
    assert safe_fetch.validate_url("https://a.shopcdn.test/x.png", resolver=public_resolver)
    assert safe_fetch.validate_url("https://images.brand.test/x.png", resolver=public_resolver)
    # Our own storage is always allowed
    assert safe_fetch.validate_url("https://project.supabase.test/storage/v1/object/public/a.png", resolver=public_resolver)
    with pytest.raises(safe_fetch.UnsafeUrl):
        safe_fetch.validate_url("https://evil.test/x.png", resolver=public_resolver)


def test_fetch_pins_checked_address_and_follows_safe_redirects():
    seen = []

    def handler(request):
        seen.append((str(request.url), request.headers["host"], request.extensions.get("sni_hostname")))
        if request.url.path == "/start":
            return httpx.Response(302, headers={"location": "https://cdn.test/final.png"})
        return httpx.Response(200, headers={"content-type": "image/png"}, content=b"img")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert safe_fetch.fetch_image_bytes("https://cdn.test/start", client=client, resolver=public_resolver) == b"img"
    assert seen[0] == ("https://93.184.216.34/start", "cdn.test", "cdn.test")
    assert seen[1][0] == "https://93.184.216.34/final.png"


def test_fetch_blocks_redirect_to_private_address():
    def handler(request):
        return httpx.Response(302, headers={"location": "https://169.254.169.254/latest"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(safe_fetch.UnsafeUrl):
        safe_fetch.fetch_image_bytes("https://cdn.test/start", client=client, resolver=public_resolver)


def test_fetch_enforces_total_deadline(monkeypatch):
    # A server trickling chunks: each read is quick, but the whole download is not
    ticks = iter(range(0, 1000))
    monkeypatch.setattr(safe_fetch, "_clock", lambda: float(next(ticks)))

    class Trickle(httpx.SyncByteStream):
        def __iter__(self):
            for _ in range(100):
                yield b"x"

    client = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, headers={"content-type": "image/png"}, stream=Trickle())))
    with pytest.raises(safe_fetch.FetchTimeout):
        safe_fetch.fetch_image_bytes("https://cdn.test/slow.png", client=client, resolver=public_resolver, deadline=10.0)


def test_fetch_refuses_when_deadline_already_passed():
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"img")))
    import time

    with pytest.raises(safe_fetch.FetchTimeout):
        safe_fetch.fetch_image_bytes("https://cdn.test/a.png", client=client, resolver=public_resolver,
                                     deadline=time.monotonic() - 1)


def test_compatibility_has_overall_time_budget(client, monkeypatch):
    from app.routes import b2b_routes

    headers = key_headers(create_key(client))

    def slow_fetch(url, deadline=None, **kwargs):
        assert deadline is not None
        raise safe_fetch.FetchTimeout("Downloading the image took too long")

    monkeypatch.setattr(safe_fetch, "fetch_image_bytes", slow_fetch)
    urls = ["https://cdn.test/a.png", "https://cdn.test/b.png"]
    assert client.post("/api/b2b/v1/compatibility", json={"image_urls": urls}, headers=headers).status_code == 504
    monkeypatch.setattr(b2b_routes, "COMPATIBILITY_BUDGET_SECONDS", -1)
    assert client.post("/api/b2b/v1/compatibility", json={"image_urls": urls}, headers=headers).status_code == 504


def test_fetch_rejects_non_images_large_bodies_and_redirect_loops(monkeypatch):
    def make(response):
        return httpx.Client(transport=httpx.MockTransport(lambda request: response))

    with pytest.raises(safe_fetch.FetchFailed):
        safe_fetch.fetch_image_bytes("https://cdn.test/a", client=make(httpx.Response(200, headers={"content-type": "text/html"}, content=b"<html>")), resolver=public_resolver)
    with pytest.raises(safe_fetch.FetchFailed):
        safe_fetch.fetch_image_bytes("https://cdn.test/a", client=make(httpx.Response(404)), resolver=public_resolver)
    monkeypatch.setattr(safe_fetch, "MAX_IMAGE_BYTES", 4)
    with pytest.raises(safe_fetch.FetchFailed):
        safe_fetch.fetch_image_bytes("https://cdn.test/a", client=make(httpx.Response(200, headers={"content-type": "image/png"}, content=b"123456")), resolver=public_resolver)
    loop = make(httpx.Response(302, headers={"location": "https://cdn.test/a"}))
    with pytest.raises(safe_fetch.FetchFailed):
        safe_fetch.fetch_image_bytes("https://cdn.test/a", client=loop, resolver=public_resolver)
