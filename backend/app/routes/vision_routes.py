"""Virtual try-on and mirror-selfie wear logging.

router  mounted at /api/vision (signed-in user)

Try-on
  GET    /tryon/status                 configured or not, plus this month's usage
  GET    /body-photos                  the user's full-body photos
  POST   /body-photos                  {image_url, make_default}
  POST   /body-photos/{id}/default
  DELETE /body-photos/{id}
  POST   /tryon/jobs                   {item_ids | saved_outfit_id, body_photo_id | person_image_url}
  GET    /tryon/jobs                   results gallery, newest first
  GET    /tryon/jobs/{id}              polls the provider while the job is unfinished
  DELETE /tryon/jobs/{id}

Selfie logging
  POST   /selfie/analyze?image_url=    raw image bytes in the body; returns candidates per region
  GET    /selfie/logs
  GET    /selfie/logs/{id}
  POST   /selfie/logs/{id}/confirm     {item_ids, worn_at?} logs the wear
  POST   /selfie/logs/{id}/undo        reverses a confirmed log's wear
  POST   /selfie/logs/{id}/discard
"""
from datetime import datetime, timezone
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request, concurrency
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import entitlements
from app.config import tryon_configured
from app.database import get_db
from app.deps import get_current_db_user, require_feature
from app.models import BodyPhoto, ClothingItem, SavedOutfit, SelfieLog, TryOnJob, User, WearEvent
from app.providers import tryon
from app.ratelimit import enforce
from app.routes.wardrobe_routes import is_allowed_image_url
from app.vision import selfie_match, tryon_jobs
from app.wardrobe_ops import get_owned_items, outfit_item, record_wear

router = APIRouter()

TRYON = [Depends(require_feature("try_on"))]
SELFIE = [Depends(require_feature("selfie_logging"))]

MAX_URL_LENGTH = 2048
MAX_SELFIE_BYTES = 10 * 1024 * 1024
MAX_BODY_PHOTOS = 10
MAX_OUTFIT_ITEMS = 8
TRYON_STARTS_PER_MINUTE = 10
SELFIES_PER_MINUTE = 12
GALLERY_LIMIT = 50


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def valid_image_url(url: str) -> bool:
    """Our own storage, or any https image. These URLs are handed to the try-on
    host, never fetched by this server."""
    if not url or len(url) > MAX_URL_LENGTH:
        return False
    if is_allowed_image_url(url):
        return True
    parts = urlsplit(url)
    return parts.scheme == "https" and bool(parts.netloc)


def items_by_id(db: Session, user_db_id: int, ids: set[int]) -> dict[int, ClothingItem]:
    if not ids:
        return {}
    rows = db.query(ClothingItem).filter(ClothingItem.id.in_(ids), ClothingItem.user_id == user_db_id)
    return {item.id: item for item in rows}


# ---------------------------------------------------------------------------
# Body photos
# ---------------------------------------------------------------------------

class BodyPhotoRequest(BaseModel):
    image_url: str = Field(min_length=1, max_length=MAX_URL_LENGTH)
    make_default: bool = True


def body_photo_dict(photo: BodyPhoto) -> dict:
    return {"id": photo.id, "image_url": photo.image_url, "is_default": photo.is_default, "created_at": photo.created_at}


def owned_body_photo(db: Session, user: User, photo_id: int) -> BodyPhoto:
    photo = db.query(BodyPhoto).filter(BodyPhoto.id == photo_id, BodyPhoto.user_id == user.id).first()
    if photo is None:
        raise HTTPException(status_code=404, detail="Photo not found")
    return photo


def set_default(db: Session, user: User, photo: BodyPhoto) -> None:
    db.query(BodyPhoto).filter(BodyPhoto.user_id == user.id, BodyPhoto.id != photo.id).update({"is_default": False})
    photo.is_default = True


