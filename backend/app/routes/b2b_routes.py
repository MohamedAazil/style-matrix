"""Versioned B2B API for retailers, authenticated with an X-API-Key header.

router  mounted at /api/b2b/v1 (no user session; API key only)

Every call made with a valid key is metered in api_usage (including failures),
rate limited per key, and checked against the key's monthly quota.
"""
import time

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_feature
from app.models import ApiKey
from app.moat import b2b, safe_fetch

router = APIRouter(route_class=b2b.MeteredRoute, dependencies=[Depends(require_feature("b2b_api"))])

ERRORS = {
    400: {"description": "The image URL is not allowed (https, public hosts only)"},
    401: {"description": "Missing, invalid or revoked API key"},
    422: {"description": "The image could not be downloaded or read"},
    504: {"description": "Downloading the images took too long"},
    429: {"description": "Rate limit or monthly quota reached"},
}


class ImageRequest(BaseModel):
    image_url: str = Field(max_length=safe_fetch.MAX_URL_LENGTH, examples=["https://cdn.example.com/products/123.jpg"])


class CompatibilityRequest(BaseModel):
    image_urls: list[str] = Field(min_length=2, max_length=6,
                                  examples=[["https://cdn.example.com/top.jpg", "https://cdn.example.com/jeans.jpg"]])


# Wall-clock budget for all downloads in one /compatibility call
COMPATIBILITY_BUDGET_SECONDS = 30.0


def load_image_bytes(url: str, deadline: float | None = None) -> bytes:
    try:
        if deadline is not None:
            return safe_fetch.fetch_image_bytes(url, deadline=deadline)
        return safe_fetch.fetch_image_bytes(url)
    except safe_fetch.FetchTimeout as error:
        raise HTTPException(status_code=504, detail=str(error)) from error
    except safe_fetch.UnsafeUrl as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except safe_fetch.FetchFailed as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/me", summary="The calling key and its usage", responses={401: ERRORS[401], 429: ERRORS[429]})
def whoami(key: ApiKey = Depends(b2b.authenticate), db: Session = Depends(get_db)):
    return {
        "key": {"name": key.name, "prefix": key.prefix},
        **dict(zip(("rate_limit_per_minute", "monthly_quota"), b2b.effective_limits(db, key))),
        # This call is metered after it answers, so it is not yet counted here
        "usage_this_month": b2b.monthly_usage(db, key.id),
    }


@router.post("/categorize", summary="Categorise a garment image", responses=ERRORS)
def categorize(req: ImageRequest, key: ApiKey = Depends(b2b.authenticate)):
    """Predicts the garment category (one of 52 classes), its outfit slot, and whether it is
    clothing, shoes or an accessory."""
    image = b2b.open_image(load_image_bytes(req.image_url))
    return {"image_url": req.image_url, **b2b.categorize(image)}


@router.post(
    "/remove-background",
    summary="Remove an image's background",
    response_class=Response,
    responses={**ERRORS, 200: {"content": {"image/png": {}}, "description": "PNG with a transparent background"}},
)
def remove_background(req: ImageRequest, key: ApiKey = Depends(b2b.authenticate)):
    from PIL import UnidentifiedImageError

    from app.background import remove_background as strip_background

    data = load_image_bytes(req.image_url)
    try:
        result = strip_background(data)
    except (UnidentifiedImageError, OSError) as error:
        raise HTTPException(status_code=422, detail="Not a readable image") from error
    return Response(content=result, media_type="image/png")


@router.post("/compatibility", summary="Score how well items go together", responses=ERRORS)
def compatibility(req: CompatibilityRequest, key: ApiKey = Depends(b2b.authenticate)):
    """Scores an outfit made of 2 to 6 item images from 0 (clash) to 1 (great match), with a
    score for every pair."""
    if len(set(req.image_urls)) != len(req.image_urls):
        raise HTTPException(status_code=400, detail="Image URLs must be different")
    items, embeddings = [], []
    deadline = time.monotonic() + COMPATIBILITY_BUDGET_SECONDS
    for url in req.image_urls:
        if time.monotonic() >= deadline:
            raise HTTPException(status_code=504, detail="Fetching the images took too long")
        image = b2b.open_image(load_image_bytes(url, deadline=deadline))
        items.append({"image_url": url, **b2b.categorize(image)})
        embeddings.append(b2b.embed(image))
    score, pairs = b2b.outfit_compatibility(embeddings)
    return {"score": score, "verdict": b2b.verdict(score), "items": items, "pairs": pairs}
