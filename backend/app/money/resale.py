"""Finding clothes worth reselling, pricing them, and writing the listing text.

An item is a resale candidate when it has never been worn (and was added more
than NEW_ITEM_GRACE_DAYS ago) or has not been worn for IDLE_DAYS. Suggested
prices depreciate from what was paid, or from a typical price for the slot.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import ClothingItem, ResaleListing, WearEvent
from app.outfit_rules import slot_for_category
from app.providers import llm
from app.providers.resale import PLATFORM_NAMES

IDLE_DAYS = 180
NEW_ITEM_GRACE_DAYS = 30
MIN_PRICE = 5.0

# Typical retail price when the purchase price is unknown
DEFAULT_RETAIL = {"top": 30.0, "bottom": 50.0, "outer": 110.0, "full": 70.0, "shoes": 80.0, "accessory": 35.0}
# Share of retail a used piece in good condition usually fetches
RETENTION = {"top": 0.30, "bottom": 0.35, "outer": 0.45, "full": 0.40, "shoes": 0.40, "accessory": 0.40}
# Never-worn pieces sell as "new without tags"
UNWORN_BONUS = 0.15
# Value lost per month of age, down to AGE_FLOOR of the slot's retention
MONTHLY_DECAY = 0.02
AGE_FLOOR = 0.5

LISTING_TASK = "resale_listing"
TITLE_MAX = 80
DESCRIPTION_MAX = 1500

CATEGORY_NAMES = [
    "Anorak", "Blazer", "Blouse", "Bomber", "Button-Down", "Cardigan", "Flannel", "Halter", "Henley", "Hoodie",
    "Jacket", "Jersey", "Parka", "Peacoat", "Poncho", "Sweater", "Tank", "Tee", "Top", "Turtleneck",
    "Capris", "Chinos", "Culottes", "Cutoffs", "Gauchos", "Jeans", "Jeggings", "Jodhpurs", "Joggers", "Leggings",
    "Sarong", "Shorts", "Skirt", "Sweatpants", "Sweatshorts", "Trunks", "Caftan", "Cape", "Coat", "Coverup",
    "Dress", "Jumpsuit", "Kaftan", "Kimono", "Nightdress", "Onesie", "Robe", "Romper", "Shirtdress", "Sundress",
    "Shoes", "Accessory",
]


def category_name(category) -> str:
    try:
        return CATEGORY_NAMES[int(category)]
    except (TypeError, ValueError, IndexError):
        return "Item"


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def wear_stats(db: Session, user_db_id: int) -> dict[int, tuple[int, datetime | None]]:
    """item id -> (times worn, last worn) from the wear history."""
    rows = db.query(WearEvent.item_id, func.count(WearEvent.id), func.max(WearEvent.worn_at)).filter(
        WearEvent.user_id == user_db_id).group_by(WearEvent.item_id).all()
    return {item_id: (count, _aware(last)) for item_id, count, last in rows}


def suggest_price(item: ClothingItem, worn: bool, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    slot = slot_for_category(item.category) or "top"
    retail = float(item.price) if item.price and item.price > 0 else DEFAULT_RETAIL[slot]
    bought = _aware(item.purchased_at) or _aware(item.created_at) or now
    months = max(0, (now - bought).days // 30)
    age_factor = max(AGE_FLOOR, 1 - MONTHLY_DECAY * months)
    retention = RETENTION[slot] + (0 if worn else UNWORN_BONUS)
    price = max(MIN_PRICE, round(retail * retention * age_factor * 2) / 2)
    return {
        "price": price,
        "retail": retail,
        "retail_known": bool(item.price and item.price > 0),
        "retention": round(retention, 2),
        "age_months": months,
        "age_factor": round(age_factor, 2),
    }


def item_summary(item: ClothingItem) -> dict:
    return {
        "id": item.id, "url": item.image_url, "category": item.category, "name": item.name,
        "brand": item.brand, "color": item.color, "price": item.price,
        "resale_status": item.resale_status,
    }


def quote(item: ClothingItem, stats: tuple[int, datetime | None] | None, now: datetime | None = None) -> dict:
    """Candidate view of one item: why it might sell, and for how much."""
    now = now or datetime.now(timezone.utc)
    wear_count, last_event = stats or (0, None)
    last_worn = max((value for value in (last_event, _aware(item.last_worn_date)) if value), default=None)
    added = _aware(item.created_at)
    if last_worn is None:
        reason = "never_worn"
        idle_days = (now - added).days if added else None
    else:
        idle_days = (now - last_worn).days
        reason = "idle" if idle_days >= IDLE_DAYS else "in_rotation"
    return {
        "item": item_summary(item),
        "reason": reason,
        "wear_count": wear_count,
        "last_worn_at": last_worn.isoformat() if last_worn else None,
        "idle_days": idle_days,
        "suggested": suggest_price(item, worn=last_worn is not None, now=now),
    }


def is_candidate(entry: dict, item: ClothingItem, now: datetime) -> bool:
    if entry["reason"] == "idle":
        return True
    if entry["reason"] != "never_worn":
        return False
    added = _aware(item.created_at)
    return added is None or now - added >= timedelta(days=NEW_ITEM_GRACE_DAYS)


def listing_dict(listing: ResaleListing, item: ClothingItem | None = None) -> dict:
    return {
        "id": listing.id,
        "item_id": listing.item_id,
        "platform": listing.platform,
        "platform_name": PLATFORM_NAMES.get(listing.platform, listing.platform),
        "title": listing.title,
        "description": listing.description,
        "suggested_price": listing.suggested_price,
        "price": listing.price,
        "currency": listing.currency,
        "status": listing.status,
        "external_id": listing.external_id,
        "external_url": listing.external_url,
        "created_at": listing.created_at.isoformat() if listing.created_at else None,
        "updated_at": listing.updated_at.isoformat() if listing.updated_at else None,
        "sold_at": listing.sold_at.isoformat() if listing.sold_at else None,
        "item": item_summary(item) if item is not None else None,
    }


# --- Listing text ------------------------------------------------------------

LISTING_SYSTEM = (
    "You write secondhand clothing listings for online marketplaces. Be accurate and specific; never invent "
    "flaws, sizes or materials that are not given. Answer with JSON only: "
    '{"title": "<at most 80 characters>", "description": "<2-4 short paragraphs or bullet lines>"}.'
)


def listing_facts(item: ClothingItem, platform: str, price: float, worn: bool) -> dict:
    return {
        "platform": PLATFORM_NAMES.get(platform, platform),
        "name": item.name,
        "brand": item.brand,
        "color": item.color,
        "type": category_name(item.category),
        "condition": "Pre-owned, excellent condition" if worn else "New without tags, never worn",
        "price": price,
    }


def template_listing(facts: dict) -> dict:
    """Deterministic listing text, used by the mock provider and as a fallback."""
    kind = facts.get("type") or "Item"
    name = (facts.get("name") or "").strip()
    parts = [facts.get("brand"), (facts.get("color") or "").title() or None, name or kind]
    title = " ".join(part for part in parts if part)
    if name and kind.lower() not in name.lower():
        title = f"{title} {kind}"
    if "never worn" in (facts.get("condition") or "").lower():
        title = f"{title} - New, never worn"
    lines = [
        f"{name or kind} in {facts['color']}." if facts.get("color") else f"{name or kind}.",
        f"Condition: {facts.get('condition')}.",
    ]
    if facts.get("brand"):
        lines.append(f"Brand: {facts['brand']}.")
    lines.append("From a smoke-free home, cared for and stored folded. Happy to answer questions or send more photos.")
    lines.append("Ships within 2 business days.")
    return {"title": title[:TITLE_MAX].strip(), "description": "\n".join(lines)}


def _mock_listing(request: llm.MockRequest) -> llm.LLMResult:
    import json

    facts = llm.parse_json(request.last_user_text()) or {}
    return llm.mock_result(json.dumps(template_listing(facts if isinstance(facts, dict) else {})))


llm.register_mock_handler(LISTING_TASK, _mock_listing)


def write_listing(facts: dict, use_model: bool = True) -> dict:
    """{"title", "description", "generated_by"} from the configured language model, or the template
    (always the template when `use_model` is False, e.g. once the plan's allowance is used up)."""
    import json

    if not use_model:
        return {**template_listing(facts), "generated_by": "template"}

    try:
        data, result = llm.chat_json(
            [{"role": "user", "content": json.dumps(facts)}],
            system=LISTING_SYSTEM, task=LISTING_TASK, fallback_to_mock=True,
        )
    except llm.LLMError:
        data, result = None, None
    if isinstance(data, dict) and isinstance(data.get("title"), str) and data["title"].strip():
        return {
            "title": data["title"].strip()[:TITLE_MAX],
            "description": str(data.get("description") or "").strip()[:DESCRIPTION_MAX],
            "generated_by": result.provider if result else "mock",
        }
    return {**template_listing(facts), "generated_by": "template"}
