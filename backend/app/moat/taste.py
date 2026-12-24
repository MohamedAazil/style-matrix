"""Personal taste model.

Every like, dislike, saved outfit and logged wear says something about what a
person enjoys wearing. The model turns those signals into:

* a preference direction in FashionCLIP space: the weighted centroid of liked
  pieces minus the centroid of disliked ones (or of the wardrobe as a whole when
  nothing has been disliked yet), normalised to unit length;
* per-category and per-colour affinities in [-1, 1].

The result is stored in taste_profiles and blended into outfit suggestions by a
reranker registered with app.suggestion_hooks. It is recomputed lazily whenever
the underlying signals have changed, which keeps it cheap: one small query
decides whether anything needs doing.
"""
import logging
import threading
from collections import defaultdict, deque
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from app import suggestion_hooks
from app.models import ClothingItem, Feedback, SavedOutfit, TasteProfile, UserSettings, WearEvent
from app.moat.categories import describe_category
from app.moat.vectors import cosine, normalize, subtract, to_list, weighted_mean

logger = logging.getLogger(__name__)

# How much each signal says about one item in it
LIKE_WEIGHT = 1.0
DISLIKE_WEIGHT = -1.0
SAVED_OUTFIT_WEIGHT = 0.75
WEAR_WEIGHT = 0.4
# Wearing something often is a habit, not ever-growing enthusiasm
MAX_WEARS_COUNTED = 5

# Fewer signals than this and the model stays out of the ranking
MIN_SIGNALS = 3
# With this many signals the model gets its full say
FULL_CONFIDENCE_SIGNALS = 20
# Largest change the model can make to an outfit's 0-1 score
TASTE_WEIGHT = 0.15
# How an item's taste score is made up
VECTOR_SHARE = 0.6
CATEGORY_SHARE = 0.25
COLOR_SHARE = 0.15

RECENT_RUNS_KEPT = 20

_lock = threading.Lock()
# users.id -> fingerprint of the signals the stored profile was built from
_fingerprints: dict[int, tuple] = {}
# users.id -> recent suggestion runs the model took part in
_recent_runs: dict[int, deque] = defaultdict(lambda: deque(maxlen=RECENT_RUNS_KEPT))


def reset_state():
    """For tests."""
    with _lock:
        _fingerprints.clear()
        _recent_runs.clear()


# --- Signals -----------------------------------------------------------------

def signal_fingerprint(db: Session, user_db_id: int) -> tuple:
    row = db.execute(text("""
        SELECT
            (SELECT COUNT(*) FROM feedback WHERE user_id = :u) AS feedback_count,
            (SELECT COALESCE(MAX(id), 0) FROM feedback WHERE user_id = :u) AS feedback_max,
            (SELECT COUNT(*) FROM wear_events WHERE user_id = :u) AS wear_count,
            (SELECT COALESCE(MAX(id), 0) FROM wear_events WHERE user_id = :u) AS wear_max,
            (SELECT COUNT(*) FROM saved_outfits WHERE user_id = :u) AS saved_count,
            (SELECT COALESCE(MAX(id), 0) FROM saved_outfits WHERE user_id = :u) AS saved_max,
            (SELECT COUNT(*) FROM clothing_items WHERE user_id = :u) AS item_count
    """), {"u": user_db_id}).one()
    return tuple(row)


