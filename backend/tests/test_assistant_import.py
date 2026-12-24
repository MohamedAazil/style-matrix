"""Order import: extraction (rules and live), review, confirm, screenshots, forwarding and limits."""
import base64
import json
import sys
import types
from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import text

from app import entitlements
from app.assistant import importer
from app.crud import get_user
from app.database import engine
from app.models import ClothingItem, ImportBatch, Notification
from conftest import as_user

ALICE = as_user("alice")

ORDER_EMAIL = """From: Northwind <orders@northwind.example>
Thanks for shopping with Northwind!

Organic cotton crew tee
Colour: Sage
Size: M  Qty: 1
$24.00

Item: Relaxed Jeans
Color: Indigo
Price: $59.00
https://cdn.northwind.example/p/jeans.jpg

Gift card  $10.00
Mystery gadget  $5.00
Subtotal: $98.00
Shipping: $0.00
Total: $98.00
"""


def png_bytes(color="red"):
    buffer = BytesIO()
    Image.new("RGB", (8, 8), color).save(buffer, format="PNG")
    return buffer.getvalue()


def png_base64(color="red"):
    buffer = BytesIO()
    Image.new("RGB", (8, 8), color).save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode()


def import_email(client, body=ORDER_EMAIL, headers=ALICE):
    return client.post("/api/assistant/imports/text", json={"text": body}, headers=headers)


def test_rules_read_a_typical_order_email():
    found = importer.extract_with_rules(ORDER_EMAIL)
    assert found["store"] == "Northwind"
    names = [item["name"] for item in found["items"]]
    assert names == ["Organic cotton crew tee", "Relaxed Jeans", "Mystery gadget"]
    tee, jeans, gadget = found["items"]
    assert tee == {"name": "Organic cotton crew tee", "category": "Tee", "color": "sage", "brand": None,
                   "price": 24.0, "currency": "USD", "image_url": None}
    assert jeans["image_url"] == "https://cdn.northwind.example/p/jeans.jpg" and jeans["color"] == "indigo"
    assert gadget["category"] is None


def test_rules_handle_inline_lines_and_currencies():
    found = importer.extract_with_rules(
        "Thank you for your order from Zara.\n2 x Linen Blend Shirt - White | Size M | €39,95\nWomen's Leather Belt  GBP 25\n"
    )
    assert found["store"] == "Zara"
    assert [(i["name"], i["price"], i["currency"], i["category"]) for i in found["items"]] == [
        ("Linen Blend Shirt - White", 39.95, "EUR", "Top"),
        ("Women's Leather Belt", 25.0, "GBP", "Accessory"),
    ]


def test_import_text_creates_review_batch(client):
    response = import_email(client)
    assert response.status_code == 201
    batch = response.json()
    assert batch["status"] == "review" and batch["source"] == "email_text"
    assert batch["extracted_by"] == "rules" and batch["store"] == "Northwind"
    tee, jeans, gadget = batch["candidates"]
    assert tee["category"] == 17 and tee["category_name"] == "Tee" and tee["slot"] == "top" and tee["selected"]
    # Things that don't look like clothes start unticked
    assert gadget["category"] is None and gadget["selected"] is False
    assert batch["selected_count"] == 2


