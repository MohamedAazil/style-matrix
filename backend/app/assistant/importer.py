"""Order import: turns order-confirmation emails and screenshots into wardrobe items.

Extraction goes through the provider-agnostic LLM adapter. The mock provider
answers with `extract_with_rules`, a regex reader for typical order emails, so
pasting an email works without any keys. Screenshots need a live model; in demo
mode a screenshot returns clearly marked sample items instead.
"""
import base64
import binascii
import json
import logging
import re
import secrets
from io import BytesIO
from urllib.parse import quote

from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError
from sqlalchemy.orm import Session

from app import util
from app.assistant.catalog import CATEGORY_NAMES, category_from_label, category_name, guess_category, guess_color, slot_of
from app.config import get_settings
from app.models import ClothingItem, ImportBatch, ImportCandidate, Notification, User, UserSettings
from app.providers import llm

logger = logging.getLogger(__name__)

TASK = "import_extract"
MAX_TEXT_CHARS = 20000
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_CANDIDATES = 30
MAX_NAME_CHARS = 120
IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif"}
FETCH_TIMEOUT_SECONDS = 8
FORWARD_LOCAL_PART = "orders"
PLACEHOLDER_IMAGE = "https://placehold.co/600x600/f1f5f9/475569/png?text={text}"

# --- Rules extraction -------------------------------------------------------

_CURRENCY_SYMBOLS = {"$": "USD", "£": "GBP", "€": "EUR", "₹": "INR", "RS": "INR", "RS.": "INR"}
_PRICE = re.compile(
    r"(?P<cur>[$£€₹]|\b(?:USD|GBP|EUR|INR|CAD|AUD)\b|\bRs\.?)\s?(?P<amt>\d[\d,]*(?:\.\d{1,2})?)"
    r"|(?P<amt2>\d[\d,]*[.,]\d{2})\s?(?P<cur2>\b(?:USD|GBP|EUR|INR|CAD|AUD)\b|€)",
    re.IGNORECASE,
)
_SKIP_LINE = re.compile(
    r"\b(sub-?total|total|tax|vat|gst|shipping|delivery|postage|discount|promo|coupon|gift ?card|savings|"
    r"you saved|payment|refund|balance|estimated|order (?:number|no|#)|invoice|points|reward|credit)\b",
    re.IGNORECASE,
)
_ATTRIBUTE_LINE = re.compile(r"^\s*(colou?r|size|qty|quantity|brand|sku|style|item ?#|art\.? ?no|price)\b\s*[:#]", re.IGNORECASE)
_COLOR_FIELD = re.compile(r"\bcolou?r\s*[:\-]\s*([A-Za-z][A-Za-z \-/]{1,30})", re.IGNORECASE)
_BRAND_FIELD = re.compile(r"\bbrand\s*[:\-]\s*([A-Za-z0-9][\w&'.\- ]{1,30})", re.IGNORECASE)
_IMAGE_URL = re.compile(r"https://[^\s\"'<>]+?\.(?:jpe?g|png|webp|gif)(?:\?[^\s\"'<>]*)?", re.IGNORECASE)
_NAME_NOISE = [
    re.compile(r"\b(?:qty|quantity)\s*[:x]?\s*\d+\b", re.IGNORECASE),
    re.compile(r"\bsize\s*[:\-]?\s*[\w./]+", re.IGNORECASE),
    re.compile(r"\bcolou?r\s*[:\-]\s*[A-Za-z \-/]+", re.IGNORECASE),
    re.compile(r"\b(?:item|product|price|each|unit price)\s*[:\-]", re.IGNORECASE),
    re.compile(r"^\s*\d+\s*[x×]\s+", re.IGNORECASE),
    re.compile(r"\s[x×]\s*\d+\b", re.IGNORECASE),
    re.compile(r"https?://\S+"),
]
_KNOWN_STORES = [
    "Zara", "H&M", "Uniqlo", "ASOS", "Nike", "Adidas", "Gap", "Levi's", "Mango", "Nordstrom", "Myntra", "Shein",
    "J.Crew", "Everlane", "COS", "Madewell", "Abercrombie & Fitch", "Urban Outfitters", "Banana Republic",
    "Old Navy", "Lululemon", "Massimo Dutti", "Marks & Spencer", "Primark", "Ajio", "Amazon", "Patagonia",
    "Reformation", "Aritzia", "Arket", "Net-a-Porter", "Farfetch", "Zalando", "Target", "Macy's",
]
_STORE_PHRASE = re.compile(
    r"(?:thank(?:s| you) for (?:shopping|your order|your purchase|ordering) (?:at|with|from)|your order (?:from|at|with)|order from)"
    r"\s+([A-Z0-9][\w&'.\-]*(?: [A-Z0-9&][\w&'.\-]*){0,3})",
    re.IGNORECASE,
)
_FROM_HEADER = re.compile(r"^from:\s*(?:\"?([^<\"\n]+?)\"?\s*<)?[^@\s<]+@(?:[\w\-]+\.)*?([\w\-]+)\.[a-z]{2,}", re.IGNORECASE | re.MULTILINE)