def collect_signals(db: Session, user_db_id: int) -> dict:
    """Per-item weights and signal counts from every source."""
    weights: dict[int, float] = defaultdict(float)
    counts = {"likes": 0, "dislikes": 0, "saved_outfits": 0, "wears": 0}

    for row in db.query(Feedback).filter(Feedback.user_id == user_db_id):
        items = row.items or []
        if not items:
            continue
        liked = (row.reward or 0) > 0
        counts["likes" if liked else "dislikes"] += 1
        for item_id in items:
            weights[int(item_id)] += LIKE_WEIGHT if liked else DISLIKE_WEIGHT

    for outfit in db.query(SavedOutfit).filter(SavedOutfit.user_id == user_db_id):
        counts["saved_outfits"] += 1
        for item_id in outfit.item_ids or []:
            weights[int(item_id)] += SAVED_OUTFIT_WEIGHT

    wear_rows = db.execute(text(
        "SELECT item_id, COUNT(*) AS wears FROM wear_events WHERE user_id = :u GROUP BY item_id"
    ), {"u": user_db_id}).fetchall()
    for row in wear_rows:
        counts["wears"] += row.wears
        weights[row.item_id] += WEAR_WEIGHT * min(row.wears, MAX_WEARS_COUNTED)

    return {"weights": dict(weights), "counts": counts}


def _normalised_affinity(totals: dict[str, float]) -> dict[str, float]:
    largest = max((abs(value) for value in totals.values()), default=0.0)
    if largest < 1e-9:
        return {}
    return {key: round(value / largest, 4) for key, value in totals.items() if abs(value) >= 1e-9}


def _color_key(color: str | None) -> str | None:
    return color.strip().lower() if color and color.strip() else None


# --- Building and loading the profile -----------------------------------------

def recompute(db: Session, user_db_id: int) -> TasteProfile:
    """Rebuilds and stores the user's taste profile. Commits."""
    signals = collect_signals(db, user_db_id)
    weights = signals["weights"]
    counts = signals["counts"]

    items = db.query(ClothingItem).filter(ClothingItem.user_id == user_db_id).all()
    by_id = {item.id: item for item in items}

    positives, negatives, wardrobe = [], [], []
    category_totals: dict[str, float] = defaultdict(float)
    color_totals: dict[str, float] = defaultdict(float)
    for item in items:
        embedding = to_list(item.embedding)
        if embedding is not None:
            wardrobe.append((embedding, 1.0))
    for item_id, weight in weights.items():
        item = by_id.get(item_id)
        if item is None or abs(weight) < 1e-9:
            continue
        if item.category is not None:
            category_totals[str(item.category)] += weight
        color = _color_key(item.color)
        if color:
            color_totals[color] += weight
        embedding = to_list(item.embedding)
        if embedding is None:
            continue
        (positives if weight > 0 else negatives).append((embedding, abs(weight)))

    liked = weighted_mean(positives)
    disliked = weighted_mean(negatives)
    baseline = weighted_mean(wardrobe)
    vector = None
    if liked is not None and disliked is not None:
        vector = normalize(subtract(liked, disliked))
    elif liked is not None and baseline is not None:
        vector = normalize(subtract(liked, baseline))
    elif disliked is not None and baseline is not None:
        vector = normalize(subtract(baseline, disliked))

    profile = db.query(TasteProfile).filter(TasteProfile.user_id == user_db_id).first()
    if profile is None:
        profile = TasteProfile(user_id=user_db_id)
        db.add(profile)
    profile.vector = vector
    profile.category_affinity = _normalised_affinity(category_totals)
    profile.color_affinity = _normalised_affinity(color_totals)
    profile.positive_count = counts["likes"] + counts["saved_outfits"] + counts["wears"]
    profile.negative_count = counts["dislikes"]
    profile.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(profile)
    return profile


def ensure_profile(db: Session, user_db_id: int, force: bool = False) -> TasteProfile:
    """The stored profile, rebuilt first if any signal changed since it was made."""
    fingerprint = signal_fingerprint(db, user_db_id)
    profile = db.query(TasteProfile).filter(TasteProfile.user_id == user_db_id).first()
    with _lock:
        fresh = not force and profile is not None and _fingerprints.get(user_db_id) == fingerprint
    if fresh:
        return profile
    profile = recompute(db, user_db_id)
    with _lock:
        _fingerprints[user_db_id] = fingerprint
    return profile


def signal_total(profile: TasteProfile | None) -> int:
    if profile is None:
        return 0
    return (profile.positive_count or 0) + (profile.negative_count or 0)


