"""Category names and keyword rules shared by the chat stylist and order import.

CATEGORY_NAMES mirrors frontend/src/lib/categories.ts: the classifier predicts an
index into this list, and ClothingItem.category stores that index as a string.
"""
import re

from app.outfit_rules import MAX_CATEGORY, slot_for_category

# Duplicated by hand in frontend/src/lib/categories.ts (CATEGORY_NAMES there); change both together.
# The order matters: each index is a classifier output.
CATEGORY_NAMES = [
    "Anorak", "Blazer", "Blouse", "Bomber", "Button-Down", "Cardigan", "Flannel", "Halter", "Henley", "Hoodie",
    "Jacket", "Jersey", "Parka", "Peacoat", "Poncho", "Sweater", "Tank", "Tee", "Top", "Turtleneck",
    "Capris", "Chinos", "Culottes", "Cutoffs", "Gauchos", "Jeans", "Jeggings", "Jodhpurs", "Joggers", "Leggings",
    "Sarong", "Shorts", "Skirt", "Sweatpants", "Sweatshorts", "Trunks", "Caftan", "Cape", "Coat", "Coverup",
    "Dress", "Jumpsuit", "Kaftan", "Kimono", "Nightdress", "Onesie", "Robe", "Romper", "Shirtdress", "Sundress",
    "Shoes", "Accessory",
]
assert len(CATEGORY_NAMES) == MAX_CATEGORY + 1

SLOT_WORDS = {
    "top": ["top", "tops", "shirt", "shirts", "tee", "tees", "t-shirt", "blouse", "sweater", "sweaters", "knit", "knitwear"],
    "bottom": ["bottom", "bottoms", "pants", "trousers", "jeans", "chinos", "shorts", "skirt", "skirts", "leggings"],
    "outer": ["outer", "outerwear", "jacket", "jackets", "coat", "coats", "blazer", "blazers", "layer", "layers"],
    "full": ["dress", "dresses", "jumpsuit", "jumpsuits", "romper", "full"],
    "shoes": ["shoe", "shoes", "sneakers", "sneaker", "boots", "boot", "trainers", "heels", "loafers", "sandals", "footwear"],
    "accessory": ["accessory", "accessories", "belt", "belts", "bag", "bags", "hat", "hats", "scarf", "scarves", "watch", "jewelry", "jewellery", "sunglasses"],
}

# Product-name keywords -> category index, most specific first
_KEYWORD_CATEGORIES: list[tuple[str, int]] = [
    (r"dress shirt", 4), (r"shirt\s*dress", 48), (r"sun\s*dress", 49), (r"night\s*(dress|gown)", 44), (r"jumpsuit|overall", 41),
    (r"romper|playsuit", 47), (r"kaftan", 42), (r"caftan", 36), (r"kimono", 43), (r"onesie", 45), (r"robe", 46),
    (r"dress|gown", 40),
    (r"sneaker|trainer|shoe|boot|loafer|heel|sandal|slipper|mule|pump|oxfords\b|derby|brogue|espadrille|flip[- ]?flop|clog", 50),
    (r"belt|bag|tote|purse|wallet|hat\b|cap\b|beanie|scarf|scarves|glove|watch|sunglass|necklace|bracelet|earring|ring\b|tie\b|backpack|socks?\b|jewel", 51),
    (r"anorak", 0), (r"blazer|suit jacket|sport coat", 1), (r"bomber", 3), (r"cardigan", 5), (r"parka", 12),
    (r"peacoat|pea coat", 13), (r"poncho", 14), (r"cape\b", 37), (r"coat|trench|overcoat", 38),
    (r"jacket|windbreaker|gilet|vest\b|puffer|shacket", 10),
    (r"blouse", 2), (r"button[- ]?down|oxford shirt|dress shirt", 4), (r"flannel", 6), (r"halter", 7),
    (r"henley", 8), (r"hoodie|hooded|sweatshirt|crewneck sweat", 9), (r"jersey", 11),
    (r"turtleneck|roll[- ]?neck|mock neck", 19), (r"sweater|jumper|pullover|knit", 15), (r"tank|cami|singlet", 16),
    (r"t-shirt|tee\b|tees\b|tshirt", 17),
    (r"capri", 20), (r"chino", 21), (r"culotte", 22), (r"cutoff", 23), (r"gaucho", 24), (r"jegging", 26),
    (r"jean|denim pant|denim trouser", 25), (r"jodhpur", 27), (r"jogger|track ?pant", 28), (r"legging", 29),
    (r"sarong", 30), (r"sweatshort", 34), (r"sweatpant", 33), (r"skirt", 32), (r"short", 31),
    (r"trouser|pant|slacks", 21), (r"swim trunk|trunks", 35),
    (r"shirt|polo|top\b|bodysuit|crop", 18),
]
_KEYWORD_PATTERNS = [(re.compile(rf"\b(?:{pattern})", re.IGNORECASE), category) for pattern, category in _KEYWORD_CATEGORIES]

COLOR_WORDS = [
    "off-white", "light blue", "dark blue", "navy", "black", "white", "ivory", "cream", "beige", "tan", "camel",
    "brown", "chocolate", "grey", "gray", "charcoal", "silver", "gold", "red", "burgundy", "maroon", "wine", "pink",
    "rose", "blush", "orange", "rust", "coral", "yellow", "mustard", "green", "olive", "khaki", "sage", "mint",
    "teal", "turquoise", "blue", "indigo", "denim", "cobalt", "purple", "lilac", "lavender", "plum", "stone",
    "ecru", "multicolor", "floral", "striped",
]
_COLOR_PATTERN = re.compile(r"\b(" + "|".join(re.escape(word) for word in COLOR_WORDS) + r")\b", re.IGNORECASE)


def category_name(category) -> str:
    try:
        return CATEGORY_NAMES[int(category)]
    except (TypeError, ValueError, IndexError):
        return "Uncategorized"


def guess_category(text: str | None) -> int | None:
    """Best category index for a product name, or None when nothing fits."""
    if not text:
        return None
    for pattern, category in _KEYWORD_PATTERNS:
        if pattern.search(text):
            return category
    return None


def category_from_label(label) -> int | None:
    """Accepts a category index or name (as models tend to answer) and returns the index."""
    if label is None or label == "":
        return None
    if isinstance(label, bool):
        return None
    if isinstance(label, (int, float)):
        value = int(label)
        return value if 0 <= value <= MAX_CATEGORY else None
    text = str(label).strip()
    if text.isdigit():
        return category_from_label(int(text))
    for index, name in enumerate(CATEGORY_NAMES):
        if name.lower() == text.lower():
            return index
    return guess_category(text)


def guess_color(text: str | None) -> str | None:
    if not text:
        return None
    match = _COLOR_PATTERN.search(text)
    return match.group(1).lower() if match else None


def slot_of(category) -> str | None:
    return slot_for_category(category)


def slot_from_text(text: str) -> str | None:
    words = set(re.findall(r"[a-z\-]+", text.lower()))
    for slot, slot_words in SLOT_WORDS.items():
        if words & set(slot_words):
            return slot
    return None
