"""The chat stylist: a tool-using assistant that knows the user's wardrobe.

Every turn runs through the provider-agnostic LLM adapter (app.providers.llm).
With the mock provider, `mock_stylist` picks tools with simple intent rules and
writes the answer from their results, so the demo behaves like the live model:
the same tools run and the same data comes back.

Assistant text cites wardrobe items as [item:ID]; the frontend turns those into
inline chips, and the cited ids are stored on the message for thumbnails.
"""
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import services, weather as weather_api
from app.assistant.catalog import SLOT_WORDS, category_name, slot_from_text, slot_of
from app.models import ChatConversation, ChatMessage, ClothingItem, User, UserSettings, utcnow
from app.outfit_rules import SLOT_CATEGORIES, WASH_DAYS
from app.providers import llm
from app.wardrobe_ops import record_wear

logger = logging.getLogger(__name__)

TASK = "chat_stylist"
MAX_MESSAGE_CHARS = 2000
HISTORY_MESSAGES = 16
MAX_TOOL_STEPS = 6
SEARCH_LIMIT = 8
MAX_OUTFITS = 3
MAX_WEAR_ITEMS = 10
TITLE_CHARS = 60
CITATION = re.compile(r"\[item:(\d+)\]")
SLOTS = list(SLOT_CATEGORIES)
# Order pieces read in when an outfit is described
OUTFIT_SLOT_ORDER = ["top", "fullbody", "bottom", "outer", "shoes", "accessory"]

TOOL_LABELS = {
    "search_wardrobe": "Searching your wardrobe",
    "suggest_outfits": "Putting outfits together",
    "log_wear": "Logging what you wore",
    "get_weather": "Checking the weather",
    "get_wear_stats": "Looking at your wear history",
}

TOOLS = [
    llm.Tool(
        name="search_wardrobe",
        description=(
            "Search the user's wardrobe. Matches words against item names, colours, brands and categories. "
            "Leave query empty to list a whole slot. Returns items with id, name, category, slot, colour, "
            "whether it is in the laundry, and how often it has been worn."
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Words to match, e.g. 'navy', 'linen shirt'."},
                "slot": {"type": "string", "enum": SLOTS, "description": "Only items for this outfit slot."},
                "color": {"type": "string", "description": "Only items whose colour contains this word."},
                "include_laundry": {"type": "boolean", "description": "Include items still in the wash (default true)."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20},
            },
        },
    ),
    llm.Tool(
        name="suggest_outfits",
        description=(
            "Build complete outfits from the user's clean clothes for a request such as 'smart casual dinner' "
            "or 'rainy commute'. Uses the current weather automatically when known. Returns up to 3 outfits "
            "with their item ids, best first."
        ),
        parameters={
            "type": "object",
            "properties": {"prompt": {"type": "string", "description": "The occasion, mood or style asked for."}},
            "required": ["prompt"],
        },
    ),
    llm.Tool(
        name="log_wear",
        description=(
            "Record that the user wore these items today (they then go to the laundry for a few days). "
            "Only call this when the user clearly says they wore or are wearing specific items."
        ),
        parameters={
            "type": "object",
            "properties": {"item_ids": {"type": "array", "items": {"type": "integer"}, "minItems": 1}},
            "required": ["item_ids"],
        },
    ),
    llm.Tool(
        name="get_weather",
        description="Current temperature (Celsius) and condition where the user is, when a location is known.",
        parameters={"type": "object", "properties": {}},
    ),
    llm.Tool(
        name="get_wear_stats",
        description=(
            "Wear statistics: total wears, most and least worn items, items never worn, best cost per wear, "
            "and how many items are in the laundry."
        ),
        parameters={"type": "object", "properties": {}},
    ),
]


# --- Wardrobe snapshot ------------------------------------------------------

