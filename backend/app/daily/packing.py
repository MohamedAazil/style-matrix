"""Trip packing: a capsule of clean clothes that mixes and matches into the most outfits."""
import math
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

from app.daily.common import is_clean
from app.models import ClothingItem
from app.outfit_rules import slot_for_category

MAX_TRIP_DAYS = 30
NEUTRAL_COLORS = {
    "black", "white", "grey", "gray", "navy", "beige", "cream", "stone", "denim", "indigo", "brown",
    "tan", "khaki", "charcoal", "camel", "olive", "ivory", "light blue", "blue",
}
DRESSY_ACTIVITIES = {"business", "dinner", "wedding", "nightlife", "party", "gala", "theatre"}
ACTIVE_ACTIVITIES = {"hiking", "gym", "skiing", "sport", "running", "beach"}
COLD_BELOW = 15
WARM_HAT_BELOW = 5
HOT_ABOVE = 27
SLOT_LABELS = {"top": "Top", "bottom": "Bottoms", "full": "Dress", "outer": "Jacket", "shoes": "Shoes", "accessory": "Accessory"}


@dataclass
class TripPlan:
    capsule_ids: list[int]
    day_plans: list[dict]
    extras: list[str]
    combinations: int
    labels: dict[int, str] = field(default_factory=dict)


def trip_days(start: date, end: date) -> list[date]:
    return [start + timedelta(days=offset) for offset in range((end - start).days + 1)]


def clean_for_trip(items: list[ClothingItem], start: date) -> list[ClothingItem]:
    """Items that will be out of the wash by the morning the trip starts."""
    departure = datetime.combine(start, time(0), tzinfo=timezone.utc)
    return [item for item in items if is_clean(item, max(departure, datetime.now(timezone.utc)))]


def _is_neutral(item: ClothingItem) -> bool:
    color = (item.color or "").strip().lower()
    return color in NEUTRAL_COLORS or any(word in NEUTRAL_COLORS for word in color.split())


def _pick(items: list[ClothingItem], count: int) -> list[ClothingItem]:
    """Versatile first: neutrals mix with everything, then a spread of colours."""
    chosen: list[ClothingItem] = []
    pool = list(items)
    while pool and len(chosen) < count:
        colors = {(item.color or "").lower() for item in chosen}

        def score(item):
            value = 2.0 if _is_neutral(item) else 0.0
            if item.color and item.color.lower() in colors:
                value -= 1.5
            # Least recently worn breaks ties, then the oldest id, for stable plans
            worn = item.last_worn_date.timestamp() if item.last_worn_date else 0.0
            return (-value, worn, item.id)

        best = min(pool, key=score)
        chosen.append(best)
        pool.remove(best)
    return chosen


def best_split(budget: int, tops: int, bottoms: int) -> tuple[int, int]:
    """How many tops and bottoms to pack for the most top x bottom combinations within `budget`."""
    best = (min(tops, budget), 0)
    best_value = -1
    for top_count in range(0, min(tops, budget) + 1):
        bottom_count = min(bottoms, budget - top_count)
        value = top_count * bottom_count
        # Prefer more tops on ties: they're smaller and get dirty faster
        if value > best_value or (value == best_value and top_count > best[0]):
            best, best_value = (top_count, bottom_count), value
    if best_value == 0:
        # No pairs possible: take whatever exists within the budget
        top_count = min(tops, budget)
        return top_count, min(bottoms, budget - top_count)
    return best


def _order_pairs(tops: list[int], bottoms: list[int]) -> list[tuple[int, int]]:
    """Every top/bottom pair, ordered so consecutive days change as many pieces as possible."""
    remaining = [(t, b) for t in tops for b in bottoms]
    ordered: list[tuple[int, int]] = []
    previous = None
    while remaining:
        def change(pair):
            if previous is None:
                return 0
            return -((pair[0] != previous[0]) + (pair[1] != previous[1]))
        nxt = min(remaining, key=lambda pair: (change(pair), remaining.index(pair)))
        ordered.append(nxt)
        remaining.remove(nxt)
        previous = nxt
    return ordered