def test_confirm_creates_items(client, monkeypatch):
    fetched = []

    def fake_fetch(url):
        fetched.append(url)
        return Image.new("RGBA", (8, 8), (0, 0, 0, 0))

    monkeypatch.setattr(importer, "fetch_image", fake_fetch)
    batch = import_email(client).json()
    tee, jeans, gadget = batch["candidates"]
    response = client.post(f"/api/assistant/imports/{batch['id']}/confirm", json={"candidates": [
        {"id": tee["id"], "name": "Sage crew tee", "price": 22.5},
        {"id": gadget["id"], "selected": False},
    ]}, headers=ALICE)
    assert response.status_code == 200
    result = response.json()
    assert result["created"] == 2 and result["with_embedding"] == 1
    assert result["batch"]["status"] == "confirmed"
    assert fetched == ["https://cdn.northwind.example/p/jeans.jpg"]

    with engine.connect() as connection:
        rows = connection.execute(text(
            "SELECT name, category, color, price, source, image_url, embedding IS NOT NULL AS has_embedding, purchased_at "
            "FROM clothing_items ORDER BY id")).mappings().all()
    assert rows[0]["name"] == "Sage crew tee" and rows[0]["category"] == "17" and rows[0]["price"] == 22.5
    assert rows[0]["source"] == "import" and rows[0]["color"] == "sage" and not rows[0]["has_embedding"]
    assert rows[0]["image_url"].startswith("https://placehold.co/") and rows[0]["purchased_at"] is not None
    assert rows[1]["name"] == "Relaxed Jeans" and rows[1]["category"] == "25" and rows[1]["has_embedding"]
    assert rows[1]["image_url"] == "https://cdn.northwind.example/p/jeans.jpg"

    # The new pieces show up in the wardrobe
    listed = client.get("/api/wardrobe/items", headers=ALICE).json()
    assert listed["total"] == 2
    detail = client.get(f"/api/assistant/imports/{batch['id']}", headers=ALICE).json()
    assert all(c["created_item_id"] for c in detail["candidates"] if c["selected"])

    # A handled batch can't be confirmed or edited again
    assert client.post(f"/api/assistant/imports/{batch['id']}/confirm", headers=ALICE).status_code == 409
    assert client.patch(f"/api/assistant/imports/{batch['id']}/candidates/{tee['id']}", json={"name": "x"}, headers=ALICE).status_code == 409


def test_failed_image_download_still_imports(client, monkeypatch):
    monkeypatch.setattr(importer, "fetch_image", lambda url: None)
    batch = import_email(client).json()
    result = client.post(f"/api/assistant/imports/{batch['id']}/confirm", headers=ALICE).json()
    assert result["created"] == 2 and result["with_embedding"] == 0


def test_confirm_needs_a_category_and_a_selection(client):
    batch = import_email(client).json()
    tee, jeans, gadget = batch["candidates"]
    edits = [{"id": tee["id"], "selected": False}, {"id": jeans["id"], "selected": False}, {"id": gadget["id"], "selected": True}]
    response = client.post(f"/api/assistant/imports/{batch['id']}/confirm", json={"candidates": edits}, headers=ALICE)
    assert response.status_code == 400 and "category" in response.json()["detail"]

    edits[2]["selected"] = False
    response = client.post(f"/api/assistant/imports/{batch['id']}/confirm", json={"candidates": edits}, headers=ALICE)
    assert response.status_code == 400
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM clothing_items")).scalar_one() == 0

    bad = client.post(f"/api/assistant/imports/{batch['id']}/confirm", json={"candidates": [{"id": tee["id"], "category": 99}]}, headers=ALICE)
    assert bad.status_code == 422


def test_edit_add_and_remove_candidates(client):
    batch = import_email(client).json()
    batch_id = batch["id"]
    gadget = batch["candidates"][2]
    edited = client.patch(f"/api/assistant/imports/{batch_id}/candidates/{gadget['id']}",
                          json={"name": "Wool beanie", "category": 51, "selected": True, "currency": "usd"}, headers=ALICE)
    assert edited.status_code == 200
    assert edited.json()["category_name"] == "Accessory" and edited.json()["currency"] == "USD"

    added = client.post(f"/api/assistant/imports/{batch_id}/candidates", json={"name": "Silk scarf", "price": 30}, headers=ALICE)
    assert added.status_code == 201 and added.json()["category"] == 51 and added.json()["store"] == "Northwind"
    assert client.delete(f"/api/assistant/imports/{batch_id}/candidates/{added.json()['id']}", headers=ALICE).status_code == 200
    assert client.delete(f"/api/assistant/imports/{batch_id}/candidates/{added.json()['id']}", headers=ALICE).status_code == 404
    assert client.patch(f"/api/assistant/imports/{batch_id}/candidates/1", json={"image_url": "javascript:alert(1)"}, headers=ALICE).status_code == 422


def test_discard_and_list(client):
    first = import_email(client).json()
    second = import_email(client).json()
    assert client.post(f"/api/assistant/imports/{first['id']}/discard", headers=ALICE).json()["status"] == "discarded"
    listing = client.get("/api/assistant/imports", headers=ALICE).json()["results"]
    assert [b["id"] for b in listing] == [second["id"], first["id"]]
    pending = client.get("/api/assistant/imports?status=review", headers=ALICE).json()["results"]
    assert [b["id"] for b in pending] == [second["id"]]


