"""Gap analysis: which product would unlock the most new outfits.

An outfit is a core (top + bottom, or a full-body piece), a pair of shoes and
optionally one outer layer. The count is combinatorial and deterministic:

    outfits = (tops * bottoms + full) * max(shoes, 1) * (1 + outers)

Missing shoes count as one pair the person already wears, so a wardrobe with
no shoes logged still gets useful numbers; buying the first pair then unlocks
every core outfit. Accessories never complete an outfit on their own, so they
report how many outfits they go with instead.

The ranking weighs each unlock by colour compatibility with the pieces it
would be worn with, and pushes down products that duplicate something owned.
"""
from dataclasses import dataclass

from app.outfit_rules import slot_for_category
from app.providers.affiliate import Product

SLOTS = ("top", "bottom", "full", "outer", "shoes", "accessory")

# Colours that go with anything
NEUTRALS = {
    "white", "black", "navy", "grey", "gray", "charcoal", "beige", "stone", "cream", "ivory", "tan",
    "camel", "oatmeal", "brown", "indigo", "denim", "khaki", "silver", "light blue", "blue",
}
# Duplicates are still shown, but well below real gaps
SIMILAR_PENALTY = 0.3
# Which slots a product of each slot is worn with (for the compatibility score and thumbnails)
PAIRS_WITH = {
    "top": ("bottom", "shoes", "outer"),
    "bottom": ("top", "shoes", "outer"),
    "full": ("shoes", "outer"),
    "outer": ("top", "bottom", "full"),
    "shoes": ("top", "bottom", "full"),
    "accessory": ("top", "bottom", "full", "outer"),
}


@dataclass
class WardrobePiece:
    id: int
    url: str | None
    category: int
    slot: str
    color: str | None
    name: str | None


def pieces_from_items(items) -> list[WardrobePiece]:
    pieces = []
    for item in items:
        slot = slot_for_category(item.category)
        if slot is None:
            continue
        pieces.append(WardrobePiece(id=item.id, url=item.image_url, category=int(item.category), slot=slot,
                                    color=(item.color or "").strip().lower() or None, name=item.name))
    return pieces


def slot_counts(pieces) -> dict[str, int]:
    counts = {slot: 0 for slot in SLOTS}
    for piece in pieces:
        counts[piece.slot] += 1
    return counts


def outfit_count(counts: dict[str, int]) -> int:
    core = counts["top"] * counts["bottom"] + counts["full"]
    return core * max(counts["shoes"], 1) * (1 + counts["outer"])


def new_outfits_for(counts: dict[str, int], slot: str) -> int:
    """Outfits that exist with one more piece in `slot` and not without it."""
    if slot == "accessory":
        return 0
    if slot == "shoes" and counts["shoes"] == 0:
        core = counts["top"] * counts["bottom"] + counts["full"]
        return core * (1 + counts["outer"])
    after = dict(counts)
    after[slot] += 1
    return outfit_count(after) - outfit_count(counts)


def outfits_it_goes_with(counts: dict[str, int]) -> int:
    """For accessories: every complete outfit can carry one."""
    return outfit_count(counts)


def color_compatibility(a: str | None, b: str | None) -> float:
    if not a or not b:
        return 0.8
    a, b = a.lower(), b.lower()
    if a == b or a in NEUTRALS or b in NEUTRALS:
        return 1.0
    # Two different statement colours
    return 0.55


def compatibility(product: Product, pieces: list[WardrobePiece]) -> float:
    partners = [piece for piece in pieces if piece.slot in PAIRS_WITH.get(product.slot, ())]
    if not partners:
        return 0.8
    return sum(color_compatibility(product.color, piece.color) for piece in partners) / len(partners)


def similar_owned(product: Product, pieces: list[WardrobePiece]) -> WardrobePiece | None:
    color = (product.color or "").lower()
    return next((piece for piece in pieces if piece.category == product.category and piece.color == color), None)


def headline(product: Product, new_outfits: int, goes_with: int) -> str:
    name = product.name[0].lower() + product.name[1:]
    if product.slot == "accessory":
        return f"Finishes {goes_with} of your outfits with a {name}" if goes_with else f"A {name} to finish your looks"
    if new_outfits == 1:
        return f"You'd unlock 1 new outfit with {name}"
    return f"You'd unlock {new_outfits} new outfits with {name}"


def analyse(products: list[Product], pieces: list[WardrobePiece]) -> dict:
    """Ranks products by the outfits they unlock. Returns {"summary", "products"}."""
    counts = slot_counts(pieces)
    current = outfit_count(counts) if counts["top"] * counts["bottom"] + counts["full"] else 0
    ranked = []
    for product in products:
        slot = product.slot
        if slot is None:
            continue
        unlocks = new_outfits_for(counts, slot)
        goes_with = outfits_it_goes_with(counts) if slot == "accessory" else 0
        match = compatibility(product, pieces)
        duplicate = similar_owned(product, pieces)
        # Accessories rank on a small fraction of what they go with
        base = unlocks if slot != "accessory" else goes_with * 0.15
        score = base * (0.5 + 0.5 * match) * (SIMILAR_PENALTY if duplicate else 1.0)
        partners = [piece for piece in pieces if piece.slot in PAIRS_WITH[slot]]
        partners.sort(key=lambda piece: (-color_compatibility(product.color, piece.color), piece.id))
        ranked.append({
            "product": product,
            "new_outfits": unlocks,
            "goes_with": goes_with,
            "match": round(match * 100),
            "similar_item": {"id": duplicate.id, "name": duplicate.name, "url": duplicate.url} if duplicate else None,
            "pairs_with": [{"id": piece.id, "url": piece.url, "category": str(piece.category)} for piece in partners[:4]],
            "score": round(score, 3),
            "headline": headline(product, unlocks, goes_with),
        })
    ranked.sort(key=lambda entry: (-entry["score"], entry["product"].price, entry["product"].id))
    missing = [slot for slot in ("top", "bottom", "shoes") if counts[slot] == 0]
    return {
        "summary": {"current_outfits": current, "slots": counts, "missing_slots": missing},
        "products": ranked,
    }