def _wardrobe_rows(db: Session, user_db_id: int) -> list[dict]:
    rows = db.execute(text("""
            SELECT c.id, c.name, c.category, c.color, c.brand, c.image_url, c.price, c.last_worn_date,
                   (c.last_worn_date IS NOT NULL
                    AND c.last_worn_date > NOW() - make_interval(days => :wash_days)) AS in_wash,
                   COUNT(w.id) AS wear_count
            FROM clothing_items c
            LEFT JOIN wear_events w ON w.item_id = c.id
            WHERE c.user_id = :user_id AND c.resale_status IS DISTINCT FROM 'sold'
            GROUP BY c.id
            ORDER BY c.id
        """), {"user_id": user_db_id, "wash_days": WASH_DAYS}).mappings().all()
    return [dict(row) for row in rows]


def display_name(row) -> str:
    name = (row.get("name") if isinstance(row, dict) else row.name) or ""
    if name.strip():
        return name.strip()
    color = (row.get("color") if isinstance(row, dict) else row.color) or ""
    category = row.get("category") if isinstance(row, dict) else row.category
    return f"{color} {category_name(category)}".strip()


def _summary(row: dict) -> dict:
    last_worn = row.get("last_worn_date")
    return {
        "id": row["id"],
        "name": display_name(row),
        "category": category_name(row["category"]),
        "slot": slot_of(row["category"]),
        "color": row.get("color"),
        "brand": row.get("brand"),
        "in_laundry": bool(row.get("in_wash")),
        "wear_count": int(row.get("wear_count") or 0),
        "last_worn": last_worn.date().isoformat() if last_worn else None,
    }


_STOP_WORDS = {
    "a", "an", "the", "my", "me", "i", "do", "have", "any", "show", "find", "list", "search", "how", "many",
    "which", "what", "is", "are", "there", "of", "in", "for", "please", "own", "got", "some", "all", "with",
    "can", "you", "to", "and", "or", "that", "this", "it", "items", "item", "clothes", "wardrobe", "pieces",
}


def _tokens(value: str) -> list[str]:
    return [word for word in re.findall(r"[a-z0-9\-]+", (value or "").lower()) if word not in _STOP_WORDS]


def _match_score(row: dict, tokens: list[str]) -> int:
    slot = slot_of(row["category"]) or ""
    haystack = " ".join(str(part or "") for part in (
        row.get("name"), row.get("color"), row.get("brand"), category_name(row["category"]),
    )).lower()
    slot_words = set(SLOT_WORDS.get(slot, []))
    score = 0
    for token in tokens:
        singular = token[:-1] if token.endswith("s") and len(token) > 3 else token
        if singular in haystack or token in haystack:
            score += 2
        elif token in slot_words or singular in slot_words:
            score += 1
    return score


# --- Turn context and tools -------------------------------------------------

