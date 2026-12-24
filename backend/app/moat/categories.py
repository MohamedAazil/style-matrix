"""Readable names for the classifier's category indexes (mirrors frontend/src/lib/categories.ts)."""
# One list for the whole backend; see app/assistant/catalog.py
from app.assistant.catalog import CATEGORY_NAMES
from app.outfit_rules import slot_for_category


def category_name(category) -> str:
    try:
        return CATEGORY_NAMES[int(category)]
    except (TypeError, ValueError, IndexError):
        return "Uncategorized"


def describe_category(category) -> dict:
    return {"category": str(category), "name": category_name(category), "slot": slot_for_category(category)}
