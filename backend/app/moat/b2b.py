"""B2B API plumbing: API keys, authentication, metering and the image operations."""
import logging
import time
from datetime import datetime, timezone
from io import BytesIO

from fastapi import Depends, HTTPException, Request
from fastapi.routing import APIRoute
from fastapi.security import APIKeyHeader
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import ratelimit, tokens
from app.database import SessionLocal, get_db
from app.models import ApiKey, ApiUsage
from app.moat.categories import category_name
from app.moat.vectors import cosine
from app.outfit_rules import ACCESSORY_CATEGORY, SHOES_CATEGORY, slot_for_category

logger = logging.getLogger(__name__)

KEY_PREFIX = "sm_live_"
# Characters of the key kept for display, e.g. "sm_live_ab12"
DISPLAY_PREFIX_LENGTH = len(KEY_PREFIX) + 4
MAX_ACTIVE_KEYS = 10
DEFAULT_RATE_LIMIT = 60
MAX_RATE_LIMIT = 600

# Server-side ceilings per plan. Requested values are clamped to these, keys without a
# quota get the plan's quota, and the owner's current plan is applied again on every
# call (so a key minted on Pro is held to Free caps after a downgrade).
PLAN_KEY_CAPS = {
    "free": {"max_active_keys": 2, "monthly_quota": 500, "rate_limit_per_minute": 30},
    "pro": {"max_active_keys": MAX_ACTIVE_KEYS, "monthly_quota": 100_000, "rate_limit_per_minute": MAX_RATE_LIMIT},
}

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False, description="Your Style Matrix API key")


def generate_key() -> tuple[str, str, str]:
    """Returns (full key, display prefix, hash). Only the hash is stored."""
    key = KEY_PREFIX + tokens.new_token(24)
    return key, key[:DISPLAY_PREFIX_LENGTH], tokens.hash_token(key)


def month_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def plan_caps(db: Session, user) -> dict:
    from app.entitlements import get_plan

    plan = get_plan(db, user)
    return {"plan": plan, **PLAN_KEY_CAPS.get(plan, PLAN_KEY_CAPS["free"])}


def clamp_limits(caps: dict, rate_limit_per_minute: int | None, monthly_quota: int | None) -> tuple[int, int]:
    """Requested limits capped by the plan; missing values take the plan default."""
    rate_cap = caps["rate_limit_per_minute"]
    quota_cap = caps["monthly_quota"]
    rate = min(rate_limit_per_minute or min(DEFAULT_RATE_LIMIT, rate_cap), rate_cap)
    quota = min(monthly_quota or quota_cap, quota_cap)
    return rate, quota


def effective_limits(db: Session, key: ApiKey) -> tuple[int, int]:
    """(rate limit per minute, monthly quota) actually enforced for this key right now."""
    from app.models import User

    owner = db.get(User, key.user_id)
    caps = plan_caps(db, owner) if owner is not None else {**PLAN_KEY_CAPS["free"]}
    return clamp_limits(caps, key.rate_limit_per_minute, key.monthly_quota)


def monthly_usage(db: Session, key_id: int) -> int:
    return db.query(func.count(ApiUsage.id)).filter(
        ApiUsage.api_key_id == key_id, ApiUsage.created_at >= month_start()
    ).scalar() or 0


def authenticate(request: Request, api_key: str | None = Depends(api_key_header), db: Session = Depends(get_db)) -> ApiKey:
    """Dependency for every B2B endpoint: valid, unrevoked key, inside its rate limit and quota."""
    if not api_key:
        raise HTTPException(status_code=401, detail="Missing X-API-Key header")
    key = db.query(ApiKey).filter(ApiKey.key_hash == tokens.hash_token(api_key.strip())).first()
    if key is None or key.revoked_at is not None:
        raise HTTPException(status_code=401, detail="Invalid or revoked API key")
    # From here on the request is metered against this key
    request.state.api_key_id = key.id
    rate_limit, quota = effective_limits(db, key)
    ratelimit.enforce(f"b2b:{key.id}", rate_limit)
    if monthly_usage(db, key.id) >= quota:
        raise HTTPException(status_code=429, detail="Monthly quota reached for this API key")
    return key


def record_usage(key_id: int, endpoint: str, status_code: int, duration_ms: int):
    """Writes one usage row in its own session, so it lands even when the request failed."""
    session = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        session.add(ApiUsage(api_key_id=key_id, endpoint=endpoint, status_code=status_code,
                             duration_ms=duration_ms, created_at=now))
        session.query(ApiKey).filter(ApiKey.id == key_id).update({"last_used_at": now})
        session.commit()
    except Exception:
        session.rollback()
        logger.exception("Could not record API usage")
    finally:
        session.close()


class MeteredRoute(APIRoute):
    """Route class that meters every authenticated call, whatever its outcome."""

    def get_route_handler(self):
        handler = super().get_route_handler()
        endpoint = self.path_format

        async def metered(request: Request):
            started = time.perf_counter()
            status_code = 500
            try:
                response = await handler(request)
                status_code = response.status_code
                return response
            except HTTPException as error:
                status_code = error.status_code
                raise
            except Exception as error:
                from fastapi.exceptions import RequestValidationError

                status_code = 422 if isinstance(error, RequestValidationError) else 500
                raise
            finally:
                key_id = getattr(request.state, "api_key_id", None)
                if key_id is not None:
                    record_usage(key_id, endpoint, status_code, int((time.perf_counter() - started) * 1000))

        return metered


# --- Image operations ----------------------------------------------------------

def open_image(data: bytes):
    from PIL import Image, UnidentifiedImageError

    from app.routes.wardrobe_routes import flatten_on_white

    try:
        image = Image.open(BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError) as error:
        raise HTTPException(status_code=422, detail="Not a readable image") from error
    return flatten_on_white(image)


def garment_type(category: int) -> str:
    if category == SHOES_CATEGORY:
        return "shoes"
    if category == ACCESSORY_CATEGORY:
        return "accessory"
    return "clothing"


def categorize(image) -> dict:
    from app import util

    category = int(util.predict_category(image))
    return {
        "category": category,
        "name": category_name(category),
        "slot": slot_for_category(category),
        "garment_type": garment_type(category),
    }


def embed(image) -> list[float]:
    from app import util

    embedding = util.get_clip_embedding(image)
    return embedding.tolist() if hasattr(embedding, "tolist") else list(embedding)


def pair_score(a: list[float], b: list[float]) -> float:
    """Compatibility of two items, 0 to 1: the trained model when loaded, else embedding similarity."""
    try:
        from app import services

        model = services.compatibility_model
        return float(services.pair_compatibility(model, a, b))
    except AttributeError:
        return max(0.0, min((cosine(a, b) + 1) / 2, 1.0))


def outfit_compatibility(embeddings: list[list[float]]) -> tuple[float, list[dict]]:
    pairs = []
    for i in range(len(embeddings)):
        for j in range(i + 1, len(embeddings)):
            pairs.append({"a": i, "b": j, "score": round(pair_score(embeddings[i], embeddings[j]), 4)})
    overall = sum(pair["score"] for pair in pairs) / len(pairs) if pairs else 0.0
    return round(overall, 4), pairs


def verdict(score: float) -> str:
    if score >= 0.75:
        return "great"
    if score >= 0.55:
        return "good"
    if score >= 0.4:
        return "fair"
    return "poor"