@dataclass
class StylistContext:
    db: Session
    user: User
    request_weather: dict | None = None
    on_event: Callable[[str, dict], None] | None = None
    weather: dict | None = None
    _rows: list[dict] | None = None
    worn: list[dict] = field(default_factory=list)

    @property
    def rows(self) -> list[dict]:
        if self._rows is None:
            self._rows = _wardrobe_rows(self.db, self.user.id)
        return self._rows

    def refresh(self):
        self._rows = None

    def row(self, item_id: int) -> dict | None:
        return next((row for row in self.rows if row["id"] == item_id), None)

    @property
    def settings(self) -> UserSettings | None:
        return self.db.query(UserSettings).filter(UserSettings.user_id == self.user.id).first()

    def personalize(self) -> bool:
        settings = self.settings
        return True if settings is None else bool(settings.personalization_enabled)

    # Tools ------------------------------------------------------------------

    def search_wardrobe(self, args: dict) -> dict:
        query = str(args.get("query") or "")
        slot = args.get("slot") if args.get("slot") in SLOT_CATEGORIES else None
        color = str(args.get("color") or "").lower().strip()
        include_laundry = args.get("include_laundry", True) is not False
        try:
            limit = max(1, min(int(args.get("limit") or SEARCH_LIMIT), 20))
        except (TypeError, ValueError):
            limit = SEARCH_LIMIT

        rows = self.rows
        if slot:
            rows = [row for row in rows if slot_of(row["category"]) == slot]
        if color:
            rows = [row for row in rows if color in (row.get("color") or "").lower() or color in (row.get("name") or "").lower()]
        if not include_laundry:
            rows = [row for row in rows if not row.get("in_wash")]

        tokens = _tokens(query)
        if tokens:
            scored = [(score, row) for row in rows if (score := _match_score(row, tokens)) > 0]
            scored.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
            rows = [row for _, row in scored]
        return {
            "query": query,
            "slot": slot,
            "count": len(rows),
            "items": [_summary(row) for row in rows[:limit]],
            "wardrobe_size": len(self.rows),
        }

    def get_weather(self, args: dict) -> dict:
        if self.weather is not None:
            return self.weather
        if self.request_weather and self.request_weather.get("temperature") is not None:
            self.weather = {
                "available": True,
                "source": "device",
                "temperature": float(self.request_weather["temperature"]),
                "condition": self.request_weather.get("condition") or "cloudy",
            }
            return self.weather
        settings = self.settings
        if settings is not None and settings.latitude is not None and settings.longitude is not None:
            try:
                current = weather_api.current_weather(settings.latitude, settings.longitude)
            except weather_api.WeatherError as error:
                logger.warning("Weather lookup failed: %s", error)
                return {"available": False, "message": "The weather service did not answer."}
            self.weather = {"available": True, "source": "saved location", "location": settings.location_name, **current}
            return self.weather
        return {"available": False, "message": "No location is known. Allow location access to use the weather."}

    def _weather_for_suggestions(self) -> dict | None:
        current = self.weather or self.get_weather({})
        if not current.get("available"):
            return None
        return {"temperature": current.get("temperature"), "condition": current.get("condition")}

    def suggest_outfits(self, args: dict) -> dict:
        prompt = str(args.get("prompt") or "").strip()[:300]
        outfits = services.suggest_outfit_from_text(
            prompt=prompt,
            db=self.db,
            user_id=self.user.user_id,
            weather=self._weather_for_suggestions(),
            personalize=self.personalize(),
        ) or []
        results = []
        for outfit in outfits[:MAX_OUTFITS]:
            pieces = outfit.get("outfit") or {}
            ordered = sorted(pieces.items(), key=lambda pair: OUTFIT_SLOT_ORDER.index(pair[0]) if pair[0] in OUTFIT_SLOT_ORDER else 99)
            items = []
            for slot, piece in ordered:
                row = self.row(piece.get("id"))
                items.append({"id": piece.get("id"), "slot": slot, "name": display_name(row) if row else f"Item {piece.get('id')}"})
            results.append({
                "score": round(float(outfit.get("score") or 0), 3),
                "item_ids": [item["id"] for item in items],
                "items": items,
            })
        return {"prompt": prompt, "weather": self._weather_for_suggestions(), "outfits": results}

    def log_wear(self, args: dict) -> dict:
        raw = args.get("item_ids") or []
        if not isinstance(raw, list):
            raw = [raw]
        try:
            item_ids = list(dict.fromkeys(int(value) for value in raw))[:MAX_WEAR_ITEMS]
        except (TypeError, ValueError):
            raise ValueError("item_ids must be numbers")
        try:
            outfit_key = record_wear(self.db, self.user.id, item_ids)
        except HTTPException as error:
            self.db.rollback()
            raise ValueError(error.detail)
        self.refresh()
        logged = {"logged": True, "outfit_key": outfit_key, "item_ids": item_ids,
                  "items": [{"id": item_id, "name": display_name(self.row(item_id))} for item_id in item_ids if self.row(item_id)],
                  "laundry_days": WASH_DAYS}
        self.worn.append(logged)
        return logged

    def get_wear_stats(self, args: dict) -> dict:
        rows = self.rows
        worn = sorted((row for row in rows if row["wear_count"]), key=lambda row: (-row["wear_count"], row["id"]))
        never = [row for row in rows if not row["wear_count"]]
        priced = sorted(
            (row for row in worn if row.get("price")),
            key=lambda row: row["price"] / row["wear_count"],
        )
        by_slot = {slot: 0 for slot in SLOT_CATEGORIES}
        for row in rows:
            slot = slot_of(row["category"])
            if slot:
                by_slot[slot] += 1
        return {
            "total_items": len(rows),
            "total_wears": sum(row["wear_count"] for row in rows),
            "in_laundry": sum(1 for row in rows if row.get("in_wash")),
            "by_slot": by_slot,
            "most_worn": [_summary(row) for row in worn[:5]],
            "least_worn": [_summary(row) for row in list(reversed(worn))[:5]],
            "never_worn_count": len(never),
            "never_worn": [_summary(row) for row in never[:5]],
            "best_cost_per_wear": [
                {**_summary(row), "cost_per_wear": round(row["price"] / row["wear_count"], 2)} for row in priced[:3]
            ],
        }

    def handlers(self) -> dict[str, Callable[[dict], Any]]:
        tools = {
            "search_wardrobe": self.search_wardrobe,
            "suggest_outfits": self.suggest_outfits,
            "log_wear": self.log_wear,
            "get_weather": self.get_weather,
            "get_wear_stats": self.get_wear_stats,
        }

        def wrap(name, handler):
            def run(arguments: dict):
                if self.on_event:
                    self.on_event("tool", {"name": name, "label": TOOL_LABELS.get(name, name)})
                return handler(arguments or {})
            return run

        return {name: wrap(name, handler) for name, handler in tools.items()}