def _parse_amount(raw: str) -> float | None:
    value = raw.strip()
    if re.fullmatch(r"\d+,\d{2}", value):
        value = value.replace(",", ".")
    else:
        value = value.replace(",", "")
    try:
        amount = float(value)
    except ValueError:
        return None
    return amount if 0 <= amount < 100000 else None


def _currency(raw: str | None) -> str | None:
    if not raw:
        return None
    key = raw.strip().upper()
    return _CURRENCY_SYMBOLS.get(key, key if re.fullmatch(r"[A-Z]{3}", key) else None)


def _clean_name(text: str) -> str:
    name = text
    for pattern in _NAME_NOISE:
        name = pattern.sub(" ", name)
    name = _PRICE.sub(" ", name)
    name = re.sub(r"[|•·\t]+", " ", name)
    name = re.sub(r"\s{2,}", " ", name).strip(" -–—:,;*#")
    return name[:MAX_NAME_CHARS].strip()


def _has_letters(text: str, minimum: int = 3) -> bool:
    return len(re.findall(r"[A-Za-z]", text)) >= minimum


def detect_store(text: str) -> str | None:
    match = _STORE_PHRASE.search(text)
    if match:
        return match.group(1).strip(" .!,")[:40]
    lowered = text.lower()
    for store in _KNOWN_STORES:
        if re.search(rf"(?<![\w]){re.escape(store.lower())}(?![\w])", lowered):
            return store
    header = _FROM_HEADER.search(text)
    if header:
        name = (header.group(1) or "").strip()
        if name and _has_letters(name, 2):
            return name[:40]
        domain = header.group(2)
        if domain and domain.lower() not in {"gmail", "outlook", "yahoo", "hotmail", "mail", "email", "orders", "noreply"}:
            return domain.title()
    return None


def extract_with_rules(text: str) -> dict:
    """Items found in an order email: {"store", "items": [{name, category, color, brand, price, currency, image_url}]}."""
    text = (text or "")[:MAX_TEXT_CHARS]
    lines = [line.strip() for line in text.splitlines()]
    store = detect_store(text)
    items: list[dict] = []
    seen = set()
    used_urls: set[str] = set()

    for index, line in enumerate(lines):
        price_match = _PRICE.search(line)
        if not price_match or _SKIP_LINE.search(line):
            continue
        context_start = max(0, index - 4)

        name = _clean_name(line)
        name_index = index
        if not _has_letters(name):
            name = ""
            for back in range(index - 1, context_start - 1, -1):
                candidate = lines[back]
                if not candidate:
                    continue
                if _PRICE.search(candidate) or _SKIP_LINE.search(candidate):
                    break
                if _ATTRIBUTE_LINE.search(candidate):
                    continue
                cleaned = _clean_name(candidate)
                if _has_letters(cleaned):
                    name, name_index = cleaned, back
                    break
        if not name:
            continue

        window = lines[name_index:index + 2]
        color = None
        brand = None
        for context_line in window:
            color_match = _COLOR_FIELD.search(context_line)
            if color_match and not color:
                color = color_match.group(1).strip().lower()
            brand_match = _BRAND_FIELD.search(context_line)
            if brand_match and not brand:
                brand = brand_match.group(1).strip()
        color = color or guess_color(name)

        image_url = None
        positions = list(range(name_index, index + 1))
        if index + 1 < len(lines) and not _PRICE.search(lines[index + 1]):
            positions.append(index + 1)
        for position in positions:
            url_match = _IMAGE_URL.search(lines[position])
            if url_match and url_match.group(0) not in used_urls:
                image_url = url_match.group(0)
                used_urls.add(image_url)
                break

        amount = _parse_amount(price_match.group("amt") or price_match.group("amt2") or "")
        currency = _currency(price_match.group("cur") or price_match.group("cur2"))
        key = (name.lower(), amount)
        if key in seen:
            continue
        seen.add(key)
        category = guess_category(name)
        items.append({
            "name": name,
            "category": CATEGORY_NAMES[category] if category is not None else None,
            "color": color,
            "brand": brand,
            "price": amount,
            "currency": currency,
            "image_url": image_url,
        })
        if len(items) >= MAX_CANDIDATES:
            break
    return {"store": store, "items": items}


