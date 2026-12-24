"""Try-on jobs and selfie wear logging (/api/vision)."""
import sys
from io import BytesIO

import httpx
import pytest
from PIL import Image
from sqlalchemy import text

from conftest import SUPABASE_URL, as_user, unit_vector
from app.database import engine
from app.vision import tryon_jobs

ALICE = as_user("alice")
BOB = as_user("bob")
PHOTO_URL = f"{SUPABASE_URL}/storage/v1/object/public/images/body/me.jpg"


def png_bytes(size=(120, 240), color=(200, 30, 30)):
    buffer = BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def ids(seeded, *names):
    by_name = {item["name"]: item["id"] for item in seeded["items"]}
    return [by_name[name] for name in names]


# ---------------------------------------------------------------------------
# Fake hosted try-on API
# ---------------------------------------------------------------------------

class FakeTryOnHost:
    """A Replicate-style predictions API. Each prediction finishes after `polls_to_finish` GETs."""

    def __init__(self, polls_to_finish=1, fail_create=False, fail_render=False):
        self.polls_to_finish = polls_to_finish
        self.fail_create = fail_create
        self.fail_render = fail_render
        self.created = []
        self.polls = {}

    def __call__(self, request: httpx.Request):
        import json

        if request.method == "POST" and request.url.path.endswith("/predictions"):
            if self.fail_create:
                return httpx.Response(500, json={"detail": "boom"})
            body = json.loads(request.content)
            prediction_id = f"pred{len(self.created) + 1}"
            self.created.append({"id": prediction_id, **body})
            return httpx.Response(201, json={"id": prediction_id, "status": "starting", "output": None})
        if request.method == "GET":
            prediction_id = request.url.path.rsplit("/", 1)[-1]
            self.polls[prediction_id] = self.polls.get(prediction_id, 0) + 1
            if self.polls[prediction_id] < self.polls_to_finish:
                return httpx.Response(200, json={"id": prediction_id, "status": "processing"})
            if self.fail_render:
                return httpx.Response(200, json={"id": prediction_id, "status": "failed", "error": "bad pose"})
            return httpx.Response(200, json={
                "id": prediction_id, "status": "succeeded",
                "output": [f"https://cdn.tryon.test/{prediction_id}.png"],
            })
        return httpx.Response(404)


@pytest.fixture
def host(monkeypatch):
    monkeypatch.setenv("TRYON_API_TOKEN", "token")
    monkeypatch.setenv("TRYON_MODEL_VERSION", "version-1")
    fake = FakeTryOnHost()
    client = httpx.Client(base_url="https://tryon.test/v1", transport=httpx.MockTransport(fake))
    monkeypatch.setattr(tryon_jobs, "http_client", lambda: client)
    yield fake
    client.close()