def test_batches_are_private(client):
    batch = import_email(client).json()
    bob = as_user("bob")
    candidate = batch["candidates"][0]["id"]
    assert client.get(f"/api/assistant/imports/{batch['id']}", headers=bob).status_code == 404
    assert client.post(f"/api/assistant/imports/{batch['id']}/confirm", headers=bob).status_code == 404
    assert client.patch(f"/api/assistant/imports/{batch['id']}/candidates/{candidate}", json={"name": "x"}, headers=bob).status_code == 404
    assert client.post(f"/api/assistant/imports/{batch['id']}/discard", headers=bob).status_code == 404
    assert client.get("/api/assistant/imports", headers=bob).json()["results"] == []


def test_screenshot_in_demo_mode_gives_marked_samples(client):
    response = client.post("/api/assistant/imports/screenshot", json={"image": png_base64(), "media_type": "image/png"}, headers=ALICE)
    assert response.status_code == 201
    batch = response.json()
    assert batch["demo"] is True and batch["source"] == "screenshot"
    assert [c["name"] for c in batch["candidates"]] == ["Relaxed linen shirt", "Straight-leg jeans", "Leather loafers"]


def test_screenshot_with_text_uses_the_rules(client):
    data_url = "data:image/png;base64," + png_base64()
    batch = client.post("/api/assistant/imports/screenshot", json={"image": data_url, "text": "Navy chinos $40"}, headers=ALICE).json()
    assert batch["demo"] is False
    assert [c["name"] for c in batch["candidates"]] == ["Navy chinos"]


def test_screenshot_validation(client):
    post = lambda body: client.post("/api/assistant/imports/screenshot", json=body, headers=ALICE)
    assert post({"image": "not base64!!", "media_type": "image/png"}).status_code == 400
    assert post({"image": base64.b64encode(b"hello").decode(), "media_type": "image/png"}).status_code == 400
    assert post({"image": png_base64(), "media_type": "application/pdf"}).status_code == 400
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM import_batches")).scalar_one() == 0


def test_monthly_import_limit(client, db):
    user = get_user(db, "alice")
    entitlements.increment_usage(db, user, "imports", 10)
    response = import_email(client)
    assert response.status_code == 402
    assert response.json()["detail"]["metric"] == "imports"


def test_forwarding_address_and_inbound_email(client, db):
    address = client.get("/api/assistant/forwarding-address", headers=ALICE).json()
    assert address["mode"] == "demo"
    assert address["address"].startswith("orders+") and address["address"].endswith("@import.stylematrix.example")
    assert client.get("/api/assistant/forwarding-address", headers=ALICE).json() == address

    inbound = client.post("/api/public/assistant/inbound-email",
                          json={"to": f"Alice <{address['address']}>", "from": "orders@northwind.example", "subject": "Order", "text": ORDER_EMAIL})
    assert inbound.status_code == 202 and inbound.json() == {"status": "accepted"}
    batches = client.get("/api/assistant/imports", headers=ALICE).json()["results"]
    assert len(batches) == 1 and batches[0]["source"] == "forward" and len(batches[0]["candidates"]) == 3
    note = db.query(Notification).one()
    assert note.kind == "order_import" and note.data == {"url": f"/import?batch={batches[0]['id']}"}

    # Unknown and rotated addresses answer the same way but create nothing
    rotated = client.post("/api/assistant/forwarding-address/rotate", headers=ALICE).json()
    assert rotated["address"] != address["address"]
    again = client.post("/api/public/assistant/inbound-email", json={"to": address["address"], "text": ORDER_EMAIL})
    assert again.status_code == 202 and again.json() == {"status": "accepted"}
    junk = client.post("/api/public/assistant/inbound-email", json={"to": "orders+" + "0" * 32 + "@x.example", "text": "hi $5"})
    assert junk.status_code == 202
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM import_batches")).scalar_one() == 1


def test_inbound_email_is_rate_limited(client):
    body = {"to": "orders+" + "0" * 32 + "@x.example", "text": "hi"}
    codes = [client.post("/api/public/assistant/inbound-email", json=body).status_code for _ in range(21)]
    assert codes[:20] == [202] * 20 and codes[20] == 429


