"""Helpers the daily-habit modules share: settings rows, time zones, item shapes."""
import logging
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import services
from app.models import ClothingItem, User, UserSettings
from app.outfit_rules import WASH_DAYS, slot_for_category

logger = logging.getLogger(__name__)

# The order outfit pieces are listed in, top of the body down
SLOT_ORDER = ("top", "bottom", "fullbody", "outer", "shoes", "accessory")


def get_or_create_settings(db: Session, user: User) -> UserSettings:
    row = db.query(UserSettings).filter(UserSettings.user_id == user.id).first()
    if row is None:
        # Two first requests can race, so let only one insert win
        db.execute(insert(UserSettings).values(
            user_id=user.id, notify_enabled=False, notify_time="07:30", timezone="UTC",
            personalization_enabled=True,
        ).on_conflict_do_nothing(index_elements=["user_id"]))
        db.commit()
        row = db.query(UserSettings).filter(UserSettings.user_id == user.id).one()
    return row


def zone_for(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def is_valid_zone(name: str) -> bool:
    try:
        ZoneInfo(name)
        return True
    except (ZoneInfoNotFoundError, ValueError):
        return False


def local_day_bounds(day: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """[start, end) of a local calendar day, in UTC."""
    start = datetime.combine(day, time(0), tzinfo=tz)
    end = datetime.combine(day + timedelta(days=1), time(0), tzinfo=tz)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def as_utc(value: datetime) -> datetime:
    """Naive datetimes from clients are taken as UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def is_clean(item: ClothingItem, on: datetime | None = None) -> bool:
    """Out of the wash at `on` (default now), using the same WASH_DAYS rule as the wardrobe."""
    on = on or datetime.now(timezone.utc)
    worn = item.last_worn_date
    if worn is None:
        return True
    if worn.tzinfo is None:
        worn = worn.replace(tzinfo=timezone.utc)
    return worn <= on - timedelta(days=WASH_DAYS)


def item_dto(item: ClothingItem) -> dict:
    return {
        "id": item.id,
        "url": item.image_url,
        "category": item.category,
        "name": item.name,
        "slot": slot_for_category(item.category),
    }


def load_items(db: Session, user_id: int, item_ids) -> dict[int, ClothingItem]:
    """The user's items among `item_ids` that are still in the wardrobe, by id."""
    ids = [int(item_id) for item_id in (item_ids or []) if item_id is not None]
    if not ids:
        return {}
    rows = db.query(ClothingItem).filter(
        ClothingItem.id.in_(set(ids)),
        ClothingItem.user_id == user_id,
        ClothingItem.resale_status.is_distinct_from("sold"),
    ).all()
    return {item.id: item for item in rows}


def items_in_order(items_by_id: dict[int, ClothingItem], item_ids) -> list[dict]:
    return [item_dto(items_by_id[item_id]) for item_id in (item_ids or []) if item_id in items_by_id]


def outfit_ids(outfit: dict) -> list[int]:
    """Item ids of one suggestion ({"score", "outfit": {slot: {"id", "url"}}}) in slot order."""
    pieces = outfit.get("outfit") or {}
    ordered = [slot for slot in SLOT_ORDER if slot in pieces] + [slot for slot in pieces if slot not in SLOT_ORDER]
    ids = []
    for slot in ordered:
        piece = pieces.get(slot) or {}
        if piece.get("id") is not None and piece["id"] not in ids:
            ids.append(int(piece["id"]))
    return ids


def suggest(db: Session, user: User, prompt: str, weather: dict | None = None, personalize: bool = True) -> list[dict]:
    """Suggestions from the outfit engine, or [] if it fails (it should never break a page or a job)."""
    try:
        return services.suggest_outfit_from_text(
            prompt=prompt, db=db, user_id=user.user_id, weather=weather, personalize=personalize,
        ) or []
    except Exception:
        logger.exception("Outfit suggestion failed")
        db.rollback()
        return []


def outfits_to_dto(db: Session, user: User, raw_outfits: list[dict]) -> list[dict]:
    """Suggestions as [{"score", "item_ids", "items": [item_dto]}], skipping anything no longer owned."""
    all_ids = [item_id for outfit in raw_outfits for item_id in outfit_ids(outfit)]
    items_by_id = load_items(db, user.id, all_ids)
    result = []
    for outfit in raw_outfits:
        ids = [item_id for item_id in outfit_ids(outfit) if item_id in items_by_id]
        if not ids:
            continue
        result.append({
            "score": round(float(outfit.get("score") or 0.0), 4),
            "item_ids": ids,
            "items": [item_dto(items_by_id[item_id]) for item_id in ids],
        })
    return result
