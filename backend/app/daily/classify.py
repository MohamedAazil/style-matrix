"""Works out what to wear to a calendar event: an occasion and a dress code.

The language model does it when one is configured. The mock answers with
keyword rules, so the demo classifies events sensibly without any key.
"""
import json
import logging
import re

from app.providers import llm

logger = logging.getLogger(__name__)

TASK = "classify_event"

OCCASIONS = ("work", "interview", "formal", "wedding", "party", "date", "dinner", "sport", "outdoor", "travel", "casual")
DRESS_CODES = ("casual", "smart casual", "business", "cocktail", "formal", "athletic")

# (pattern, occasion, dress code), first match wins, so the most specific come first
OCCASION_RULES = [
    (r"interview", "interview", "business"),
    (r"wedding|bridal|bride|groom", "wedding", "formal"),
    (r"gala|black tie|award|opera|ball\b", "formal", "formal"),
    (r"pitch|client|board|presentation|conference|investor|keynote", "work", "business"),
    (r"gym|run\b|running|yoga|workout|pilates|tennis|football|soccer|training|swim|cycling|spin", "sport", "athletic"),
    (r"birthday|party|cocktail|drinks|club\b|nightclub|bar\b|rooftop|celebration", "party", "cocktail"),
    (r"date\b|date night|anniversary|romantic", "date", "smart casual"),
    (r"dinner|restaurant|brunch|lunch|trattoria|bistro", "dinner", "smart casual"),
    (r"hike|hiking|trail|picnic|beach|camping|park\b|walk\b", "outdoor", "casual"),
    (r"flight|airport|train\b|road trip|travel", "travel", "casual"),
    (r"meeting|standup|stand-up|sync\b|1:1|one-on-one|office|review|workshop|work\b|team|offsite|retro", "work", "smart casual"),
    (r"gallery|museum|theatre|theater|concert|opening|show\b|exhibition", "casual", "smart casual"),
]
# An explicit dress code in the title or notes beats the occasion's usual one
DRESS_CODE_RULES = [
    (r"semi-formal|semi formal|cocktail", "cocktail"),
    (r"black tie|white tie|formal attire|formal\b", "formal"),
    (r"business casual|smart casual", "smart casual"),
    (r"business attire|suit\b", "business"),
    (r"casual\b", "casual"),
]

SYSTEM_PROMPT = (
    "You classify calendar events to help choose an outfit. Answer with JSON only: "
    '{"occasion": one of ' + json.dumps(list(OCCASIONS)) + ', "dress_code": one of ' + json.dumps(list(DRESS_CODES)) + "}."
)


def _search(pattern: str, text: str) -> bool:
    return re.search(r"\b(?:" + pattern + r")", text) is not None


def classify_by_rules(title: str, description: str | None = None, location: str | None = None) -> dict:
    text = " ".join(part for part in (title, description, location) if part).lower()
    occasion, dress_code = "casual", "casual"
    # Rules check the title first, so a location like "Office" doesn't outvote "Dinner"
    for haystack in (title.lower(), text):
        match = next(((occ, code) for pattern, occ, code in OCCASION_RULES if _search(pattern, haystack)), None)
        if match:
            occasion, dress_code = match
            break
    for pattern, code in DRESS_CODE_RULES:
        if _search(pattern, text):
            dress_code = code
            break
    return {"occasion": occasion, "dress_code": dress_code}


def _event_text(title: str, description: str | None, location: str | None) -> str:
    lines = [f"Title: {title}"]
    if location:
        lines.append(f"Location: {location}")
    if description:
        lines.append(f"Notes: {description[:500]}")
    return "\n".join(lines)


def _parse_fields(text: str) -> dict:
    values = {}
    for line in text.splitlines():
        key, _, value = line.partition(":")
        values[key.strip().lower()] = value.strip()
    return values


def _mock_classify(request: llm.MockRequest) -> llm.LLMResult:
    fields = _parse_fields(request.last_user_text())
    result = classify_by_rules(fields.get("title", ""), fields.get("notes"), fields.get("location"))
    return llm.mock_result(text=json.dumps(result))


llm.register_mock_handler(TASK, _mock_classify)


def classify_event(title: str, description: str | None = None, location: str | None = None) -> tuple[dict, str]:
    """({"occasion", "dress_code"}, "llm" | "rules"). Never raises: anything odd falls back to the rules."""
    rules = classify_by_rules(title, description, location)
    try:
        data, result = llm.chat_json(
            [{"role": "user", "content": _event_text(title, description, location)}],
            system=SYSTEM_PROMPT, task=TASK, max_tokens=100,
        )
    except Exception:
        logger.exception("Event classification failed")
        return rules, "rules"
    if result.provider == "mock" or not isinstance(data, dict):
        return rules, "rules"
    occasion = str(data.get("occasion", "")).strip().lower()
    dress_code = str(data.get("dress_code", "")).strip().lower()
    return {
        "occasion": occasion if occasion in OCCASIONS else rules["occasion"],
        "dress_code": dress_code if dress_code in DRESS_CODES else rules["dress_code"],
    }, "llm"


# Text prompts for the outfit engine
OCCASION_PROMPTS = {
    "work": "a polished outfit for the office",
    "interview": "a sharp professional outfit for a job interview",
    "formal": "an elegant formal outfit",
    "wedding": "an elegant outfit for a wedding guest",
    "party": "a stylish party outfit",
    "date": "a stylish date night outfit",
    "dinner": "a smart casual outfit for dinner",
    "sport": "a comfortable athletic outfit",
    "outdoor": "a comfortable casual outfit for the outdoors",
    "travel": "a comfortable outfit for travelling",
    "casual": "a relaxed casual everyday outfit",
}

# Which event sets the tone of a day, most dressy first
OCCASION_PRIORITY = ("wedding", "formal", "interview", "work", "party", "date", "dinner", "outdoor", "sport", "travel", "casual")


def prompt_for(occasion: str | None, dress_code: str | None) -> str:
    prompt = OCCASION_PROMPTS.get(occasion or "casual", OCCASION_PROMPTS["casual"])
    if dress_code and dress_code not in ("casual",) and dress_code not in prompt:
        prompt += f", {dress_code} dress code"
    return prompt