@router.get("/body-photos", dependencies=TRYON)
def list_body_photos(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    photos = (
        db.query(BodyPhoto).filter(BodyPhoto.user_id == user.id)
        .order_by(BodyPhoto.is_default.desc(), BodyPhoto.id.desc()).all()
    )
    return {"results": [body_photo_dict(photo) for photo in photos]}


@router.post("/body-photos", dependencies=TRYON, status_code=201)
def add_body_photo(req: BodyPhotoRequest, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    if not valid_image_url(req.image_url):
        raise HTTPException(status_code=400, detail="Image URL not allowed")
    count = db.query(BodyPhoto).filter(BodyPhoto.user_id == user.id).count()
    if count >= MAX_BODY_PHOTOS:
        raise HTTPException(status_code=400, detail=f"You can keep up to {MAX_BODY_PHOTOS} photos. Delete one first.")
    photo = BodyPhoto(user_id=user.id, image_url=req.image_url, is_default=False)
    db.add(photo)
    db.flush()
    if req.make_default or count == 0:
        set_default(db, user, photo)
    db.commit()
    return body_photo_dict(photo)


@router.post("/body-photos/{photo_id}/default", dependencies=TRYON)
def make_default_body_photo(photo_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    photo = owned_body_photo(db, user, photo_id)
    set_default(db, user, photo)
    db.commit()
    return body_photo_dict(photo)


@router.delete("/body-photos/{photo_id}", dependencies=TRYON)
def delete_body_photo(photo_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    photo = owned_body_photo(db, user, photo_id)
    was_default = photo.is_default
    db.delete(photo)
    db.flush()
    if was_default:
        newest = db.query(BodyPhoto).filter(BodyPhoto.user_id == user.id).order_by(BodyPhoto.id.desc()).first()
        if newest is not None:
            newest.is_default = True
    db.commit()
    return {"response": "Photo deleted"}


# ---------------------------------------------------------------------------
# Try-on
# ---------------------------------------------------------------------------

class TryOnRequest(BaseModel):
    item_ids: list[int] | None = Field(default=None, max_length=MAX_OUTFIT_ITEMS)
    saved_outfit_id: int | None = None
    body_photo_id: int | None = None
    person_image_url: str | None = Field(default=None, max_length=MAX_URL_LENGTH)


def usage_summary(db: Session, user: User) -> dict:
    plan = entitlements.get_plan(db, user)
    return {
        "plan": plan,
        "limit": entitlements.get_limit(plan, "tryons"),
        "used": entitlements.get_usage(db, user, "tryons"),
    }


def job_dict(job: TryOnJob, items: dict[int, ClothingItem]) -> dict:
    present = [items[item_id] for item_id in job.item_ids if item_id in items]
    rendered = {item.id for item, _ in tryon_jobs.render_plan(present)}
    return {
        "id": job.id,
        "status": job.status,
        "preview": job.status == "not_configured",
        "result_url": job.result_url,
        "error": job.error,
        "provider": job.provider,
        "person_image_url": job.person_image_url,
        "body_photo_id": job.body_photo_id,
        "saved_outfit_id": job.saved_outfit_id,
        "item_ids": job.item_ids,
        "items": [{**outfit_item(item), "name": item.name, "rendered": item.id in rendered} for item in present],
        "created_at": job.created_at,
        "updated_at": job.updated_at,
    }


def owned_job(db: Session, user: User, job_id: int) -> TryOnJob:
    job = db.query(TryOnJob).filter(TryOnJob.id == job_id, TryOnJob.user_id == user.id).first()
    if job is None:
        raise HTTPException(status_code=404, detail="Try-on not found")
    return job


def resolve_person(db: Session, user: User, req: TryOnRequest) -> tuple[BodyPhoto | None, str]:
    if req.body_photo_id is not None:
        photo = owned_body_photo(db, user, req.body_photo_id)
        return photo, photo.image_url
    if req.person_image_url:
        if not valid_image_url(req.person_image_url):
            raise HTTPException(status_code=400, detail="Image URL not allowed")
        return None, req.person_image_url
    photo = (
        db.query(BodyPhoto).filter(BodyPhoto.user_id == user.id)
        .order_by(BodyPhoto.is_default.desc(), BodyPhoto.id.desc()).first()
    )
    if photo is None:
        raise HTTPException(status_code=400, detail="Add a full-body photo first")
    return photo, photo.image_url


@router.get("/tryon/status", dependencies=TRYON)
def tryon_status(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    configured = tryon_configured()
    return {
        "configured": configured,
        "mode": "live" if configured else "not_configured",
        "usage": usage_summary(db, user),
        "has_body_photo": db.query(BodyPhoto).filter(BodyPhoto.user_id == user.id).count() > 0,
    }


@router.post("/tryon/jobs", dependencies=TRYON, status_code=201)
def create_tryon_job(req: TryOnRequest, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    saved_outfit = None
    if req.saved_outfit_id is not None:
        saved_outfit = db.query(SavedOutfit).filter(
            SavedOutfit.id == req.saved_outfit_id, SavedOutfit.user_id == user.id
        ).first()
        if saved_outfit is None:
            raise HTTPException(status_code=404, detail="Outfit not found")
    if req.item_ids:
        item_ids = list(dict.fromkeys(req.item_ids))
    elif saved_outfit is not None:
        # Clothes deleted since the outfit was saved drop out
        still_owned = items_by_id(db, user.id, set(saved_outfit.item_ids))
        item_ids = [item_id for item_id in dict.fromkeys(saved_outfit.item_ids) if item_id in still_owned]
    else:
        raise HTTPException(status_code=400, detail="Choose an outfit to try on")
    if not item_ids:
        raise HTTPException(status_code=400, detail="That outfit has no clothes left")

    items = get_owned_items(db, user.id, item_ids)
    plan = tryon_jobs.render_plan(items)
    if not plan:
        raise HTTPException(status_code=400, detail="Pick at least one top, bottom or dress to try on")
    photo, person_url = resolve_person(db, user, req)

    job = TryOnJob(
        user_id=user.id,
        body_photo_id=photo.id if photo else None,
        saved_outfit_id=saved_outfit.id if saved_outfit else None,
        person_image_url=person_url,
        item_ids=item_ids,
    )

    if not tryon.is_configured():
        # A preview the page draws itself; it doesn't count against the plan
        job.status = "not_configured"
        db.add(job)
        db.commit()
        return job_dict(job, {item.id: item for item in items})

    enforce(f"tryon:{user.id}", TRYON_STARTS_PER_MINUTE)
    # Reserve the unit first (atomic, so parallel requests cannot overrun the plan);
    # only a render the host accepted keeps it
    entitlements.consume(db, user, "tryons")
    db.add(job)
    try:
        db.flush()
        tryon_jobs.start(job, plan)
    except tryon.TryOnError as error:
        job.status = "failed"
        job.error = str(error)
        job.provider = tryon_jobs.PROVIDER_NAME
        db.commit()
        entitlements.refund(db, user, "tryons")
        return job_dict(job, {item.id: item for item in items})
    except Exception:
        db.rollback()
        entitlements.refund(db, user, "tryons")
        raise
    db.commit()
    return job_dict(job, {item.id: item for item in items})


@router.get("/tryon/jobs", dependencies=TRYON)
def list_tryon_jobs(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_db_user),
    limit: int = Query(default=24, ge=1, le=GALLERY_LIMIT),
    offset: int = Query(default=0, ge=0),
):
    query = db.query(TryOnJob).filter(TryOnJob.user_id == user.id)
    total = query.count()
    jobs = query.order_by(TryOnJob.id.desc()).limit(limit).offset(offset).all()
    items = items_by_id(db, user.id, {item_id for job in jobs for item_id in job.item_ids})
    return {"results": [job_dict(job, items) for job in jobs], "total": total}


@router.get("/tryon/jobs/{job_id}", dependencies=TRYON)
def get_tryon_job(job_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    job = owned_job(db, user, job_id)
    items = items_by_id(db, user.id, set(job.item_ids))
    present = [items[item_id] for item_id in job.item_ids if item_id in items]
    tryon_jobs.refresh(db, job, present)
    return job_dict(job, items)


@router.delete("/tryon/jobs/{job_id}", dependencies=TRYON)
def delete_tryon_job(job_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    db.delete(owned_job(db, user, job_id))
    db.commit()
    return {"response": "Try-on deleted"}


# ---------------------------------------------------------------------------
# Selfie logging
# ---------------------------------------------------------------------------

class ConfirmSelfieRequest(BaseModel):
    item_ids: list[int] = Field(min_length=1, max_length=MAX_OUTFIT_ITEMS)
    worn_at: datetime | None = None


def selfie_dict(log: SelfieLog, items: dict[int, ClothingItem]) -> dict:
    regions = []
    for region, (label, _, _) in selfie_match.REGIONS.items():
        candidates = []
        for candidate in (log.matches or {}).get(region, []):
            item = items.get(candidate["item_id"])
            if item is not None:
                candidates.append({
                    "item_id": item.id, "name": item.name, "url": item.image_url,
                    "category": item.category, "confidence": candidate["confidence"],
                })
        regions.append({"region": region, "label": label, "candidates": candidates})
    confirmed = [outfit_item(items[item_id]) for item_id in (log.confirmed_item_ids or []) if item_id in items]
    return {
        "id": log.id,
        "status": log.status,
        "image_url": log.image_url,
        "regions": regions,
        "suggested_item_ids": [
            item_id for item_id in selfie_match.suggested_item_ids(
                {region: [c for c in candidates if c["item_id"] in items] for region, candidates in (log.matches or {}).items()}
            )
        ],
        "confirmed_item_ids": log.confirmed_item_ids or [],
        "confirmed_items": confirmed,
        "outfit_key": log.outfit_key,
        "created_at": log.created_at,
    }


def selfie_items(db: Session, user: User, logs: list[SelfieLog]) -> dict[int, ClothingItem]:
    ids = set()
    for log in logs:
        for candidates in (log.matches or {}).values():
            ids.update(candidate["item_id"] for candidate in candidates)
        ids.update(log.confirmed_item_ids or [])
    return items_by_id(db, user.id, ids)


def owned_selfie(db: Session, user: User, log_id: int) -> SelfieLog:
    log = db.query(SelfieLog).filter(SelfieLog.id == log_id, SelfieLog.user_id == user.id).first()
    if log is None:
        raise HTTPException(status_code=404, detail="Selfie not found")
    return log


@router.post("/selfie/analyze", dependencies=SELFIE, status_code=201)
async def analyze_selfie(
    request: Request,
    image_url: str | None = Query(default=None, max_length=MAX_URL_LENGTH),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_db_user),
):
    if image_url and not is_allowed_image_url(image_url):
        raise HTTPException(status_code=400, detail="Image URL not allowed")
    data = await request.body()
    if not data:
        raise HTTPException(status_code=400, detail="No image provided")
    if len(data) > MAX_SELFIE_BYTES:
        raise HTTPException(status_code=413, detail="Image is too large")
    enforce(f"selfie:{user.id}", SELFIES_PER_MINUTE)
    try:
        image = await concurrency.run_in_threadpool(selfie_match.open_image, data)
    except selfie_match.SelfieImageError as error:
        raise HTTPException(status_code=422, detail=str(error))

    embeddings = await concurrency.run_in_threadpool(selfie_match.embed_regions, image)
    matches = await concurrency.run_in_threadpool(selfie_match.match_wardrobe, db, user.id, embeddings)
    log = SelfieLog(user_id=user.id, image_url=image_url, matches=selfie_match.stored_matches(matches))
    db.add(log)
    db.commit()
    return selfie_dict(log, selfie_items(db, user, [log]))


@router.get("/selfie/logs", dependencies=SELFIE)
def list_selfies(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_db_user),
    limit: int = Query(default=20, ge=1, le=50),
):
    logs = (
        db.query(SelfieLog).filter(SelfieLog.user_id == user.id, SelfieLog.status != "discarded")
        .order_by(SelfieLog.id.desc()).limit(limit).all()
    )
    items = selfie_items(db, user, logs)
    return {"results": [selfie_dict(log, items) for log in logs]}


@router.get("/selfie/logs/{log_id}", dependencies=SELFIE)
def get_selfie(log_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    log = owned_selfie(db, user, log_id)
    return selfie_dict(log, selfie_items(db, user, [log]))


@router.post("/selfie/logs/{log_id}/confirm", dependencies=SELFIE)
def confirm_selfie(log_id: int, req: ConfirmSelfieRequest, db: Session = Depends(get_db),
                   user: User = Depends(get_current_db_user)):
    log = owned_selfie(db, user, log_id)
    if log.status != "pending":
        raise HTTPException(status_code=409, detail=f"This selfie is already {log.status}")
    worn_at = req.worn_at
    if worn_at is not None:
        if worn_at.tzinfo is None:
            worn_at = worn_at.replace(tzinfo=timezone.utc)
        if worn_at > datetime.now(timezone.utc):
            raise HTTPException(status_code=400, detail="The date can't be in the future")
    item_ids = list(dict.fromkeys(req.item_ids))
    outfit_key = record_wear(db, user.id, item_ids, worn_at=worn_at)
    log.confirmed_item_ids = item_ids
    log.outfit_key = outfit_key
    log.status = "confirmed"
    db.commit()
    return selfie_dict(log, selfie_items(db, user, [log]))


@router.post("/selfie/logs/{log_id}/undo", dependencies=SELFIE)
def undo_selfie(log_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    """Reverses the wear the same way /api/wardrobe/undo-wear does, and reopens the selfie."""
    log = owned_selfie(db, user, log_id)
    if log.status != "confirmed" or not log.outfit_key:
        raise HTTPException(status_code=409, detail="This selfie hasn't been logged")
    events = db.query(WearEvent).filter(WearEvent.outfit_key == log.outfit_key, WearEvent.user_id == user.id).all()
    for event in events:
        item = db.get(ClothingItem, event.item_id)
        if item is not None and item.last_worn_date == event.worn_at:
            item.last_worn_date = event.previous_last_worn
        db.delete(event)
    log.status = "pending"
    log.outfit_key = None
    log.confirmed_item_ids = None
    db.commit()
    return selfie_dict(log, selfie_items(db, user, [log]))


@router.post("/selfie/logs/{log_id}/discard", dependencies=SELFIE)
def discard_selfie(log_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    log = owned_selfie(db, user, log_id)
    if log.status == "confirmed":
        raise HTTPException(status_code=409, detail="Undo the logged wear before discarding")
    log.status = "discarded"
    db.commit()
    return {"response": "Selfie discarded"}
