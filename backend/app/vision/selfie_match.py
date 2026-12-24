"""Matches an outfit photo against the wardrobe with FashionCLIP embeddings.

The photo is cut into rough body regions (a mirror selfie is usually framed head
to toe), each region is embedded, and the nearest wardrobe items of the fitting
categories are found with pgvector cosine distance.
"""
from io import BytesIO

from PIL import Image, ImageOps
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import util
from app.outfit_rules import SLOT_CATEGORIES
from app.wardrobe_ops import ACTIVE_ITEM_SQL

# region -> (label, crop box as fractions of (left, top, right, bottom), wardrobe slots)
REGIONS = {
    "upper": ("Top & layers", (0.08, 0.12, 0.92, 0.58), ("top", "outer")),
    "lower": ("Bottoms", (0.12, 0.45, 0.88, 0.90), ("bottom",)),
    "full": ("Dresses & one-pieces", (0.05, 0.10, 0.95, 0.92), ("full",)),
    "shoes": ("Shoes", (0.10, 0.80, 0.90, 1.00), ("shoes",)),
}
CANDIDATES_PER_REGION = 3
# Cosine similarity at or below FLOOR means no resemblance; at CEILING a near-certain match
SIMILARITY_FLOOR = 0.5
SIMILARITY_CEILING = 0.9
# Candidates at or above this confidence are pre-selected for the user to confirm
SUGGEST_AT = 0.4
MIN_SIDE = 32


class SelfieImageError(ValueError):
    pass


def open_image(data: bytes) -> Image.Image:
    try:
        image = Image.open(BytesIO(data))
        image = ImageOps.exif_transpose(image)
        image.load()
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise SelfieImageError("Not a readable image") from error
    if min(image.size) < MIN_SIDE:
        raise SelfieImageError("The photo is too small")
    rgba = image.convert("RGBA")
    background = Image.new("RGBA", rgba.size, "white")
    return Image.alpha_composite(background, rgba).convert("RGB")


def crop_regions(image: Image.Image) -> dict[str, Image.Image]:
    width, height = image.size
    crops = {}
    for region, (_, (left, top, right, bottom), _) in REGIONS.items():
        crops[region] = image.crop((int(left * width), int(top * height), int(right * width), int(bottom * height)))
    return crops


def embed_regions(image: Image.Image) -> dict[str, list[float]]:
    """FashionCLIP embedding per region. Slow on CPU: call from a worker thread."""
    embeddings = {}
    for region, crop in crop_regions(image).items():
        embedding = util.get_clip_embedding(crop)
        embeddings[region] = embedding.tolist() if hasattr(embedding, "tolist") else list(embedding)
    return embeddings


def confidence_for(similarity: float) -> float:
    scaled = (similarity - SIMILARITY_FLOOR) / (SIMILARITY_CEILING - SIMILARITY_FLOOR)
    return round(min(1.0, max(0.0, scaled)), 3)


def _vector_literal(vector: list[float]) -> str:
    return "[" + ",".join(str(float(value)) for value in vector) + "]"


def nearest_items(db: Session, user_db_id: int, embedding: list[float], slots: tuple[str, ...]) -> list[dict]:
    categories = [category for slot in slots for category in SLOT_CATEGORIES[slot]]
    rows = db.execute(text(f"""
            SELECT id, name, image_url, category, embedding <=> CAST(:embedding AS vector) AS distance
            FROM clothing_items
            WHERE user_id = :user_id AND {ACTIVE_ITEM_SQL}
              AND embedding IS NOT NULL
              AND (CASE WHEN category ~ '^[0-9]+$' THEN category::int END) = ANY(:categories)
            ORDER BY distance
            LIMIT :limit
        """), {"embedding": _vector_literal(embedding), "user_id": user_db_id,
               "categories": categories, "limit": CANDIDATES_PER_REGION}).fetchall()
    results = []
    for row in rows:
        distance = float(row.distance) if row.distance is not None else 2.0
        results.append({
            "item_id": row.id,
            "name": row.name,
            "url": row.image_url,
            "category": row.category,
            "confidence": confidence_for(1.0 - distance),
        })
    return results


def match_wardrobe(db: Session, user_db_id: int, embeddings: dict[str, list[float]]) -> dict[str, list[dict]]:
    return {
        region: nearest_items(db, user_db_id, embeddings[region], REGIONS[region][2])
        for region in REGIONS
        if region in embeddings
    }


def suggested_item_ids(matches: dict[str, list[dict]]) -> list[int]:
    """Best confident candidate per region. A dress wins over a top and bottom
    only when it matches better than both of them."""
    best = {
        region: candidates[0]
        for region, candidates in matches.items()
        if candidates and candidates[0]["confidence"] >= SUGGEST_AT
    }
    full = best.get("full")
    separates = [best[region] for region in ("upper", "lower") if region in best]
    if full and all(full["confidence"] > candidate["confidence"] for candidate in separates):
        chosen = [full]
    else:
        chosen = separates
    if "shoes" in best:
        chosen.append(best["shoes"])
    return list(dict.fromkeys(candidate["item_id"] for candidate in chosen))


def stored_matches(matches: dict[str, list[dict]]) -> dict[str, list[dict]]:
    """The compact shape kept on SelfieLog.matches."""
    return {
        region: [{"item_id": c["item_id"], "confidence": c["confidence"]} for c in candidates]
        for region, candidates in matches.items()
    }