def system_prompt(ctx: StylistContext) -> str:
    rows = ctx.rows
    by_slot = {slot: 0 for slot in SLOT_CATEGORIES}
    for row in rows:
        slot = slot_of(row["category"])
        if slot:
            by_slot[slot] += 1
    counts = ", ".join(f"{count} {slot}" for slot, count in by_slot.items())
    return (
        "You are the personal stylist inside Style Matrix, a wardrobe app. You help the user decide what to wear "
        "using only clothes they own. Use the tools to look things up: never invent items or ids.\n"
        "- Refer to every wardrobe item you mention as [item:ID] (for example [item:12]); the app shows it as a "
        "thumbnail. Do not write item ids any other way.\n"
        "- For outfit requests call suggest_outfits; it already accounts for the weather when a location is known.\n"
        "- Call log_wear only when the user clearly says they wore or are wearing specific items.\n"
        "- Keep answers short and friendly: at most about 120 words, plain sentences or a short list.\n"
        f"Today is {date.today().isoformat()}. The wardrobe has {len(rows)} items ({counts}). "
        f"Worn items stay in the laundry for {WASH_DAYS} days."
    )


# --- Mock stylist -----------------------------------------------------------

_LOG_INTENT = re.compile(r"\b(wore|log|logged|i'?m wearing|im wearing|i am wearing|mark(ed)? .*\bworn)\b")
_STATS_INTENT = re.compile(r"most worn|least worn|never\b.{0,12}\bworn|haven'?t\b.{0,12}\bworn|not\b.{0,12}\bworn|stats|statistic|how often|"
                           r"cost per wear|underused|forgotten|wear count|insight|wear history")
_SEARCH_INTENT = re.compile(r"\b(do i (have|own)|show( me)?|find|list|search|how many|which .* do i)\b")
_OUTFIT_INTENT = re.compile(r"\b(outfit|wear|dress|style|look|pair|match|go with|put together|date|wedding|"
                            r"interview|office|work|dinner|party|brunch|meeting|gym|travel|trip|weekend)\b")
_WEATHER_INTENT = re.compile(r"weather|rain|raining|cold|hot|warm|chilly|snow|temperature|umbrella|forecast|sunny")
_GREETING = re.compile(r"^\s*(hi|hello|hey|yo|thanks|thank you|help|what can you do)\b")
_ID_PATTERN = re.compile(r"(?:#|\bitem[: ]?)(\d+)")