DEMO_SCREENSHOT_ITEMS = {
    "store": "Demo Store",
    "demo": True,
    "items": [
        {"name": "Relaxed linen shirt", "category": "Button-Down", "color": "white", "price": 49.9, "currency": "USD"},
        {"name": "Straight-leg jeans", "category": "Jeans", "color": "indigo", "price": 69.0, "currency": "USD"},
        {"name": "Leather loafers", "category": "Shoes", "color": "brown", "price": 120.0, "currency": "USD"},
    ],
}


def _has_image(messages: list[dict]) -> bool:
    for message in messages:
        content = message.get("content")
        if isinstance(content, list) and any(part.get("type", "").startswith("image") for part in content):
            return True
    return False


def mock_extract(request: llm.MockRequest) -> str:
    text = request.last_user_text()
    email = text.split("ORDER TEXT:", 1)[1] if "ORDER TEXT:" in text else ""
    found = extract_with_rules(email)
    if not found["items"] and _has_image(request.messages):
        return json.dumps(DEMO_SCREENSHOT_ITEMS)
    return json.dumps(found)


llm.register_mock_handler(TASK, mock_extract)

EXTRACT_SYSTEM = (
    "You read order confirmations from clothing stores and list the clothes that were bought. "
    "Answer with JSON only, no prose, in this shape: "
    '{"store": string or null, "items": [{"name": string, "category": string or null, "color": string or null, '
    '"brand": string or null, "price": number or null, "currency": 3-letter code or null, "image_url": string or null}]}. '
    "Skip shipping, taxes, discounts, totals, gift cards and anything that is not clothing, shoes or an accessory. "
    "Use the product name as written. category must be one of: " + ", ".join(CATEGORY_NAMES) + ". "
    "Only give an image_url that appears in the text."
)


def _normalize(data, fallback_store: str | None) -> tuple[str | None, list[dict], bool]:
    if isinstance(data, list):
        data = {"items": data}
    if not isinstance(data, dict):
        return fallback_store, [], False
    store = data.get("store") if isinstance(data.get("store"), str) else None
    store = (store or fallback_store or None)
    store = store.strip()[:60] if store else None
    items = []
    for raw in data.get("items") or []:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip()[:MAX_NAME_CHARS]
        if not name:
            continue
        category = category_from_label(raw.get("category"))
        if category is None:
            category = guess_category(name)
        price = raw.get("price")
        try:
            price = round(float(price), 2) if price is not None and price != "" else None
        except (TypeError, ValueError):
            price = _parse_amount(str(price)) if isinstance(price, str) else None
        if price is not None and not 0 <= price < 100000:
            price = None
        currency = _currency(str(raw["currency"])) if raw.get("currency") else None
        image_url = raw.get("image_url")
        image_url = image_url if isinstance(image_url, str) and re.match(r"^https://", image_url) and len(image_url) < 1000 else None
        color = str(raw.get("color")).strip().lower()[:40] if raw.get("color") else guess_color(name)
        brand = str(raw.get("brand")).strip()[:60] if raw.get("brand") else None
        items.append({
            "name": name, "category": category, "color": color, "brand": brand,
            "price": price, "currency": currency, "image_url": image_url,
        })
        if len(items) >= MAX_CANDIDATES:
            break
    return store, items, bool(data.get("demo"))


