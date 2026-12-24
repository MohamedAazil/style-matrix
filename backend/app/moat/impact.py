"""Sustainability dashboard numbers: cost per wear, utilisation and what rewearing saves."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.moat import impact_factors as factors
from app.moat.categories import category_name
from app.outfit_rules import SLOT_CATEGORIES, slot_for_category

ITEM_LIST_SIZE = 5
DEFAULT_MONTHS = 12


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _month_key(value: datetime) -> str:
    return _aware(value).strftime("%Y-%m")


def _month_keys(now: datetime, months: int) -> list[str]:
    keys = []
    year, month = now.year, now.month
    for _ in range(months):
        keys.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return list(reversed(keys))


def _savings(slot: str | None, rewears: float) -> tuple[float, float]:
    factor = factors.factor_for_slot(slot)
    share = rewears / factors.TYPICAL_WEARS_PER_GARMENT
    return factor["co2e_kg"] * share, factor["water_l"] * share


def compute_dashboard(db: Session, user_db_id: int, now: datetime | None = None, months: int = DEFAULT_MONTHS) -> dict:
    now = _aware(now or datetime.now(timezone.utc))
    items = db.execute(text("""
        SELECT id, name, image_url, category, price, resale_status
        FROM clothing_items WHERE user_id = :u
    """), {"u": user_db_id}).fetchall()
    events = db.execute(text("""
        SELECT w.item_id, w.worn_at
        FROM wear_events w JOIN clothing_items c ON c.id = w.item_id
        WHERE w.user_id = :u AND c.user_id = :u
        ORDER BY w.worn_at, w.id
    """), {"u": user_db_id}).fetchall()

    by_id = {item.id: item for item in items}
    wears_by_item: dict[int, list[datetime]] = defaultdict(list)
    for event in events:
        wears_by_item[event.item_id].append(_aware(event.worn_at))

    month_keys = _month_keys(now, months)
    monthly = {key: {"month": key, "wears": 0, "rewears": 0, "items_worn": set(), "co2e_saved_kg": 0.0, "water_saved_l": 0.0}
               for key in month_keys}
    slots = {slot: {"slot": slot, "items": 0, "value": 0.0, "wears": 0, "rewears": 0, "co2e_saved_kg": 0.0, "water_saved_l": 0.0}
             for slot in SLOT_CATEGORIES}

    total_wears = total_rewears = 0
    co2e_saved = water_saved = 0.0
    for item_id, worn in wears_by_item.items():
        item = by_id.get(item_id)
        slot = slot_for_category(item.category) if item else None
        for index, worn_at in enumerate(worn):
            rewear = index > 0
            total_wears += 1
            co2e, water = _savings(slot, 1 if rewear else 0)
            if rewear:
                total_rewears += 1
                co2e_saved += co2e
                water_saved += water
            bucket = monthly.get(_month_key(worn_at))
            if bucket is not None:
                bucket["wears"] += 1
                bucket["items_worn"].add(item_id)
                if rewear:
                    bucket["rewears"] += 1
                    bucket["co2e_saved_kg"] += co2e
                    bucket["water_saved_l"] += water
            if slot in slots:
                slots[slot]["wears"] += 1
                if rewear:
                    slots[slot]["rewears"] += 1
                    slots[slot]["co2e_saved_kg"] += co2e
                    slots[slot]["water_saved_l"] += water

    active = [item for item in items if item.resale_status != "sold"]
    sold_count = len(items) - len(active)
    window_start = now - timedelta(days=factors.UTILISATION_WINDOW_DAYS)
    used_recently = [item for item in active if any(worn >= window_start for worn in wears_by_item.get(item.id, []))]
    ever_worn = [item for item in active if wears_by_item.get(item.id)]

    for item in active:
        slot = slot_for_category(item.category)
        if slot in slots:
            slots[slot]["items"] += 1
            slots[slot]["value"] += item.price or 0.0

    priced = [item for item in active if item.price is not None]
    wardrobe_value = sum(item.price for item in priced)
    worn_priced = [item for item in priced if wears_by_item.get(item.id)]
    worn_priced_wears = sum(len(wears_by_item[item.id]) for item in worn_priced)
    unworn_priced = [item for item in priced if not wears_by_item.get(item.id)]

    def item_entry(item):
        wears = len(wears_by_item.get(item.id, []))
        return {
            "id": item.id,
            "name": item.name or category_name(item.category),
            "url": item.image_url,
            "category": item.category,
            "price": item.price,
            "wears": wears,
            "cost_per_wear": round(item.price / wears, 2) if item.price is not None and wears else None,
        }

    by_cost = sorted(worn_priced, key=lambda item: item.price / len(wears_by_item[item.id]))

    def rounded(value, digits=2):
        return round(value, digits)

    return {
        "estimate": True,
        "methodology": factors.METHODOLOGY,
        "sources": factors.SOURCES,
        "totals": {
            "items": len(active),
            "priced_items": len(priced),
            "sold_items": sold_count,
            "wardrobe_value": rounded(wardrobe_value),
            "unworn_value": rounded(sum(item.price for item in unworn_priced)),
            "average_cost_per_wear": rounded(sum(item.price for item in worn_priced) / worn_priced_wears) if worn_priced_wears else None,
            "total_wears": total_wears,
            "rewears": total_rewears,
            "utilisation_rate": rounded(len(used_recently) / len(active), 3) if active else 0.0,
            "ever_worn_rate": rounded(len(ever_worn) / len(active), 3) if active else 0.0,
            "utilisation_window_days": factors.UTILISATION_WINDOW_DAYS,
            "co2e_saved_kg": rounded(co2e_saved, 1),
            "water_saved_l": round(water_saved),
        },
        "equivalents": {
            "km_not_driven": round(co2e_saved / factors.CO2E_KG_PER_KM_DRIVEN),
            "showers": round(water_saved / factors.WATER_L_PER_SHOWER),
        },
        "monthly": [
            {**bucket, "items_worn": len(bucket["items_worn"]), "co2e_saved_kg": rounded(bucket["co2e_saved_kg"], 2),
             "water_saved_l": round(bucket["water_saved_l"])}
            for bucket in (monthly[key] for key in month_keys)
        ],
        "by_slot": [
            {**slot, "value": rounded(slot["value"]), "co2e_saved_kg": rounded(slot["co2e_saved_kg"], 2),
             "water_saved_l": round(slot["water_saved_l"])}
            for slot in slots.values()
        ],
        "best_cost_per_wear": [item_entry(item) for item in by_cost[:ITEM_LIST_SIZE]],
        "worst_cost_per_wear": [item_entry(item) for item in list(reversed(by_cost))[:ITEM_LIST_SIZE]],
        "unworn_items": [item_entry(item) for item in sorted(unworn_priced, key=lambda item: -item.price)[:ITEM_LIST_SIZE]],
        "factors": {"typical_wears_per_garment": factors.TYPICAL_WEARS_PER_GARMENT, "by_slot": factors.SLOT_FACTORS},
    }


def public_summary(dashboard: dict) -> dict:
    """The parts of the dashboard that are safe on a public share card: no items, prices or names."""
    totals = dashboard["totals"]
    return {
        "estimate": True,
        "methodology": dashboard["methodology"],
        "totals": {
            "items": totals["items"],
            "total_wears": totals["total_wears"],
            "rewears": totals["rewears"],
            "utilisation_rate": totals["utilisation_rate"],
            "co2e_saved_kg": totals["co2e_saved_kg"],
            "water_saved_l": totals["water_saved_l"],
            "sold_items": totals["sold_items"],
        },
        "equivalents": dashboard["equivalents"],
        "monthly": [
            {"month": month["month"], "wears": month["wears"], "rewears": month["rewears"],
             "co2e_saved_kg": month["co2e_saved_kg"]}
            for month in dashboard["monthly"]
        ],
    }