def _intent(message: str) -> str:
    lowered = message.lower()
    if _LOG_INTENT.search(lowered):
        return "log"
    if _STATS_INTENT.search(lowered):
        return "stats"
    if _SEARCH_INTENT.search(lowered) and not re.search(r"\b(outfit|should i wear|what to wear)\b", lowered):
        return "search"
    if _GREETING.search(lowered) and len(lowered) < 40:
        return "greeting"
    if _WEATHER_INTENT.search(lowered) and not _OUTFIT_INTENT.search(lowered):
        return "weather"
    return "outfit"


def _results(request: llm.MockRequest) -> dict[str, dict]:
    """The latest result of each tool since the user's message."""
    found = {}
    for message in request.tool_results():
        try:
            found[message["name"]] = json.loads(message.get("content") or "{}")
        except ValueError:
            found[message["name"]] = {}
    return found


def mock_stylist(request: llm.MockRequest) -> llm.LLMResult:
    message = request.last_user_text()
    intent = _intent(message)
    results = _results(request)

    if not results:
        if intent == "greeting":
            return llm.mock_result(text=HELP_TEXT)
        if intent == "log":
            ids = [int(value) for value in _ID_PATTERN.findall(message)]
            if ids:
                return llm.mock_result(tool_calls=[llm.tool_call("log_wear", {"item_ids": ids})])
            return llm.mock_result(tool_calls=[llm.tool_call("search_wardrobe", {"query": message})])
        if intent == "stats":
            return llm.mock_result(tool_calls=[llm.tool_call("get_wear_stats")])
        if intent == "search":
            return llm.mock_result(tool_calls=[llm.tool_call("search_wardrobe", {"query": message, "slot": slot_from_text(message)})])
        if intent == "weather":
            return llm.mock_result(tool_calls=[llm.tool_call("get_weather")])
        return llm.mock_result(tool_calls=[llm.tool_call("get_weather"), llm.tool_call("suggest_outfits", {"prompt": message})])

    if intent == "weather" and "get_weather" in results and "suggest_outfits" not in results:
        current = results["get_weather"]
        prompt = "an everyday outfit"
        if current.get("available"):
            prompt = f"an outfit for {current.get('condition')} weather around {round(current.get('temperature', 0))}°C"
        return llm.mock_result(tool_calls=[llm.tool_call("suggest_outfits", {"prompt": prompt})])

    runs = [{"name": name, "result": result} for name, result in results.items()]
    return llm.mock_result(text=compose_answer(runs, message))


HELP_TEXT = (
    "Hi! I'm your stylist. I know every piece in your wardrobe, so try asking:\n"
    "- \"What should I wear to dinner tonight?\"\n"
    "- \"Do I have anything navy?\"\n"
    "- \"What haven't I worn in a while?\"\n"
    "- \"I wore #3 and #7 today\" to log an outfit."
)


def _cite(items: list[dict]) -> str:
    cited = [f"[item:{item['id']}]" for item in items if item.get("id") is not None]
    if len(cited) <= 1:
        return "".join(cited)
    return ", ".join(cited[:-1]) + " and " + cited[-1]


def _weather_phrase(current: dict | None) -> str:
    if not current or current.get("temperature") is None:
        return ""
    temperature = round(current["temperature"])
    condition = current.get("condition")
    return f" for {temperature}°C and {condition}" if condition else f" for {temperature}°C"


