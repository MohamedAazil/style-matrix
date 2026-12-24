"""Personal taste model, sustainability dashboard and B2B API key management.

router         mounted at /api/moat (signed-in user)
public_router  mounted at /api/public/moat (no login: shared sustainability card)
"""
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import ratelimit, tokens
from app.config import get_settings
from app.database import get_db
from app.deps import get_current_db_user, require_feature
from app.models import ApiKey, ApiUsage, Organization, User, UserSettings
from app.moat import b2b, impact, taste

router = APIRouter()
public_router = APIRouter()

taste_feature = [Depends(require_feature("taste_model"))]
impact_feature = [Depends(require_feature("sustainability"))]
developer_feature = [Depends(require_feature("b2b_api"))]


def get_or_create_settings(db: Session, user: User) -> UserSettings:
    settings = db.query(UserSettings).filter(UserSettings.user_id == user.id).first()
    if settings is None:
        settings = UserSettings(user_id=user.id)
        db.add(settings)
        db.flush()
    return settings


# --- Taste model -----------------------------------------------------------------

class TasteSettingsRequest(BaseModel):
    personalization_enabled: bool


class TasteCompareRequest(BaseModel):
    prompt: str = Field(default="", max_length=500)


@router.get("/taste", dependencies=taste_feature, summary="What the taste model has learned")
def get_taste(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    profile = taste.ensure_profile(db, user.id)
    return taste.explain(db, user.id, profile)


@router.post("/taste/recompute", dependencies=taste_feature, summary="Rebuild the taste model now")
def recompute_taste(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    profile = taste.ensure_profile(db, user.id, force=True)
    return taste.explain(db, user.id, profile)


@router.put("/taste/settings", dependencies=taste_feature, summary="Turn personalised ranking on or off")
def update_taste_settings(req: TasteSettingsRequest, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    settings = get_or_create_settings(db, user)
    settings.personalization_enabled = req.personalization_enabled
    db.commit()
    return {"personalization_enabled": settings.personalization_enabled}


@router.post("/taste/compare", dependencies=taste_feature, summary="Suggestions with and without the taste model")
def compare_taste(req: TasteCompareRequest, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    from app import services

    profile = taste.ensure_profile(db, user.id)
    baseline = services.suggest_outfit_from_text(prompt=req.prompt, db=db, user_id=user.user_id, personalize=False) or []
    if not taste.is_ready(profile):
        return {"ready": False, "baseline": baseline, "personalized": baseline,
                "stats": {"applied": False, "outfits": len(baseline), "moved": 0, "top_changed": False,
                          "average_adjustment": 0.0, "weight": 0.0}}
    personalized, stats = taste.apply_taste(db, user.id, baseline, profile)
    return {"ready": True, "baseline": baseline, "personalized": personalized, "stats": stats}


# --- Sustainability --------------------------------------------------------------

def share_url(token: str) -> str:
    return f"{get_settings().app_public_url}/p/impact/{token}"


@router.get("/impact", dependencies=impact_feature, summary="Sustainability dashboard")
def get_impact(months: int = Query(default=12, ge=1, le=36), db: Session = Depends(get_db),
               user: User = Depends(get_current_db_user)):
    dashboard = impact.compute_dashboard(db, user.id, months=months)
    settings = db.query(UserSettings).filter(UserSettings.user_id == user.id).first()
    token = settings.impact_share_token if settings else None
    dashboard["share"] = {"enabled": bool(token), "url": share_url(token) if token else None}
    return dashboard


@router.post("/impact/share", dependencies=impact_feature, summary="Create (or return) the public impact card link")
def create_impact_share(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    settings = get_or_create_settings(db, user)
    if not settings.impact_share_token:
        settings.impact_share_token = tokens.new_token()
    db.commit()
    return {"enabled": True, "url": share_url(settings.impact_share_token)}


@router.delete("/impact/share", dependencies=impact_feature, summary="Turn the public impact card link off")
def delete_impact_share(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    settings = db.query(UserSettings).filter(UserSettings.user_id == user.id).first()
    if settings is not None:
        settings.impact_share_token = None
        db.commit()
    return {"enabled": False, "url": None}


@public_router.get("/impact/{token}", dependencies=impact_feature, summary="Public impact card")
def public_impact(token: str, request: Request, db: Session = Depends(get_db)):
    ratelimit.enforce(f"impact:{ratelimit.client_ip(request)}", 60)
    if len(token) < 16 or len(token) > 128:
        raise HTTPException(status_code=404, detail="Card not found")
    settings = db.query(UserSettings).filter(UserSettings.impact_share_token == token).first()
    if settings is None:
        raise HTTPException(status_code=404, detail="Card not found")
    return impact.public_summary(impact.compute_dashboard(db, settings.user_id))


# --- Developer: organization, API keys, usage -------------------------------------

class OrganizationRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class CreateKeyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    # Omitted values take the plan default; larger values are capped to the plan
    rate_limit_per_minute: int | None = Field(default=None, ge=1, le=b2b.MAX_RATE_LIMIT)
    monthly_quota: int | None = Field(default=None, ge=1, le=10_000_000)


def key_summary(db: Session, key: ApiKey) -> dict:
    rate_limit, quota = b2b.effective_limits(db, key)
    return {
        "id": key.id,
        "name": key.name,
        "prefix": key.prefix,
        "rate_limit_per_minute": rate_limit,
        "monthly_quota": quota,
        "usage_this_month": b2b.monthly_usage(db, key.id),
        "created_at": key.created_at,
        "last_used_at": key.last_used_at,
        "revoked_at": key.revoked_at,
        "active": key.revoked_at is None,
    }


def org_summary(org: Organization | None) -> dict | None:
    return {"id": org.id, "name": org.name, "created_at": org.created_at} if org else None


def get_or_create_org(db: Session, user: User) -> Organization:
    org = db.query(Organization).filter(Organization.user_id == user.id).first()
    if org is None:
        org = Organization(user_id=user.id, name="My organization")
        db.add(org)
        db.flush()
    return org


def developer_limits(db: Session, user: User) -> dict:
    caps = b2b.plan_caps(db, user)
    return {"plan": caps["plan"], "max_active_keys": caps["max_active_keys"],
            "max_rate_limit_per_minute": caps["rate_limit_per_minute"], "max_monthly_quota": caps["monthly_quota"]}


@router.get("/developer", dependencies=developer_feature, summary="Organization and API keys")
def get_developer(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    org = db.query(Organization).filter(Organization.user_id == user.id).first()
    keys = db.query(ApiKey).filter(ApiKey.user_id == user.id).order_by(ApiKey.id.desc()).all()
    return {
        "organization": org_summary(org),
        "keys": [key_summary(db, key) for key in keys],
        "limits": developer_limits(db, user),
        "base_url": "/api/b2b/v1",
    }


@router.put("/developer/organization", dependencies=developer_feature, summary="Create or rename the organization")
def update_organization(req: OrganizationRequest, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    org = get_or_create_org(db, user)
    org.name = req.name.strip()
    db.commit()
    return org_summary(org)


@router.post("/developer/keys", status_code=201, dependencies=developer_feature, summary="Create an API key (shown once)")
def create_key(req: CreateKeyRequest, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    caps = b2b.plan_caps(db, user)
    active = db.query(func.count(ApiKey.id)).filter(ApiKey.user_id == user.id, ApiKey.revoked_at.is_(None)).scalar()
    if active >= caps["max_active_keys"]:
        raise HTTPException(status_code=400, detail=f"You can have at most {caps['max_active_keys']} active keys")
    rate_limit, quota = b2b.clamp_limits(caps, req.rate_limit_per_minute, req.monthly_quota)
    org = get_or_create_org(db, user)
    full_key, prefix, key_hash = b2b.generate_key()
    key = ApiKey(user_id=user.id, organization_id=org.id, name=req.name.strip(), prefix=prefix, key_hash=key_hash,
                 rate_limit_per_minute=rate_limit, monthly_quota=quota)
    db.add(key)
    db.commit()
    db.refresh(key)
    return {**key_summary(db, key), "key": full_key}


@router.delete("/developer/keys/{key_id}", dependencies=developer_feature, summary="Revoke an API key")
def revoke_key(key_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    key = db.query(ApiKey).filter(ApiKey.id == key_id, ApiKey.user_id == user.id).first()
    if key is None:
        raise HTTPException(status_code=404, detail="Key not found")
    if key.revoked_at is None:
        key.revoked_at = datetime.now(timezone.utc)
        db.commit()
    return key_summary(db, key)


@router.get("/developer/usage", dependencies=developer_feature, summary="API usage per day, endpoint and key")
def developer_usage(days: int = Query(default=30, ge=1, le=90), db: Session = Depends(get_db),
                    user: User = Depends(get_current_db_user)):
    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = (
        db.query(ApiUsage.api_key_id, ApiUsage.endpoint, ApiUsage.status_code, ApiUsage.duration_ms, ApiUsage.created_at)
        .join(ApiKey, ApiKey.id == ApiUsage.api_key_id)
        .filter(ApiKey.user_id == user.id, ApiUsage.created_at >= since)
        .all()
    )
    day_keys = [(since + timedelta(days=offset)).date().isoformat() for offset in range(days)]
    daily = {day: {"date": day, "requests": 0, "errors": 0} for day in day_keys}
    endpoints = defaultdict(lambda: {"requests": 0, "errors": 0, "total_ms": 0})
    per_key = defaultdict(int)
    for row in rows:
        created = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=timezone.utc)
        day = created.astimezone(timezone.utc).date().isoformat()
        failed = row.status_code >= 400
        if day in daily:
            daily[day]["requests"] += 1
            daily[day]["errors"] += int(failed)
        stats = endpoints[row.endpoint]
        stats["requests"] += 1
        stats["errors"] += int(failed)
        stats["total_ms"] += row.duration_ms or 0
        per_key[row.api_key_id] += 1
    return {
        "days": days,
        "total_requests": len(rows),
        "total_errors": sum(1 for row in rows if row.status_code >= 400),
        "daily": [daily[day] for day in day_keys],
        "endpoints": sorted(
            ({"endpoint": name, "requests": s["requests"], "errors": s["errors"],
              "average_ms": round(s["total_ms"] / s["requests"]) if s["requests"] else 0}
             for name, s in endpoints.items()),
            key=lambda entry: -entry["requests"],
        ),
        "by_key": [{"key_id": key_id, "requests": count} for key_id, count in sorted(per_key.items(), key=lambda p: -p[1])],
    }

