"""Extension points for the outfit suggestion flow.

Features register hooks when their module is imported (main.py imports every
router module at startup), so services.py never needs to know about them:

    from app import suggestion_hooks

    @suggestion_hooks.context_provider
    def active_style_profile(ctx):          # ctx: SuggestionContext
        return "smart business casual"      # extra words that steer the search, or None

    @suggestion_hooks.reranker
    def taste_model(ctx, outfits):
        return outfits                      # same list, re-scored and re-sorted

Hooks run only when ctx.personalize is true, which follows the user's
"use my profile for suggestions" setting. A hook that raises is skipped and
logged, so one broken feature cannot break suggestions.
"""
import logging
from dataclasses import dataclass, field
from typing import Callable

logger = logging.getLogger(__name__)


@dataclass
class SuggestionContext:
    db: object
    # users.id, not the external auth id
    user_db_id: int
    prompt: str
    weather: dict | None = None
    profile: dict | None = None
    personalize: bool = True
    # Free-form notes hooks can leave for later hooks or for the response
    extras: dict = field(default_factory=dict)


ContextProvider = Callable[[SuggestionContext], str | None]
# outfits are the suggestion service's results: [{"score": float, "outfit": {slot: {"id", "url"}}}]
Reranker = Callable[[SuggestionContext, list[dict]], list[dict]]

_context_providers: list[ContextProvider] = []
_rerankers: list[Reranker] = []


def context_provider(fn: ContextProvider) -> ContextProvider:
    if fn not in _context_providers:
        _context_providers.append(fn)
    return fn


def reranker(fn: Reranker) -> Reranker:
    if fn not in _rerankers:
        _rerankers.append(fn)
    return fn


def extra_context(ctx: SuggestionContext) -> str:
    """Joined text from every context provider, or "" when not personalising."""
    if not ctx.personalize:
        return ""
    parts = []
    for provider in _context_providers:
        try:
            text = provider(ctx)
        except Exception:
            logger.exception("Suggestion context provider %s failed", getattr(provider, "__name__", provider))
            continue
        if text:
            parts.append(text.strip())
    return ", ".join(part for part in parts if part)


def rerank(ctx: SuggestionContext, outfits: list[dict]) -> list[dict]:
    if not ctx.personalize:
        return outfits
    for hook in _rerankers:
        try:
            outfits = hook(ctx, outfits)
        except Exception:
            logger.exception("Suggestion reranker %s failed", getattr(hook, "__name__", hook))
    return outfits


def clear():
    """For tests."""
    _context_providers.clear()
    _rerankers.clear()