def compose_answer(runs: list[dict], message: str = "") -> str:
    """Plain-language answer from tool results: the mock's reply, and the fallback when a
    live model stops without writing one."""
    by_name = {run["name"]: run["result"] for run in runs}
    parts: list[str] = []

    for name, result in by_name.items():
        if isinstance(result, dict) and result.get("error"):
            parts.append(f"I couldn't finish that ({TOOL_LABELS.get(name, name).lower()}): {result['error']}.")

    worn = by_name.get("log_wear")
    if isinstance(worn, dict) and worn.get("logged"):
        parts.append(
            f"Logged {_cite(worn.get('items') or [])} as worn today. They'll sit in the laundry for "
            f"{worn.get('laundry_days', WASH_DAYS)} days; tap Undo if that was a mistake."
        )

    suggestion = by_name.get("suggest_outfits")
    if isinstance(suggestion, dict) and not suggestion.get("error"):
        outfits = suggestion.get("outfits") or []
        phrase = _weather_phrase(by_name.get("get_weather") or suggestion.get("weather"))
        if outfits:
            parts.append(f"Here's what I'd wear{phrase}: {_cite(outfits[0]['items'])}.")
            if len(outfits) > 1:
                parts.append(f"Another option: {_cite(outfits[1]['items'])}.")
            parts.append("Tap Wear this to log it, or save it for later.")
        else:
            parts.append(
                "I couldn't build a full outfit from your clean clothes. Add a few tops and bottoms with photos, "
                "or wash something that's in the laundry."
            )
    elif isinstance(by_name.get("get_weather"), dict) and "suggest_outfits" not in by_name:
        current = by_name["get_weather"]
        if current.get("available"):
            parts.append(f"It's {round(current['temperature'])}°C and {current.get('condition')} right now.")
        else:
            parts.append(current.get("message") or "I don't know the weather where you are.")

    search = by_name.get("search_wardrobe")
    if isinstance(search, dict) and not search.get("error"):
        items = search.get("items") or []
        if "log_wear" not in by_name and _intent(message) == "log":
            if items:
                parts.append(
                    f"Which of these did you wear? {_cite(items[:6])}. Reply with their numbers, "
                    f"for example \"I wore #{items[0]['id']}\"."
                )
            else:
                parts.append("Tell me the item numbers you wore, for example \"I wore #3 and #7\".")
        elif items:
            count = search.get("count", len(items))
            noun = "piece" if count == 1 else "pieces"
            more = f" (showing {len(items)})" if count > len(items) else ""
            parts.append(f"You have {count} matching {noun}{more}: {_cite(items)}.")
            laundry = [item for item in items if item.get("in_laundry")]
            if laundry:
                parts.append(f"{_cite(laundry)} {'is' if len(laundry) == 1 else 'are'} in the laundry right now.")
        else:
            parts.append(
                "I couldn't find anything like that in your wardrobe."
                if search.get("wardrobe_size") else "Your wardrobe is empty so far. Upload a few photos or import an order to get started."
            )

    stats = by_name.get("get_wear_stats")
    if isinstance(stats, dict) and not stats.get("error"):
        if not stats.get("total_items"):
            parts.append("Your wardrobe is empty so far, so there's nothing to count yet.")
        else:
            parts.append(f"You've logged {stats['total_wears']} wears across {stats['total_items']} pieces.")
            if stats.get("most_worn"):
                top = stats["most_worn"][0]
                parts.append(f"Your most worn piece is [item:{top['id']}] ({top['wear_count']}×).")
            if stats.get("never_worn"):
                parts.append(
                    f"{stats['never_worn_count']} never worn yet, like {_cite(stats['never_worn'][:3])}. "
                    "Try building an outfit around one of them this week."
                )
            if stats.get("best_cost_per_wear"):
                best = stats["best_cost_per_wear"][0]
                parts.append(f"Best value: [item:{best['id']}] at {best['cost_per_wear']:.2f} per wear.")

    if not parts:
        return "Here's what I found."
    return " ".join(parts) if len(parts) < 4 else "\n\n".join(parts)


llm.register_mock_handler(TASK, mock_stylist)


# --- Conversations ----------------------------------------------------------

def _history(conversation: ChatConversation) -> list[dict]:
    """Earlier user messages and final answers. Tool traffic stays out: the answers cite item ids."""
    history = []
    for message in conversation.messages:
        if message.role == "user" and message.content:
            history.append({"role": "user", "content": message.content})
        elif message.role == "assistant" and message.content and not message.tool_calls:
            history.append({"role": "assistant", "content": message.content})
    history = history[-HISTORY_MESSAGES:]
    while history and history[0]["role"] != "user":
        history.pop(0)
    return history


