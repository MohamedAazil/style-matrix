"""Try-on jobs: picking which garments to render and stepping a job through the provider.

The hosted model renders one garment at a time, so an outfit is rendered as a
chain: the first garment goes onto the person photo, the next onto that result,
and so on. Progress is kept in TryOnJob.external_id as "<step>:<prediction id>",
where step indexes into render_plan(items).
"""
from datetime import datetime, timezone

import httpx
from sqlalchemy.orm import Session

from app.models import ClothingItem, TryOnJob
from app.outfit_rules import slot_for_category
from app.providers import tryon

PROVIDER_NAME = "hosted"
ACTIVE_STATUSES = ("queued", "processing")

# Wardrobe slot -> the model's garment category, in the order they are layered on
SLOT_TO_GARMENT = {"full": "dresses", "top": "upper_body", "bottom": "lower_body"}


def http_client() -> httpx.Client | None:
    """The client the provider uses. None lets the provider build its own; tests replace this."""
    return None


def render_plan(items: list[ClothingItem]) -> list[tuple[ClothingItem, str]]:
    """The (item, garment category) pairs to render, in order.

    A dress replaces top and bottom. Without a top, an outer layer stands in as
    the upper-body garment. Shoes and accessories are not rendered."""
    by_slot: dict[str, ClothingItem] = {}
    for item in items:
        slot = slot_for_category(item.category)
        if slot and slot not in by_slot:
            by_slot[slot] = item
    if "full" in by_slot:
        plan = [(by_slot["full"], "dresses")]
    else:
        plan = []
        upper = by_slot.get("top") or by_slot.get("outer")
        if upper is not None:
            plan.append((upper, "upper_body"))
        if "bottom" in by_slot:
            plan.append((by_slot["bottom"], "lower_body"))
    return plan


def describe(item: ClothingItem) -> str:
    parts = [item.color, item.brand, item.name]
    return " ".join(part for part in parts if part) or "a garment"


def encode_progress(step: int, external_id: str) -> str:
    return f"{step}:{external_id}"


def decode_progress(value: str | None) -> tuple[int, str | None]:
    if not value:
        return 0, None
    step, _, external_id = value.partition(":")
    if not external_id or not step.isdigit():
        return 0, value
    return int(step), external_id


def _touch(job: TryOnJob) -> None:
    job.updated_at = datetime.now(timezone.utc)


def start(job: TryOnJob, plan: list[tuple[ClothingItem, str]]) -> None:
    """Starts the first render of the chain. Raises tryon.TryOnError on failure."""
    item, category = plan[0]
    result = tryon.create_job(job.person_image_url, item.image_url, category=category,
                              description=describe(item), client=http_client())
    job.provider = PROVIDER_NAME
    _apply(job, 0, plan, result)


def _apply(job: TryOnJob, step: int, plan: list[tuple[ClothingItem, str]], result: tryon.TryOnResult) -> None:
    job.external_id = encode_progress(step, result.external_id)
    if result.status == "failed":
        job.status = "failed"
        job.error = result.error or "The render failed"
    elif result.status == "succeeded":
        if step + 1 < len(plan) and result.result_url:
            item, category = plan[step + 1]
            next_result = tryon.create_job(result.result_url, item.image_url, category=category,
                                           description=describe(item), client=http_client())
            job.status = "processing"
            _apply(job, step + 1, plan, next_result)
            return
        if not result.result_url:
            job.status = "failed"
            job.error = "The render finished without an image"
        else:
            job.status = "succeeded"
            job.result_url = result.result_url
    else:
        job.status = "processing" if step > 0 or result.status == "processing" else "queued"
    _touch(job)


def refresh(db: Session, job: TryOnJob, items: list[ClothingItem]) -> None:
    """Polls the provider for an unfinished job and moves it along. Commits when it changed."""
    if job.status not in ACTIVE_STATUSES or not tryon.is_configured():
        return
    step, external_id = decode_progress(job.external_id)
    plan = render_plan(items)
    if external_id is None or not plan or step >= len(plan):
        job.status = "failed"
        job.error = "The render could not be resumed"
        _touch(job)
        db.commit()
        return
    try:
        result = tryon.get_job(external_id, client=http_client())
        _apply(job, step, plan, result)
    except tryon.TryOnError as error:
        job.status = "failed"
        job.error = str(error)
        _touch(job)
    db.commit()