def is_ready(profile: TasteProfile | None) -> bool:
    return profile is not None and profile.vector is not None and signal_total(profile) >= MIN_SIGNALS


def confidence(profile: TasteProfile | None) -> float:
    if not is_ready(profile):
        return 0.0
    return round(min(1.0, signal_total(profile) / FULL_CONFIDENCE_SIGNALS), 3)


def personalization_enabled(db: Session, user_db_id: int) -> bool:
    settings = db.query(UserSettings).filter(UserSettings.user_id == user_db_id).first()
    return settings is None or settings.personalization_enabled is not False


# --- Scoring -------------------------------------------------------------------

def item_taste_score(profile: TasteProfile, category, color, embedding) -> float:
    """How well one item matches the profile, roughly -1 to 1."""
    vector = to_list(profile.vector)
    vector_part = cosine(embedding, vector) if embedding is not None and vector is not None else 0.0
    category_part = (profile.category_affinity or {}).get(str(category), 0.0)
    color_part = (profile.color_affinity or {}).get(_color_key(color) or "", 0.0)
    return VECTOR_SHARE * vector_part + CATEGORY_SHARE * category_part + COLOR_SHARE * color_part


def _outfit_item_ids(outfit: dict) -> list[int]:
    ids = []
    for piece in (outfit.get("outfit") or {}).values():
        if isinstance(piece, dict) and piece.get("id") is not None:
            ids.append(int(piece["id"]))
    return ids


def apply_taste(db: Session, user_db_id: int, outfits: list[dict], profile: TasteProfile) -> tuple[list[dict], dict]:
    """Re-scores and re-sorts outfits with the profile. Returns (outfits, stats).

    Each outfit gains "taste_adjustment" (the change made to its score) and
    "base_score" (its score before). Input dicts are not modified.
    """
    weight = TASTE_WEIGHT * confidence(profile)
    wanted = {item_id for outfit in outfits for item_id in _outfit_item_ids(outfit)}
    rows = []
    if wanted:
        rows = db.query(ClothingItem.id, ClothingItem.category, ClothingItem.color, ClothingItem.embedding).filter(
            ClothingItem.user_id == user_db_id, ClothingItem.id.in_(wanted)
        ).all()
    scores = {row.id: item_taste_score(profile, row.category, row.color, to_list(row.embedding)) for row in rows}

    rescored = []
    for index, outfit in enumerate(outfits):
        ids = [item_id for item_id in _outfit_item_ids(outfit) if item_id in scores]
        taste = sum(scores[item_id] for item_id in ids) / len(ids) if ids else 0.0
        adjustment = weight * taste
        base = float(outfit.get("score") or 0.0)
        rescored.append({
            **outfit,
            "base_score": base,
            "score": max(0.0, min(base + adjustment, 1.0)),
            "taste_adjustment": round(adjustment, 4),
            "_original_rank": index,
        })
    rescored.sort(key=lambda outfit: outfit["score"], reverse=True)

    moved = 0
    for rank, outfit in enumerate(rescored):
        original = outfit.pop("_original_rank")
        outfit["previous_rank"] = original
        if original != rank:
            moved += 1
    adjustments = [abs(outfit["taste_adjustment"]) for outfit in rescored]
    stats = {
        "applied": weight > 0 and bool(rescored),
        "outfits": len(rescored),
        "moved": moved,
        "top_changed": bool(rescored) and rescored[0]["previous_rank"] != 0,
        "average_adjustment": round(sum(adjustments) / len(adjustments), 4) if adjustments else 0.0,
        "weight": round(weight, 4),
    }
    return rescored, stats


def record_run(user_db_id: int, stats: dict):
    with _lock:
        _recent_runs[user_db_id].append({**stats, "at": datetime.now(timezone.utc).isoformat()})