def _owned_ids(db: Session, user_db_id: int, ids) -> list[int]:
    wanted = []
    for value in ids or []:
        try:
            number = int(value)
        except (TypeError, ValueError):
            continue
        if number not in wanted:
            wanted.append(number)
    if not wanted:
        return []
    owned = {row[0] for row in db.query(ClothingItem.id).filter(ClothingItem.id.in_(wanted), ClothingItem.user_id == user_db_id)}
    return [item_id for item_id in wanted if item_id in owned]


def _referenced_items(tool_runs: list[dict]) -> list[int]:
    ids: list[int] = []
    for run in tool_runs:
        result = run.get("result") or {}
        if not isinstance(result, dict):
            continue
        if run["name"] == "search_wardrobe":
            ids += [item["id"] for item in (result.get("items") or [])[:6]]
        elif run["name"] == "get_wear_stats":
            ids += [item["id"] for item in (result.get("most_worn") or [])[:3]]
            ids += [item["id"] for item in (result.get("never_worn") or [])[:3]]
        elif run["name"] == "log_wear" and result.get("logged"):
            ids += result.get("item_ids") or []
    return ids


def run_turn(db: Session, user: User, conversation: ChatConversation, content: str,
             request_weather: dict | None = None, on_event: Callable[[str, dict], None] | None = None) -> dict:
    """Saves the user's message, runs the stylist and saves its reply. Returns the reply as sent to the app."""
    content = content.strip()[:MAX_MESSAGE_CHARS]
    history = _history(conversation)
    db.add(ChatMessage(conversation_id=conversation.id, role="user", content=content))
    if not conversation.title:
        conversation.title = content[:TITLE_CHARS].rstrip() + ("…" if len(content) > TITLE_CHARS else "")
    db.commit()

    ctx = StylistContext(db=db, user=user, request_weather=request_weather, on_event=on_event)
    loop = llm.run_tool_loop(
        history + [{"role": "user", "content": content}],
        TOOLS,
        ctx.handlers(),
        system=system_prompt(ctx),
        task=TASK,
        max_steps=MAX_TOOL_STEPS,
        fallback_to_mock=True,
    )

    rows = []
    for message in loop.new_messages:
        if message["role"] == "assistant":
            rows.append(ChatMessage(conversation_id=conversation.id, role="assistant",
                                    content=message.get("content") or "", tool_calls=message.get("tool_calls") or None))
        elif message["role"] == "tool":
            rows.append(ChatMessage(conversation_id=conversation.id, role="tool", content=message.get("content"),
                                    tool_call_id=message.get("tool_call_id"), tool_name=message.get("name")))
    db.add_all(rows)

    last = loop.new_messages[-1] if loop.new_messages else None
    answered = last is not None and last["role"] == "assistant" and not last.get("tool_calls")
    answer = (loop.text or "").strip() if answered else ""
    if not answer:
        answer = compose_answer(loop.tool_runs, content)

    cited = _owned_ids(db, user.id, CITATION.findall(answer))
    item_ids = cited or _owned_ids(db, user.id, _referenced_items(loop.tool_runs))

    outfits = []
    suggestion = next((run["result"] for run in reversed(loop.tool_runs) if run["name"] == "suggest_outfits"), None)
    if isinstance(suggestion, dict):
        for outfit in suggestion.get("outfits") or []:
            ids = _owned_ids(db, user.id, outfit.get("item_ids"))
            if ids:
                outfits.append({"kind": "suggestion", "item_ids": ids, "score": outfit.get("score")})
    for worn in ctx.worn:
        outfits.append({"kind": "worn", "item_ids": worn["item_ids"], "score": None, "outfit_key": worn["outfit_key"]})

    tools_used = list(dict.fromkeys(run["name"] for run in loop.tool_runs))
    if answered:
        final = rows[-1]
    else:
        final = ChatMessage(conversation_id=conversation.id, role="assistant")
        db.add(final)
    final.content = answer
    final.item_ids = item_ids or None
    final.outfits = outfits or None
    conversation.updated_at = utcnow()
    db.commit()
    db.refresh(final)
    return serialize_message(db, user.id, final, tools_used=tools_used, provider=loop.provider)