def build_trip_plan(items: list[ClothingItem], start: date, end: date, activities: list[str],
                    forecast: list[dict]) -> TripPlan:
    days = trip_days(start, end)
    count = len(days)
    activities = [activity.strip().lower() for activity in activities if activity and activity.strip()]
    weather_by_day = {day["date"]: day for day in forecast or []}
    lows = [day["temp_min"] for day in forecast or [] if day.get("temp_min") is not None]
    highs = [day["temp_max"] for day in forecast or [] if day.get("temp_max") is not None]
    wet = any(day.get("condition") in ("rain", "snow") for day in forecast or [])
    cold = (min(lows) < COLD_BELOW) if lows else True  # no forecast: pack a layer just in case
    hot = bool(highs) and max(highs) > HOT_ABOVE
    dressy = any(activity in DRESSY_ACTIVITIES for activity in activities)

    by_slot: dict[str, list[ClothingItem]] = {}
    for item in items:
        slot = slot_for_category(item.category)
        if slot:
            by_slot.setdefault(slot, []).append(item)

    budget = max(3, min(8, round(count * 0.6) + 2)) if count > 1 else 2
    top_count, bottom_count = best_split(budget, len(by_slot.get("top", [])), len(by_slot.get("bottom", [])))
    tops = _pick(by_slot.get("top", []), top_count)
    bottoms = _pick(by_slot.get("bottom", []), bottom_count)
    full_count = 0
    if by_slot.get("full"):
        if dressy:
            full_count = 2 if count >= 6 else 1
        elif not (tops and bottoms):
            full_count = min(len(by_slot["full"]), max(1, math.ceil(count / 2)))
    fulls = _pick(by_slot.get("full", []), full_count)
    outers = _pick(by_slot.get("outer", []), 1 if (cold or wet or dressy) else 0)
    shoes = _pick(by_slot.get("shoes", []), 1 if count <= 2 else 2)
    accessories = _pick(by_slot.get("accessory", []), 1)

    capsule = tops + bottoms + fulls + outers + shoes + accessories
    pairs = _order_pairs([item.id for item in tops], [item.id for item in bottoms])
    combinations = len(pairs) + len(fulls)

    day_plans = []
    pair_index = full_index = 0
    for index, day in enumerate(days):
        activity = activities[index % len(activities)] if activities else "sightseeing"
        day_weather = weather_by_day.get(day.isoformat())
        ids: list[int] = []
        wants_full = fulls and (activity in DRESSY_ACTIVITIES or not pairs)
        if wants_full:
            ids.append(fulls[full_index % len(fulls)].id)
            full_index += 1
        elif pairs:
            ids.extend(pairs[pair_index % len(pairs)])
            pair_index += 1
        if outers:
            if day_weather is None:
                needs_layer = cold or wet
            else:
                needs_layer = (day_weather.get("temp_min") is not None and day_weather["temp_min"] < COLD_BELOW) \
                    or day_weather.get("condition") in ("rain", "snow")
            if needs_layer or activity in ("business", "wedding"):
                ids.append(outers[0].id)
        if shoes:
            ids.append(shoes[index % len(shoes)].id)
        if accessories and (activity in DRESSY_ACTIVITIES or index % 2 == 0):
            ids.append(accessories[0].id)
        day_plans.append({"date": day.isoformat(), "activity": activity, "item_ids": ids})

    extras = ["Passport / ID", "Phone charger", "Toiletries", f"Underwear & socks × {count}", "Sleepwear"]
    if wet:
        extras.append("Umbrella")
    if lows and min(lows) < WARM_HAT_BELOW:
        extras.append("Warm hat & gloves")
    if "beach" in activities:
        extras += ["Swimwear", "Sunglasses", "Sunscreen"]
    elif hot:
        extras += ["Sunglasses", "Sunscreen"]
    if "hiking" in activities:
        extras += ["Water bottle", "Daypack"]
    if "business" in activities:
        extras.append("Laptop & charger")
    if "skiing" in activities:
        extras += ["Thermal base layers", "Ski goggles"]
    if "gym" in activities:
        extras.append("Gym kit")

    labels = {
        item.id: item.name or SLOT_LABELS.get(slot_for_category(item.category) or "", "Item")
        for item in capsule
    }
    return TripPlan(
        capsule_ids=[item.id for item in capsule],
        day_plans=day_plans,
        extras=list(dict.fromkeys(extras)),
        combinations=combinations,
        labels=labels,
    )