def extract(text: str | None = None, image: tuple[str, str] | None = None) -> dict:
    """Runs extraction. image is (media_type, base64 data). Returns
    {"store", "items", "extracted_by": "llm"|"rules", "demo": bool}."""
    text = (text or "").strip()[:MAX_TEXT_CHARS]
    parts = [{"type": "text", "text": "Extract the purchased clothing items.\n\nORDER TEXT:\n" + text}]
    if image:
        parts.append({"type": "image_base64", "media_type": image[0], "data": image[1]})
    data, result = llm.chat_json([{"role": "user", "content": parts}], system=EXTRACT_SYSTEM, task=TASK,
                                 fallback_to_mock=True)
    store, items, demo = _normalize(data, detect_store(text) if text else None)
    if result.provider != "mock" and not items and text:
        # A live model that found nothing still gets a second opinion from the rules
        store, items, _ = _normalize(extract_with_rules(text), store)
        return {"store": store, "items": items, "extracted_by": "rules", "demo": False}
    return {"store": store, "items": items, "extracted_by": "llm" if result.provider != "mock" else "rules", "demo": demo}


def decode_image(data: str, media_type: str | None) -> tuple[str, str]:
    """Validates a base64 image (plain or data: URL). Returns (media_type, base64)."""
    if data.startswith("data:"):
        header, _, data = data.partition(",")
        media_type = header[5:].split(";")[0] or media_type
    media_type = (media_type or "").lower()
    if media_type == "image/jpg":
        media_type = "image/jpeg"
    if media_type not in IMAGE_TYPES:
        raise HTTPException(status_code=400, detail="Upload a PNG, JPEG, WebP or GIF screenshot")
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=400, detail="The screenshot could not be read")
    if not raw:
        raise HTTPException(status_code=400, detail="The screenshot is empty")
    if len(raw) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="The screenshot is too large (8 MB max)")
    try:
        Image.open(BytesIO(raw)).verify()
    except (UnidentifiedImageError, OSError):
        raise HTTPException(status_code=400, detail="The screenshot is not a readable image")
    return media_type, base64.b64encode(raw).decode()


# --- Batches ----------------------------------------------------------------

def create_batch(db: Session, user: User, source: str, extracted: dict, raw_text: str | None = None) -> ImportBatch:
    batch = ImportBatch(
        user_id=user.id, source=source, raw_text=(raw_text or None) and raw_text[:MAX_TEXT_CHARS],
        store=extracted.get("store"), status="review", extracted_by=extracted.get("extracted_by"),
    )
    for item in extracted.get("items") or []:
        batch.candidates.append(ImportCandidate(
            name=item["name"], category=item.get("category"), color=item.get("color"), brand=item.get("brand"),
            price=item.get("price"), currency=item.get("currency"), store=extracted.get("store"),
            image_url=item.get("image_url"), selected=item.get("category") is not None,
        ))
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return batch


def candidate_shape(candidate: ImportCandidate) -> dict:
    return {
        "id": candidate.id,
        "name": candidate.name,
        "category": candidate.category,
        "category_name": category_name(candidate.category) if candidate.category is not None else None,
        "slot": slot_of(candidate.category) if candidate.category is not None else None,
        "color": candidate.color,
        "brand": candidate.brand,
        "price": candidate.price,
        "currency": candidate.currency,
        "store": candidate.store,
        "image_url": candidate.image_url,
        "selected": candidate.selected,
        "created_item_id": candidate.created_item_id,
    }


def batch_shape(batch: ImportBatch, demo: bool = False) -> dict:
    return {
        "id": batch.id,
        "source": batch.source,
        "store": batch.store,
        "status": batch.status,
        "extracted_by": batch.extracted_by,
        "created_at": batch.created_at,
        "demo": demo,
        "candidates": [candidate_shape(candidate) for candidate in batch.candidates],
        "selected_count": sum(1 for candidate in batch.candidates if candidate.selected),
    }


# --- Images -----------------------------------------------------------------

def fetch_image(url: str) -> Image.Image | None:
    """Downloads a product photo from a store's public server. None when it is unsafe or unreadable.
    Uses the shared safe fetcher: https only, public addresses only with the connection pinned
    to the checked address, every redirect re-validated, a size cap and a total deadline."""
    from app.moat import safe_fetch

    try:
        data = safe_fetch.fetch_image_bytes(url, max_bytes=MAX_IMAGE_BYTES, use_allow_list=False,
                                            deadline=safe_fetch._clock() + FETCH_TIMEOUT_SECONDS)
    except (safe_fetch.UnsafeUrl, safe_fetch.FetchFailed):
        return None
    try:
        image = Image.open(BytesIO(data))
        image.load()
        return image
    except (UnidentifiedImageError, OSError):
        return None