def test_demo_forward(client, db):
    response = client.post("/api/assistant/forwarding-address/demo", headers=ALICE)
    assert response.status_code == 201
    batch = response.json()
    assert batch["source"] == "forward" and batch["store"] == "Northwind Apparel"
    assert [c["name"] for c in batch["candidates"]] == ["Organic cotton crew tee", "Slim fit chinos", "Suede chelsea boots"]
    assert db.query(Notification).count() == 1


def test_feature_flag(client, monkeypatch):
    monkeypatch.setenv("FEATURE_ORDER_IMPORT", "false")
    assert import_email(client).status_code == 404
    assert client.post("/api/public/assistant/inbound-email", json={"to": "a@b.c", "text": "x"}).status_code == 404


def test_live_model_extraction(client, monkeypatch):
    captured = []
    module = types.ModuleType("openai")

    class OpenAIError(Exception):
        pass

    answer = {"store": "Acme", "items": [
        {"name": "Merino turtleneck", "category": "Turtleneck", "color": "Cream", "price": "89.50", "currency": "eur",
         "image_url": "ftp://bad"},
        {"name": "", "category": "Tee"},
        {"name": "Canvas tote", "category": "nonsense"},
    ]}

    class Completions:
        def create(self, **request):
            captured.append(request)
            message = types.SimpleNamespace(content="```json\n" + json.dumps(answer) + "\n```", tool_calls=None)
            return types.SimpleNamespace(choices=[types.SimpleNamespace(message=message, finish_reason="stop")])

    class OpenAI:
        def __init__(self, **options):
            self.chat = types.SimpleNamespace(completions=Completions())

    module.OpenAI = OpenAI
    module.OpenAIError = OpenAIError
    monkeypatch.setitem(sys.modules, "openai", module)
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_API_KEY", "secret")
    monkeypatch.setenv("LLM_MODEL", "configured-model")

    batch = client.post("/api/assistant/imports/screenshot", json={"image": png_base64(), "media_type": "image/png"}, headers=ALICE).json()
    assert batch["extracted_by"] == "llm" and batch["store"] == "Acme" and batch["demo"] is False
    turtleneck, tote = batch["candidates"]
    assert turtleneck["category"] == 19 and turtleneck["color"] == "cream" and turtleneck["price"] == 89.5
    assert turtleneck["currency"] == "EUR" and turtleneck["image_url"] is None
    assert tote["category"] == 51
    parts = captured[0]["messages"][1]["content"]
    assert parts[1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_fetch_image_refuses_private_and_odd_urls():
    assert importer.fetch_image("http://127.0.0.1/a.png") is None
    assert importer.fetch_image("http://localhost/a.png") is None
    assert importer.fetch_image("file:///etc/passwd") is None
    assert importer.fetch_image("https://user:pw@example.com/a.png") is None
    # Plain http is refused even for a public host
    assert importer.fetch_image("http://93.184.216.34/a.png") is None


def test_fetch_image_uses_pinned_safe_fetch(monkeypatch):
    from app.moat import safe_fetch

    calls = []

    def fake_fetch(url, **kwargs):
        calls.append((url, kwargs))
        return png_bytes() if "good" in url else (_ for _ in ()).throw(safe_fetch.UnsafeUrl("private"))

    monkeypatch.setattr(safe_fetch, "fetch_image_bytes", fake_fetch)
    assert importer.fetch_image("https://shop.example/good.png") is not None
    assert importer.fetch_image("https://rebind.example/a.png") is None
    url, kwargs = calls[0]
    assert kwargs["use_allow_list"] is False and kwargs["max_bytes"] == importer.MAX_IMAGE_BYTES
    assert "deadline" in kwargs


def test_candidate_image_url_must_be_https():
    from pydantic import ValidationError

    from app.routes.assistant_routes import CandidateIn

    with pytest.raises(ValidationError):
        CandidateIn(name="Tee", image_url="http://shop.example/a.png")
    assert CandidateIn(name="Tee", image_url="https://shop.example/a.png").image_url


def test_imported_items_without_photos_stay_out_of_suggestion_queries(client, db, monkeypatch):
    monkeypatch.setattr(importer, "fetch_image", lambda url: None)
    batch = import_email(client).json()
    client.post(f"/api/assistant/imports/{batch['id']}/confirm", headers=ALICE)
    assert db.query(ClothingItem).filter(ClothingItem.embedding.is_(None)).count() == 2
    assert db.query(ImportBatch).one().status == "confirmed"
