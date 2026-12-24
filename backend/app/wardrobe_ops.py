"""Wardrobe operations that several features share: ownership checks and logging a wear."""
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import ClothingItem, WearEvent

# Sold items have left the wardrobe: they stay out of lists and suggestions
ACTIVE_ITEM_SQL = "resale_status IS DISTINCT FROM 'sold'"


def active_items(db: Session, user_id: int):
    """Query for a user's items that are still in the wardrobe. `user_id` is users.id."""
    return db.query(ClothingItem).filter(
        ClothingItem.user_id == user_id,
        ClothingItem.resale_status.is_distinct_from("sold"),
    )


def get_owned_items(db: Session, user_id: int, item_ids: list[int]) -> list[ClothingItem]:
    """Every requested item, in the order asked for, or a 404 if any of them isn't this user's."""
    wanted = list(dict.fromkeys(item_ids))
    items = db.query(ClothingItem).filter(ClothingItem.id.in_(wanted), ClothingItem.user_id == user_id).all()
    if len(items) != len(wanted):
        raise HTTPException(status_code=404, detail="Item not found")
    items_by_id = {item.id: item for item in items}
    return [items_by_id[item_id] for item_id in wanted]


def outfit_item(item: ClothingItem) -> dict:
    """The small item shape outfits use in API responses."""
    return {"id": item.id, "url": item.image_url, "category": item.category}


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _is_newer(worn_at: datetime, last_worn: datetime | None) -> bool:
    return last_worn is None or _aware(worn_at) > _aware(last_worn)


def record_wear(db: Session, user_id: int, item_ids: list[int], worn_at: datetime | None = None) -> str:
    """Logs the items as worn together and puts them in the wash, like "Wear today".

    Returns the outfit_key, which /api/wardrobe/undo-wear accepts. Commits.
    """
    if not item_ids:
        raise HTTPException(status_code=400, detail="No items provided")
    worn_at = worn_at or datetime.now(timezone.utc)
    outfit_key = uuid.uuid4().hex
    for item in get_owned_items(db, user_id, item_ids):
        db.add(WearEvent(
            user_id=user_id,
            item_id=item.id,
            outfit_key=outfit_key,
            worn_at=worn_at,
            previous_last_worn=item.last_worn_date,
        ))
        # Only move the date forward: logging an older wear must not pull an item that was
        # worn more recently out of the wash early. Undo only restores items whose date
        # still equals this wear, so a back-dated entry leaves the date untouched on undo too.
        if _is_newer(worn_at, item.last_worn_date):
            item.last_worn_date = worn_at
    db.commit()
    return outfit_key