def _flatten(image: Image.Image) -> Image.Image:
    rgba = image.convert("RGBA")
    background = Image.new("RGBA", rgba.size, "white")
    return Image.alpha_composite(background, rgba).convert("RGB")


def embedding_for(url: str):
    image = fetch_image(url)
    if image is None:
        return None
    try:
        embedding = util.get_clip_embedding(_flatten(image))
    except Exception:  # a model failure should not block the import
        logger.exception("Embedding failed for an imported item")
        return None
    return embedding.tolist() if hasattr(embedding, "tolist") else list(embedding)


def placeholder_image(name: str) -> str:
    return PLACEHOLDER_IMAGE.format(text=quote(name[:40]))


def confirm_batch(db: Session, user: User, batch: ImportBatch) -> dict:
    selected = [candidate for candidate in batch.candidates if candidate.selected and candidate.created_item_id is None]
    if not selected:
        raise HTTPException(status_code=400, detail="Select at least one item to add")
    for candidate in selected:
        if candidate.category is None:
            candidate.category = guess_category(candidate.name)
        if candidate.category is None:
            raise HTTPException(status_code=400, detail=f"Choose a category for {candidate.name}")

    created = []
    matched = 0
    for candidate in selected:
        embedding = embedding_for(candidate.image_url) if candidate.image_url else None
        if embedding is not None:
            matched += 1
        item = ClothingItem(
            user_id=user.id,
            name=candidate.name,
            category=str(candidate.category),
            color=candidate.color,
            brand=candidate.brand,
            price=candidate.price,
            image_url=candidate.image_url or placeholder_image(candidate.name),
            embedding=embedding,
            source="import",
            purchased_at=batch.created_at,
        )
        db.add(item)
        db.flush()
        candidate.created_item_id = item.id
        created.append(item)
    batch.status = "confirmed"
    db.commit()
    return {
        "batch": batch_shape(batch),
        "created": len(created),
        "with_embedding": matched,
        "items": [
            {"id": item.id, "name": item.name, "category": item.category, "url": item.image_url,
             "has_embedding": item.embedding is not None}
            for item in created
        ],
    }


# --- Forwarding address (demo) ----------------------------------------------

_FORWARD_TOKEN = re.compile(rf"{FORWARD_LOCAL_PART}\+([a-f0-9]{{32}})@", re.IGNORECASE)


def get_settings_row(db: Session, user: User) -> UserSettings:
    row = db.query(UserSettings).filter(UserSettings.user_id == user.id).first()
    if row is None:
        row = UserSettings(user_id=user.id)
        db.add(row)
        db.flush()
    return row


def forwarding_address(db: Session, user: User, rotate: bool = False) -> dict:
    row = get_settings_row(db, user)
    if rotate or not row.import_email_token:
        row.import_email_token = secrets.token_hex(16)
    db.commit()
    domain = get_settings().import_email_domain
    return {"address": f"{FORWARD_LOCAL_PART}+{row.import_email_token}@{domain}", "mode": "demo"}


def user_for_address(db: Session, address: str) -> User | None:
    match = _FORWARD_TOKEN.search(address or "")
    if not match:
        return None
    row = db.query(UserSettings).filter(UserSettings.import_email_token == match.group(1).lower()).first()
    return row.user if row else None


def notify_batch(db: Session, user: User, batch: ImportBatch):
    count = len(batch.candidates)
    db.add(Notification(
        user_id=user.id,
        kind="order_import",
        title="An order is ready to review",
        body=f"Found {count} item{'s' if count != 1 else ''}" + (f" from {batch.store}" if batch.store else "") + ".",
        data={"url": f"/import?batch={batch.id}"},
        channel="in_app",
    ))
    db.commit()


DEMO_FORWARD_EMAIL = """From: Northwind Apparel <orders@northwind-apparel.example>
Subject: Your Northwind Apparel order #NW-20481 is confirmed

Thanks for shopping with Northwind Apparel!

Organic cotton crew tee
Colour: Sage
Size: M  Qty: 1
$24.00

Slim fit chinos
Colour: Navy
Size: 32  Qty: 1
$58.00

Suede chelsea boots
Colour: Tan
$135.00

Subtotal: $217.00
Shipping: $0.00
Total: $217.00
"""