# --- Serialising ------------------------------------------------------------

def _item_shape(item: ClothingItem) -> dict:
    return {
        "id": item.id,
        "name": display_name(item),
        "url": item.image_url,
        "category": item.category,
        "category_name": category_name(item.category),
        "slot": slot_of(item.category),
        "color": item.color,
        "sold": item.resale_status == "sold",
    }


def hydrate(db: Session, user_db_id: int, ids) -> dict[int, dict]:
    wanted = {int(value) for value in ids if value is not None}
    if not wanted:
        return {}
    items = db.query(ClothingItem).filter(ClothingItem.id.in_(wanted), ClothingItem.user_id == user_db_id).all()
    return {item.id: _item_shape(item) for item in items}


def serialize_message(db: Session, user_db_id: int, message: ChatMessage, *, items: dict[int, dict] | None = None,
                      tools_used: list[str] | None = None, provider: str | None = None) -> dict:
    outfits = message.outfits or []
    if items is None:
        wanted = list(message.item_ids or []) + [item_id for outfit in outfits for item_id in outfit.get("item_ids") or []]
        wanted += [int(value) for value in CITATION.findall(message.content or "")]
        items = hydrate(db, user_db_id, wanted)
    cited = [int(value) for value in CITATION.findall(message.content or "")]
    body = {
        "id": message.id,
        "role": message.role,
        "content": message.content or "",
        "created_at": message.created_at,
        "item_ids": [item_id for item_id in (message.item_ids or []) if item_id in items],
        # Every item the text or cards mention, keyed by id, so the app can draw chips and thumbnails
        "items": {str(item_id): item for item_id, item in items.items()
                  if item_id in (message.item_ids or []) or item_id in cited
                  or any(item_id in (outfit.get("item_ids") or []) for outfit in outfits)},
        "outfits": [
            {**outfit, "item_ids": [item_id for item_id in outfit.get("item_ids") or [] if item_id in items]}
            for outfit in outfits
            if any(item_id in items for item_id in outfit.get("item_ids") or [])
        ],
        "tools": tools_used or [],
    }
    if provider:
        body["provider"] = provider
    return body


def serialize_conversation(db: Session, user_db_id: int, conversation: ChatConversation) -> dict:
    visible = []
    tools_in_turn: list[str] = []
    for message in conversation.messages:
        if message.role == "user":
            tools_in_turn = []
            visible.append((message, []))
        elif message.role == "tool":
            if message.tool_name and message.tool_name not in tools_in_turn:
                tools_in_turn.append(message.tool_name)
        elif message.role == "assistant" and not message.tool_calls and (message.content or message.outfits):
            visible.append((message, list(tools_in_turn)))
    wanted = []
    for message, _ in visible:
        wanted += list(message.item_ids or [])
        wanted += [item_id for outfit in message.outfits or [] for item_id in outfit.get("item_ids") or []]
        wanted += [int(value) for value in CITATION.findall(message.content or "")]
    items = hydrate(db, user_db_id, wanted)
    return {
        **conversation_summary(conversation),
        "messages": [serialize_message(db, user_db_id, message, items=items, tools_used=tools) for message, tools in visible],
    }


def conversation_summary(conversation: ChatConversation, preview: str | None = None) -> dict:
    return {
        "id": conversation.id,
        "title": conversation.title or "New chat",
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at,
        "preview": preview,
    }


__all__ = ["TOOLS", "TASK", "run_turn", "serialize_conversation", "serialize_message",
           "conversation_summary", "mock_stylist", "compose_answer", "StylistContext"]