def add_photo(client, headers=ALICE, url=PHOTO_URL, make_default=True):
    response = client.post("/api/vision/body-photos", json={"image_url": url, "make_default": make_default},
                           headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


# ---------------------------------------------------------------------------
# Body photos
# ---------------------------------------------------------------------------

def test_body_photos_crud_and_default(client):
    first = add_photo(client, make_default=False)
    assert first["is_default"] is True  # the first photo is always the default
    second = add_photo(client, url="https://images.example.test/me2.jpg", make_default=False)
    assert second["is_default"] is False

    response = client.post(f"/api/vision/body-photos/{second['id']}/default", headers=ALICE)
    assert response.json()["is_default"] is True
    photos = client.get("/api/vision/body-photos", headers=ALICE).json()["results"]
    assert [(p["id"], p["is_default"]) for p in photos] == [(second["id"], True), (first["id"], False)]

    assert client.delete(f"/api/vision/body-photos/{second['id']}", headers=ALICE).status_code == 200
    photos = client.get("/api/vision/body-photos", headers=ALICE).json()["results"]
    assert [(p["id"], p["is_default"]) for p in photos] == [(first["id"], True)]


def test_body_photo_rejects_bad_urls_and_other_users(client):
    for url in ("http://insecure.test/a.jpg", "javascript:alert(1)", "ftp://x/y.png"):
        response = client.post("/api/vision/body-photos", json={"image_url": url}, headers=ALICE)
        assert response.status_code == 400
    photo = add_photo(client)
    assert client.delete(f"/api/vision/body-photos/{photo['id']}", headers=BOB).status_code == 404
    assert client.post(f"/api/vision/body-photos/{photo['id']}/default", headers=BOB).status_code == 404
    assert client.get("/api/vision/body-photos", headers=BOB).json()["results"] == []


def test_feature_flag_turns_routes_off(client, monkeypatch):
    monkeypatch.setenv("FEATURE_TRY_ON", "false")
    monkeypatch.setenv("FEATURE_SELFIE_LOGGING", "false")
    assert client.get("/api/vision/body-photos", headers=ALICE).status_code == 404
    assert client.get("/api/vision/tryon/status", headers=ALICE).status_code == 404
    assert client.get("/api/vision/selfie/logs", headers=ALICE).status_code == 404


# ---------------------------------------------------------------------------
# Try-on without a configured host
# ---------------------------------------------------------------------------

def test_status_not_configured(client):
    data = client.get("/api/vision/tryon/status", headers=ALICE).json()
    assert data["configured"] is False
    assert data["mode"] == "not_configured"
    assert data["usage"] == {"plan": "free", "limit": 3, "used": 0}
    assert data["has_body_photo"] is False


def test_not_configured_job_is_a_free_preview(client, seeded_wardrobe):
    add_photo(client)
    outfit = ids(seeded_wardrobe, "White tee", "Dark jeans", "White sneakers")
    for _ in range(5):  # more than the free limit: previews don't count
        response = client.post("/api/vision/tryon/jobs", json={"item_ids": outfit}, headers=ALICE)
        assert response.status_code == 201, response.text
    job = response.json()
    assert job["status"] == "not_configured"
    assert job["preview"] is True
    assert job["person_image_url"] == PHOTO_URL
    assert [item["id"] for item in job["items"]] == outfit
    assert [item["rendered"] for item in job["items"]] == [True, True, False]
    assert client.get("/api/vision/tryon/status", headers=ALICE).json()["usage"]["used"] == 0
    # Polling a preview leaves it alone
    assert client.get(f"/api/vision/tryon/jobs/{job['id']}", headers=ALICE).json()["status"] == "not_configured"


def test_job_needs_a_photo_and_renderable_items(client, seeded_wardrobe):
    outfit = ids(seeded_wardrobe, "White tee")
    response = client.post("/api/vision/tryon/jobs", json={"item_ids": outfit}, headers=ALICE)
    assert response.status_code == 400
    assert "photo" in response.json()["detail"]

    add_photo(client)
    shoes_only = ids(seeded_wardrobe, "White sneakers", "Leather belt")
    assert client.post("/api/vision/tryon/jobs", json={"item_ids": shoes_only}, headers=ALICE).status_code == 400
    assert client.post("/api/vision/tryon/jobs", json={}, headers=ALICE).status_code == 400


def test_job_items_and_photos_must_be_owned(client, seeded_wardrobe, add_item):
    bob_item = add_item("bob", category="17")
    bob_photo = add_photo(client, headers=BOB)
    add_photo(client)
    assert client.post("/api/vision/tryon/jobs", json={"item_ids": [bob_item]}, headers=ALICE).status_code == 404
    response = client.post("/api/vision/tryon/jobs", json={
        "item_ids": ids(seeded_wardrobe, "White tee"), "body_photo_id": bob_photo["id"],
    }, headers=ALICE)
    assert response.status_code == 404


def test_saved_outfit_job_and_gallery(client, seeded_wardrobe):
    add_photo(client)
    outfit = ids(seeded_wardrobe, "Black dress", "Brown boots")
    saved = client.post("/api/wardrobe/saved-outfits", json={"name": "Dinner", "item_ids": outfit}, headers=ALICE).json()
    job = client.post("/api/vision/tryon/jobs", json={"saved_outfit_id": saved["id"]}, headers=ALICE).json()
    assert job["saved_outfit_id"] == saved["id"]
    assert job["item_ids"] == outfit

    gallery = client.get("/api/vision/tryon/jobs", headers=ALICE).json()
    assert gallery["total"] == 1 and gallery["results"][0]["id"] == job["id"]
    assert client.get("/api/vision/tryon/jobs", headers=BOB).json()["results"] == []
    assert client.get(f"/api/vision/tryon/jobs/{job['id']}", headers=BOB).status_code == 404
    assert client.delete(f"/api/vision/tryon/jobs/{job['id']}", headers=BOB).status_code == 404
    assert client.delete(f"/api/vision/tryon/jobs/{job['id']}", headers=ALICE).status_code == 200
    assert client.get("/api/vision/tryon/jobs", headers=ALICE).json()["total"] == 0

    other = client.post("/api/vision/tryon/jobs", json={"saved_outfit_id": 9999}, headers=ALICE)
    assert other.status_code == 404


def test_person_image_url_instead_of_saved_photo(client, seeded_wardrobe):
    outfit = ids(seeded_wardrobe, "Navy sweater")
    response = client.post("/api/vision/tryon/jobs", json={
        "item_ids": outfit, "person_image_url": "https://images.example.test/full.jpg",
    }, headers=ALICE)
    assert response.status_code == 201
    assert response.json()["body_photo_id"] is None
    bad = client.post("/api/vision/tryon/jobs", json={"item_ids": outfit, "person_image_url": "http://x.test/a"},
                      headers=ALICE)
    assert bad.status_code == 400


# ---------------------------------------------------------------------------
# Try-on with the hosted API (mocked transport)
# ---------------------------------------------------------------------------

def test_render_plan_order(seeded_wardrobe, db):
    from app.models import ClothingItem

    def plan_for(*names):
        rows = [db.get(ClothingItem, item_id) for item_id in ids(seeded_wardrobe, *names)]
        return [(item.name, category) for item, category in tryon_jobs.render_plan(rows)]

    assert plan_for("Dark jeans", "White tee", "Navy blazer") == [("White tee", "upper_body"), ("Dark jeans", "lower_body")]
    assert plan_for("Navy blazer", "Stone chinos") == [("Navy blazer", "upper_body"), ("Stone chinos", "lower_body")]
    assert plan_for("Black dress", "White tee", "Brown boots") == [("Black dress", "dresses")]
    assert plan_for("Leather belt") == []


def test_live_job_chains_garments_and_counts_usage(client, seeded_wardrobe, host):
    add_photo(client)
    outfit = ids(seeded_wardrobe, "White tee", "Dark jeans")
    job = client.post("/api/vision/tryon/jobs", json={"item_ids": outfit}, headers=ALICE).json()
    assert job["status"] == "queued"
    assert job["provider"] == "hosted"
    assert len(host.created) == 1
    first = host.created[0]
    assert first["version"] == "version-1"
    assert first["input"]["human_img"] == PHOTO_URL
    assert first["input"]["garm_img"] == "https://example.test/items/0.png"
    assert first["input"]["category"] == "upper_body"
    assert "White tee" in first["input"]["garment_des"]
    assert client.get("/api/vision/tryon/status", headers=ALICE).json()["usage"]["used"] == 1

    # First poll: the top is done, so the bottom is rendered onto that result
    polled = client.get(f"/api/vision/tryon/jobs/{job['id']}", headers=ALICE).json()
    assert polled["status"] == "processing"
    assert len(host.created) == 2
    assert host.created[1]["input"]["human_img"] == "https://cdn.tryon.test/pred1.png"
    assert host.created[1]["input"]["category"] == "lower_body"

    done = client.get(f"/api/vision/tryon/jobs/{job['id']}", headers=ALICE).json()
    assert done["status"] == "succeeded"
    assert done["result_url"] == "https://cdn.tryon.test/pred2.png"
    # Finished jobs aren't polled again
    client.get(f"/api/vision/tryon/jobs/{job['id']}", headers=ALICE)
    assert host.polls == {"pred1": 1, "pred2": 1}


def test_live_job_waits_while_processing(client, seeded_wardrobe, host):
    host.polls_to_finish = 3
    add_photo(client)
    job = client.post("/api/vision/tryon/jobs", json={"item_ids": ids(seeded_wardrobe, "Black dress")},
                      headers=ALICE).json()
    statuses = [client.get(f"/api/vision/tryon/jobs/{job['id']}", headers=ALICE).json()["status"] for _ in range(3)]
    assert statuses == ["processing", "processing", "succeeded"]


def test_live_job_render_failure(client, seeded_wardrobe, host):
    host.fail_render = True
    add_photo(client)
    job = client.post("/api/vision/tryon/jobs", json={"item_ids": ids(seeded_wardrobe, "White tee")},
                      headers=ALICE).json()
    failed = client.get(f"/api/vision/tryon/jobs/{job['id']}", headers=ALICE).json()
    assert failed["status"] == "failed"
    assert failed["error"] == "bad pose"


def test_live_job_create_failure_is_not_counted(client, seeded_wardrobe, host):
    host.fail_create = True
    add_photo(client)
    response = client.post("/api/vision/tryon/jobs", json={"item_ids": ids(seeded_wardrobe, "White tee")},
                           headers=ALICE)
    assert response.status_code == 201
    assert response.json()["status"] == "failed"
    assert client.get("/api/vision/tryon/status", headers=ALICE).json()["usage"]["used"] == 0


def test_free_plan_limit_and_pro_unlimited(client, seeded_wardrobe, host, make_pro):
    add_photo(client)
    body = {"item_ids": ids(seeded_wardrobe, "White tee")}
    for _ in range(3):
        assert client.post("/api/vision/tryon/jobs", json=body, headers=ALICE).status_code == 201
    response = client.post("/api/vision/tryon/jobs", json=body, headers=ALICE)
    assert response.status_code == 402
    detail = response.json()["detail"]
    assert detail["code"] == "limit_reached" and detail["metric"] == "tryons"
    assert len(host.created) == 3

    make_pro("alice")
    assert client.post("/api/vision/tryon/jobs", json=body, headers=ALICE).status_code == 201
    status = client.get("/api/vision/tryon/status", headers=ALICE).json()
    assert status["usage"]["plan"] == "pro" and status["usage"]["limit"] is None


# ---------------------------------------------------------------------------
# Selfie logging
# ---------------------------------------------------------------------------

def analyze(client, headers=ALICE, data=None, image_url=None):
    params = {"image_url": image_url} if image_url else None
    return client.post("/api/vision/selfie/analyze", content=data if data is not None else png_bytes(),
                       headers={**headers, "Content-Type": "image/png"}, params=params)


def test_analyze_matches_by_region(client, seeded_wardrobe, monkeypatch):
    # Each crop gets its own embedding: the upper body looks like the navy sweater (axis 2),
    # the lower like the jeans (3), the whole like the dress weakly, the feet like the boots (9)
    region_vectors = iter([unit_vector(2), unit_vector(3), [0.3 if i in (7, 2) else 0.0 for i in range(512)],
                           unit_vector(9)])
    monkeypatch.setattr(sys.modules["app.util"], "get_clip_embedding", lambda image: next(region_vectors))

    url = f"{SUPABASE_URL}/storage/v1/object/public/images/selfies/a.png"
    response = analyze(client, image_url=url)
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["status"] == "pending" and data["image_url"] == url
    regions = {region["region"]: region for region in data["regions"]}
    assert set(regions) == {"upper", "lower", "full", "shoes"}

    upper = regions["upper"]["candidates"]
    assert upper[0]["name"] == "Navy sweater" and upper[0]["confidence"] == 1.0
    assert len(upper) == 3 and all(c["confidence"] == 0.0 for c in upper[1:])
    # Only tops and layers are offered for the upper body
    assert {c["category"] for c in upper} <= {"17", "4", "15", "1", "10"}
    assert regions["lower"]["candidates"][0]["name"] == "Dark jeans"
    assert [c["name"] for c in regions["full"]["candidates"]] == ["Black dress"]
    assert regions["shoes"]["candidates"][0]["name"] == "Brown boots"

    # Sweater + jeans + boots are confident; the dress (similarity 0.707) is less sure than the separates
    assert data["suggested_item_ids"] == ids(seeded_wardrobe, "Navy sweater", "Dark jeans", "Brown boots")


def test_analyze_prefers_a_confident_dress(client, seeded_wardrobe, monkeypatch):
    vectors = iter([[0.6 if i in (0, 7) else 0.0 for i in range(512)], [0.0] * 511 + [1.0], unit_vector(7),
                    [0.0] * 511 + [1.0]])
    monkeypatch.setattr(sys.modules["app.util"], "get_clip_embedding", lambda image: next(vectors))
    data = analyze(client).json()
    assert data["suggested_item_ids"] == ids(seeded_wardrobe, "Black dress")


def test_analyze_ignores_sold_items_unembedded_items_and_other_users(client, seeded_wardrobe, add_item):
    tee = ids(seeded_wardrobe, "White tee")[0]
    with engine.begin() as connection:
        connection.execute(text("UPDATE clothing_items SET resale_status = 'sold' WHERE id = :id"), {"id": tee})
    add_item("alice", category="17", embedding=None, name="No photo tee")
    add_item("bob", category="17", embedding=unit_vector(0), name="Bob tee")
    # The stub embedding is axis 0, which is the sold tee
    upper = {r["region"]: r for r in analyze(client).json()["regions"]}["upper"]["candidates"]
    names = [c["name"] for c in upper]
    assert "White tee" not in names and "No photo tee" not in names and "Bob tee" not in names


def test_analyze_rejects_bad_input(client, seeded_wardrobe):
    assert analyze(client, data=b"").status_code == 400
    assert analyze(client, data=b"not an image").status_code == 422
    assert analyze(client, data=png_bytes(size=(10, 10))).status_code == 422
    assert analyze(client, image_url="https://evil.test/a.png").status_code == 400


def test_analyze_with_empty_wardrobe(client):
    data = analyze(client, headers=BOB).json()
    assert all(region["candidates"] == [] for region in data["regions"])
    assert data["suggested_item_ids"] == []


def test_confirm_logs_wear_and_undo(client, seeded_wardrobe, last_worn):
    log = analyze(client).json()
    outfit = ids(seeded_wardrobe, "Blue oxford shirt", "Stone chinos")
    response = client.post(f"/api/vision/selfie/logs/{log['id']}/confirm", json={"item_ids": outfit}, headers=ALICE)
    assert response.status_code == 200, response.text
    confirmed = response.json()
    assert confirmed["status"] == "confirmed"
    assert confirmed["outfit_key"]
    assert confirmed["confirmed_item_ids"] == outfit
    assert [item["id"] for item in confirmed["confirmed_items"]] == outfit
    assert all(last_worn(item_id) is not None for item_id in outfit)

    history = client.get("/api/wardrobe/history", headers=ALICE).json()
    assert history["results"][0]["outfit_key"] == confirmed["outfit_key"]

    # Can't log the same selfie twice
    again = client.post(f"/api/vision/selfie/logs/{log['id']}/confirm", json={"item_ids": outfit}, headers=ALICE)
    assert again.status_code == 409
    assert client.post(f"/api/vision/selfie/logs/{log['id']}/discard", headers=ALICE).status_code == 409

    undone = client.post(f"/api/vision/selfie/logs/{log['id']}/undo", headers=ALICE).json()
    assert undone["status"] == "pending" and undone["outfit_key"] is None
    assert all(last_worn(item_id) is None for item_id in outfit)
    assert client.get("/api/wardrobe/history", headers=ALICE).json()["results"] == []
    assert client.post(f"/api/vision/selfie/logs/{log['id']}/undo", headers=ALICE).status_code == 409


def test_confirm_with_past_date(client, seeded_wardrobe, last_worn):
    log = analyze(client).json()
    item = ids(seeded_wardrobe, "White tee")
    response = client.post(f"/api/vision/selfie/logs/{log['id']}/confirm",
                           json={"item_ids": item, "worn_at": "2026-01-05T09:00:00Z"}, headers=ALICE)
    assert response.status_code == 200
    assert last_worn(item[0]).isoformat().startswith("2026-01-05")
    future = analyze(client).json()
    response = client.post(f"/api/vision/selfie/logs/{future['id']}/confirm",
                           json={"item_ids": item, "worn_at": "2999-01-01T00:00:00Z"}, headers=ALICE)
    assert response.status_code == 400


def test_confirm_checks_ownership(client, seeded_wardrobe, add_item):
    log = analyze(client).json()
    bob_item = add_item("bob", category="17")
    response = client.post(f"/api/vision/selfie/logs/{log['id']}/confirm", json={"item_ids": [bob_item]}, headers=ALICE)
    assert response.status_code == 404
    assert client.get(f"/api/vision/selfie/logs/{log['id']}", headers=ALICE).json()["status"] == "pending"
    response = client.post(f"/api/vision/selfie/logs/{log['id']}/confirm",
                           json={"item_ids": ids(seeded_wardrobe, "White tee")}, headers=BOB)
    assert response.status_code == 404
    assert client.get(f"/api/vision/selfie/logs/{log['id']}", headers=BOB).status_code == 404
    assert client.post(f"/api/vision/selfie/logs/{log['id']}/confirm", json={"item_ids": []},
                       headers=ALICE).status_code == 422


def test_list_and_discard(client, seeded_wardrobe):
    first = analyze(client).json()
    second = analyze(client).json()
    assert [log["id"] for log in client.get("/api/vision/selfie/logs", headers=ALICE).json()["results"]] == [
        second["id"], first["id"]]
    assert client.post(f"/api/vision/selfie/logs/{first['id']}/discard", headers=BOB).status_code == 404
    assert client.post(f"/api/vision/selfie/logs/{first['id']}/discard", headers=ALICE).status_code == 200
    assert [log["id"] for log in client.get("/api/vision/selfie/logs", headers=ALICE).json()["results"]] == [second["id"]]
    assert client.get("/api/vision/selfie/logs", headers=BOB).json()["results"] == []


def test_analyze_is_rate_limited(client, seeded_wardrobe):
    from app.routes.vision_routes import SELFIES_PER_MINUTE

    for _ in range(SELFIES_PER_MINUTE):
        assert analyze(client).status_code == 201
    assert analyze(client).status_code == 429