def recent_impact(user_db_id: int) -> dict:
    with _lock:
        runs = list(_recent_runs.get(user_db_id, ()))
    applied = [run for run in runs if run.get("applied")]
    if not applied:
        return {"runs": 0, "reordered_share": 0.0, "top_changed_share": 0.0, "average_adjustment": 0.0}
    return {
        "runs": len(applied),
        "reordered_share": round(sum(1 for run in applied if run["moved"]) / len(applied), 3),
        "top_changed_share": round(sum(1 for run in applied if run["top_changed"]) / len(applied), 3),
        "average_adjustment": round(sum(run["average_adjustment"] for run in applied) / len(applied), 4),
    }


@suggestion_hooks.reranker
def taste_reranker(ctx: suggestion_hooks.SuggestionContext, outfits: list[dict]) -> list[dict]:
    """Blends the taste model into outfit suggestions (skipped when personalising is off)."""
    if not outfits or not ctx.personalize:
        return outfits
    from app.config import feature_enabled

    if not feature_enabled("taste_model") or not personalization_enabled(ctx.db, ctx.user_db_id):
        return outfits
    profile = ensure_profile(ctx.db, ctx.user_db_id)
    if not is_ready(profile):
        ctx.extras["taste"] = {"applied": False, "reason": "not_enough_signals"}
        return outfits
    rescored, stats = apply_taste(ctx.db, ctx.user_db_id, outfits, profile)
    record_run(ctx.user_db_id, stats)
    ctx.extras["taste"] = stats
    return rescored


# --- Explanation -----------------------------------------------------------------

TOP_LIST_SIZE = 5
ITEM_LIST_SIZE = 4


def explain(db: Session, user_db_id: int, profile: TasteProfile) -> dict:
    signals = collect_signals(db, user_db_id)["counts"]
    categories = sorted((profile.category_affinity or {}).items(), key=lambda pair: -pair[1])
    colors = sorted((profile.color_affinity or {}).items(), key=lambda pair: -pair[1])

    def category_entry(pair):
        return {**describe_category(pair[0]), "affinity": pair[1]}

    loved, avoided = [], []
    if is_ready(profile):
        rows = db.query(ClothingItem).filter(
            ClothingItem.user_id == user_db_id,
            ClothingItem.resale_status.is_distinct_from("sold"),
            ClothingItem.embedding.isnot(None),
        ).all()
        scored = sorted(
            (
                (item_taste_score(profile, item.category, item.color, to_list(item.embedding)), item)
                for item in rows
            ),
            key=lambda pair: -pair[0],
        )

        def item_entry(pair):
            score, item = pair
            return {"id": item.id, "url": item.image_url, "name": item.name, "category": item.category,
                    "score": round(score, 3)}

        loved = [item_entry(pair) for pair in scored[:ITEM_LIST_SIZE] if pair[0] > 0]
        avoided = [item_entry(pair) for pair in reversed(scored[-ITEM_LIST_SIZE:]) if pair[0] < 0]

    return {
        "ready": is_ready(profile),
        "min_signals": MIN_SIGNALS,
        "confidence": confidence(profile),
        "max_adjustment": TASTE_WEIGHT,
        "signals": signals,
        "positive_count": profile.positive_count,
        "negative_count": profile.negative_count,
        "personalization_enabled": personalization_enabled(db, user_db_id),
        "top_categories": [category_entry(pair) for pair in categories if pair[1] > 0][:TOP_LIST_SIZE],
        "avoided_categories": [category_entry(pair) for pair in reversed(categories) if pair[1] < 0][:TOP_LIST_SIZE],
        "top_colors": [{"color": name, "affinity": value} for name, value in colors if value > 0][:TOP_LIST_SIZE],
        "avoided_colors": [{"color": name, "affinity": value} for name, value in reversed(colors) if value < 0][:TOP_LIST_SIZE],
        "loved_items": loved,
        "avoided_items": avoided,
        "recent_impact": recent_impact(user_db_id),
        "updated_at": profile.updated_at.isoformat() if profile.updated_at else None,
    }
