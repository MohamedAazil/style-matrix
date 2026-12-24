"""Daily habit: morning outfit notifications, calendar sync and trip packing.

router         mounted at /api/daily (signed-in user)
public_router  mounted at /api/public/daily (no login: shared trip links, cron job)
"""
import re
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import entitlements, ratelimit, weather
from app.config import get_settings, provider_status
from app.daily import classify as classifier
from app.daily.common import (
    as_utc, get_or_create_settings, is_valid_zone, item_dto, load_items,
)
from app.daily.morning import (
    build_today, next_notification_at, notification_dto, send_due_notifications, send_morning_outfit,
)
from app.daily.packing import MAX_TRIP_DAYS, build_trip_plan, clean_for_trip
from app.daily.planner import (
    apply_classification, check_state, connection_dto, event_dto, events_dto, make_state, owned_event,
    plan_event, plan_upcoming, sync_connection, upcoming_events,
)
from app.database import get_db
from app.deps import get_current_db_user, require_cron_secret, require_feature
from app.models import (
    CalendarConnection, CalendarEvent, Notification, PushSubscription, Trip, TripPackingItem, User,
)
from app.providers.calendar import SOURCES, get_calendar_provider
from app.tokens import new_token
from app.wardrobe_ops import active_items, get_owned_items, record_wear

router = APIRouter()
public_router = APIRouter()

DAILY = [Depends(require_feature("daily_push"))]
CALENDAR = [Depends(require_feature("calendar_sync"))]
TRIPS = [Depends(require_feature("trips"))]

TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


# =============================================================================
# Settings and push subscriptions
# =============================================================================

class SettingsUpdate(BaseModel):
    notify_enabled: bool | None = None
    notify_time: str | None = None
    timezone: str | None = None
    location_name: str | None = Field(default=None, max_length=120)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("notify_time")
    @classmethod
    def check_time(cls, value):
        if value is not None and not TIME_PATTERN.match(value):
            raise ValueError("Use the 24-hour HH:MM format")
        return value

    @field_validator("timezone")
    @classmethod
    def check_zone(cls, value):
        if value is not None and not is_valid_zone(value):
            raise ValueError("Unknown time zone")
        return value


def settings_dto(row) -> dict:
    settings = get_settings()
    mode, _ = provider_status("push", settings)
    next_at = next_notification_at(row)
    return {
        "notify_enabled": row.notify_enabled,
        "notify_time": row.notify_time,
        "timezone": row.timezone,
        "location_name": row.location_name,
        "latitude": row.latitude,
        "longitude": row.longitude,
        "push_subscriptions": len(row.user.push_subscriptions),
        "push_mode": mode,
        "vapid_public_key": settings.vapid_public_key or None,
        "next_notification_at": next_at.isoformat() if next_at else None,
    }


@router.get("/settings", dependencies=DAILY)
def read_settings(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    return settings_dto(get_or_create_settings(db, user))


@router.put("/settings", dependencies=DAILY)
def update_settings(req: SettingsUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    row = get_or_create_settings(db, user)
    given = req.model_fields_set
    if "notify_enabled" in given and req.notify_enabled is not None:
        row.notify_enabled = req.notify_enabled
    if req.notify_time is not None and req.notify_time != row.notify_time:
        row.notify_time = req.notify_time
        # A new time today should still fire today
        row.last_notified_on = None
    if req.timezone is not None:
        row.timezone = req.timezone

    if req.latitude is not None and req.longitude is not None:
        # About 1 km is plenty for a forecast and shares less
        row.latitude, row.longitude = round(req.latitude, 2), round(req.longitude, 2)
        row.location_name = (req.location_name or "").strip() or "Current location"
    elif "location_name" in given:
        name = (req.location_name or "").strip()
        if not name:
            row.latitude = row.longitude = row.location_name = None
        else:
            try:
                place = weather.geocode(name)
            except weather.WeatherError:
                raise HTTPException(status_code=503, detail="Place lookup is unavailable right now, try again soon")
            if place is None:
                raise HTTPException(status_code=422, detail="We couldn't find that place")
            row.latitude, row.longitude = round(place["latitude"], 2), round(place["longitude"], 2)
            row.location_name = place["name"] + (f", {place['country']}" if place.get("country") else "")
            if req.timezone is None and place.get("timezone") and row.timezone == "UTC" and is_valid_zone(place["timezone"]):
                row.timezone = place["timezone"]
    db.commit()
    db.refresh(row)
    return settings_dto(row)


class PushKeys(BaseModel):
    p256dh: str | None = Field(default=None, max_length=512)
    auth: str | None = Field(default=None, max_length=512)


class PushSubscribeRequest(BaseModel):
    endpoint: str = Field(max_length=2048)
    keys: PushKeys = PushKeys()
    user_agent: str | None = Field(default=None, max_length=512)

    @field_validator("endpoint")
    @classmethod
    def check_endpoint(cls, value):
        if not value.startswith("https://"):
            raise ValueError("Push endpoints must use https")
        return value


class PushUnsubscribeRequest(BaseModel):
    endpoint: str = Field(max_length=2048)


@router.post("/push/subscribe", dependencies=DAILY)
def push_subscribe(req: PushSubscribeRequest, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    values = {"p256dh": req.keys.p256dh, "auth": req.keys.auth, "user_agent": req.user_agent}
    statement = insert(PushSubscription).values(user_id=user.id, endpoint=req.endpoint, **values)
    subscription_id = db.execute(statement.on_conflict_do_update(
        constraint="uq_push_subscriptions_user_endpoint", set_=values,
    ).returning(PushSubscription.id)).scalar_one()
    db.commit()
    return {"id": subscription_id, "subscribed": True}


@router.post("/push/unsubscribe", dependencies=DAILY)
def push_unsubscribe(req: PushUnsubscribeRequest, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    db.query(PushSubscription).filter(
        PushSubscription.user_id == user.id, PushSubscription.endpoint == req.endpoint,
    ).delete(synchronize_session=False)
    db.commit()
    return {"subscribed": False}


@router.post("/push/test", dependencies=DAILY)
def push_test(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    ratelimit.enforce(f"daily-push-test:{user.id}", 10, 60)
    return notification_dto(send_morning_outfit(db, user))


# =============================================================================
# Today
# =============================================================================

class WearRequest(BaseModel):
    item_ids: list[int] = Field(min_length=1, max_length=12)


@router.get("/today", dependencies=DAILY)
def today(
    lat: float | None = Query(default=None, ge=-90, le=90),
    lon: float | None = Query(default=None, ge=-180, le=180),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_db_user),
):
    return build_today(db, user, latitude=lat, longitude=lon)


@router.post("/today/wear", dependencies=DAILY)
def wear_today_outfit(req: WearRequest, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    return {"outfit_key": record_wear(db, user.id, req.item_ids)}


# =============================================================================
# Notification inbox
# =============================================================================

def owned_notification(db: Session, user: User, notification_id: int) -> Notification:
    row = db.query(Notification).filter(Notification.id == notification_id, Notification.user_id == user.id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    return row


@router.get("/notifications", dependencies=DAILY)
def list_notifications(
    limit: int = Query(default=50, ge=1, le=100),
    unread_only: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_db_user),
):
    query = db.query(Notification).filter(Notification.user_id == user.id)
    if unread_only:
        query = query.filter(Notification.read_at.is_(None))
    rows = query.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit).all()
    unread = db.query(Notification).filter(Notification.user_id == user.id, Notification.read_at.is_(None)).count()
    return {"items": [notification_dto(row) for row in rows], "unread": unread}


@router.post("/notifications/read-all", dependencies=DAILY)
def read_all_notifications(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    updated = db.query(Notification).filter(
        Notification.user_id == user.id, Notification.read_at.is_(None),
    ).update({Notification.read_at: datetime.now(timezone.utc)}, synchronize_session=False)
    db.commit()
    return {"updated": updated}


@router.post("/notifications/{notification_id}/read", dependencies=DAILY)
def read_notification(notification_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    row = owned_notification(db, user, notification_id)
    if row.read_at is None:
        row.read_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(row)
    return notification_dto(row)


@router.delete("/notifications/{notification_id}", status_code=204, dependencies=DAILY)
def delete_notification(notification_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    db.delete(owned_notification(db, user, notification_id))
    db.commit()
    return Response(status_code=204)


class CronRequest(BaseModel):
    # Lets a scheduler (or a test) say what time it is
    now: datetime | None = None


@public_router.post("/cron/send-due-notifications", dependencies=[Depends(require_cron_secret), *DAILY])
def cron_send_due_notifications(req: CronRequest | None = None, db: Session = Depends(get_db)):
    now = as_utc(req.now) if req and req.now else None
    return send_due_notifications(db, now=now)


# =============================================================================
# Calendar
# =============================================================================

def check_source(provider: str) -> str:
    if provider not in SOURCES:
        raise HTTPException(status_code=404, detail="Unknown calendar provider")
    return provider


def check_redirect(uri: str) -> str:
    if not re.match(r"^https?://[^\s]+$", uri or ""):
        raise HTTPException(status_code=422, detail="redirect_uri must be an http(s) URL")
    return uri


class ConnectRequest(BaseModel):
    redirect_uri: str = Field(max_length=500)


class CallbackRequest(BaseModel):
    code: str = Field(min_length=1, max_length=2048)
    state: str = Field(min_length=1, max_length=200)
    redirect_uri: str = Field(max_length=500)


@router.get("/calendar/connections", dependencies=CALENDAR)
def calendar_connections(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    rows = db.query(CalendarConnection).filter(CalendarConnection.user_id == user.id).order_by(CalendarConnection.provider).all()
    mode, _ = provider_status("calendar", get_settings())
    return {"connections": [connection_dto(db, row) for row in rows], "mode": mode, "providers": list(SOURCES)}


@router.post("/calendar/sync", dependencies=CALENDAR)
def calendar_sync(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    ratelimit.enforce(f"daily-calendar-sync:{user.id}", 10, 60)
    rows = db.query(CalendarConnection).filter(CalendarConnection.user_id == user.id).all()
    return {"synced": sum(sync_connection(db, user, row) for row in rows)}


@router.post("/calendar/{provider}/connect", dependencies=CALENDAR)
def calendar_connect(provider: str, req: ConnectRequest, user: User = Depends(get_current_db_user)):
    check_source(provider)
    redirect_uri = check_redirect(req.redirect_uri)
    url = get_calendar_provider().authorize_url(provider, redirect_uri, make_state(user, provider, redirect_uri))
    return {"authorize_url": url}


@router.post("/calendar/{provider}/callback", dependencies=CALENDAR)
def calendar_callback(provider: str, req: CallbackRequest, db: Session = Depends(get_db),
                      user: User = Depends(get_current_db_user)):
    check_source(provider)
    redirect_uri = check_redirect(req.redirect_uri)
    if not check_state(user, provider, req.state, redirect_uri):
        raise HTTPException(status_code=400, detail="This calendar link has expired, please connect again")
    info = get_calendar_provider().exchange_code(provider, req.code, redirect_uri)
    connection = db.query(CalendarConnection).filter(
        CalendarConnection.user_id == user.id, CalendarConnection.provider == provider,
    ).first()
    if connection is None:
        connection = CalendarConnection(user_id=user.id, provider=provider)
        db.add(connection)
    connection.account_email = info.account_email
    connection.access_token = info.access_token
    connection.refresh_token = info.refresh_token
    connection.token_expires_at = info.expires_at
    connection.status = "connected"
    connection.connected_at = datetime.now(timezone.utc)
    db.commit()
    synced = sync_connection(db, user, connection)
    db.refresh(connection)
    return {"connection": connection_dto(db, connection), "synced": synced}


@router.delete("/calendar/{provider}", status_code=204, dependencies=CALENDAR)
def calendar_disconnect(provider: str, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    check_source(provider)
    connection = db.query(CalendarConnection).filter(
        CalendarConnection.user_id == user.id, CalendarConnection.provider == provider,
    ).first()
    if connection is None:
        raise HTTPException(status_code=404, detail="Calendar not connected")
    db.query(CalendarEvent).filter(
        CalendarEvent.user_id == user.id, CalendarEvent.source == provider,
    ).delete(synchronize_session=False)
    db.delete(connection)
    db.commit()
    return Response(status_code=204)


# --- Events ---------------------------------------------------------------------

Occasion = Literal[classifier.OCCASIONS]  # type: ignore[valid-type]
DressCode = Literal[classifier.DRESS_CODES]  # type: ignore[valid-type]


class EventCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    starts_at: datetime
    ends_at: datetime | None = None
    all_day: bool = False
    location: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class EventUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    location: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    occasion: Occasion | None = None
    dress_code: DressCode | None = None


class PlanRequest(BaseModel):
    days: int = Field(default=14, ge=1, le=31)
    replan: bool = False


class OutfitRequest(BaseModel):
    item_ids: list[int] = Field(min_length=1, max_length=12)


def single_event(db: Session, user: User, event: CalendarEvent) -> dict:
    return event_dto(event, load_items(db, user.id, event.planned_item_ids))


@router.get("/events", dependencies=CALENDAR)
def list_events(days: int = Query(default=14, ge=1, le=60), db: Session = Depends(get_db),
                user: User = Depends(get_current_db_user)):
    return {"events": events_dto(db, user, upcoming_events(db, user, days))}


@router.post("/events", status_code=201, dependencies=CALENDAR)
def create_event(req: EventCreate, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    starts_at = as_utc(req.starts_at)
    ends_at = as_utc(req.ends_at) if req.ends_at else None
    if ends_at and ends_at < starts_at:
        raise HTTPException(status_code=422, detail="The event can't end before it starts")
    event = CalendarEvent(
        user_id=user.id, source="manual", title=req.title.strip(), starts_at=starts_at, ends_at=ends_at,
        all_day=req.all_day, location=req.location, description=req.description, plan_status="none",
    )
    apply_classification(event)
    db.add(event)
    db.commit()
    db.refresh(event)
    return single_event(db, user, event)


@router.post("/events/plan", dependencies=CALENDAR)
def plan_events(req: PlanRequest | None = None, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    req = req or PlanRequest()
    planned, events = plan_upcoming(db, user, req.days, req.replan)
    return {"planned": planned, "events": events_dto(db, user, events)}


@router.patch("/events/{event_id}", dependencies=CALENDAR)
def update_event(event_id: int, req: EventUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    event = owned_event(db, user, event_id)
    given = req.model_fields_set
    details = {"title", "starts_at", "ends_at", "location", "description"} & given
    if details and event.source != "manual":
        raise HTTPException(status_code=400, detail="Edit synced events in your calendar; only the occasion and dress code can change here")
    if req.title is not None:
        event.title = req.title.strip()
    if req.starts_at is not None:
        event.starts_at = as_utc(req.starts_at)
    if "ends_at" in given:
        event.ends_at = as_utc(req.ends_at) if req.ends_at else None
    if "location" in given:
        event.location = req.location
    if "description" in given:
        event.description = req.description
    if event.ends_at and event.ends_at < event.starts_at:
        raise HTTPException(status_code=422, detail="The event can't end before it starts")
    if req.occasion is not None or req.dress_code is not None:
        event.occasion = req.occasion or event.occasion
        event.dress_code = req.dress_code or event.dress_code
        event.classified_by = "user"
    elif details & {"title", "location", "description"} and event.classified_by != "user":
        apply_classification(event)
    db.commit()
    db.refresh(event)
    return single_event(db, user, event)


@router.delete("/events/{event_id}", status_code=204, dependencies=CALENDAR)
def delete_event(event_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    event = owned_event(db, user, event_id)
    if event.source != "manual":
        raise HTTPException(status_code=400, detail="Synced events are removed from your calendar, not here")
    db.delete(event)
    db.commit()
    return Response(status_code=204)


@router.post("/events/{event_id}/plan", dependencies=CALENDAR)
def plan_one_event(event_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    event = owned_event(db, user, event_id)
    if not plan_event(db, user, event):
        raise HTTPException(status_code=409, detail="No outfit available: add clothes or do some laundry")
    db.commit()
    return single_event(db, user, event)


@router.post("/events/{event_id}/swap", dependencies=CALENDAR)
def swap_event_outfit(event_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    event = owned_event(db, user, event_id)
    if not plan_event(db, user, event, avoid=list(event.planned_item_ids or [])):
        raise HTTPException(status_code=409, detail="No other outfit available")
    db.commit()
    return single_event(db, user, event)


@router.put("/events/{event_id}/outfit", dependencies=CALENDAR)
def set_event_outfit(event_id: int, req: OutfitRequest, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    event = owned_event(db, user, event_id)
    event.planned_item_ids = [item.id for item in get_owned_items(db, user.id, req.item_ids)]
    event.plan_status = "accepted"
    db.commit()
    return single_event(db, user, event)


@router.post("/events/{event_id}/accept", dependencies=CALENDAR)
def accept_event_outfit(event_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    event = owned_event(db, user, event_id)
    if not event.planned_item_ids:
        raise HTTPException(status_code=409, detail="Plan an outfit first")
    event.plan_status = "accepted"
    db.commit()
    return single_event(db, user, event)


# =============================================================================
# Trips
# =============================================================================

class TripCreate(BaseModel):
    destination: str = Field(min_length=1, max_length=120)
    start_date: date
    end_date: date
    activities: list[str] = Field(default_factory=list, max_length=12)

    @field_validator("activities")
    @classmethod
    def clean_activities(cls, value):
        cleaned = [activity.strip().lower()[:40] for activity in value if activity and activity.strip()]
        return list(dict.fromkeys(cleaned))


class PackingCreate(BaseModel):
    label: str = Field(min_length=1, max_length=120)


class PackingUpdate(BaseModel):
    packed: bool


def owned_trip(db: Session, user: User, trip_id: int) -> Trip:
    trip = db.query(Trip).filter(Trip.id == trip_id, Trip.user_id == user.id).first()
    if trip is None:
        raise HTTPException(status_code=404, detail="Trip not found")
    return trip


def share_url(token: str) -> str:
    return f"{get_settings().app_public_url}/p/trip/{token}"


def forecast_note(trip: Trip) -> str | None:
    days = (trip.end_date - trip.start_date).days + 1
    covered = len(trip.forecast or [])
    if trip.latitude is None:
        return "Forecast unavailable for this destination"
    if covered == 0:
        if trip.start_date > date.today():
            return f"The forecast appears {weather.MAX_FORECAST_DAYS} days before you leave; regenerate closer to the date"
        return "Forecast unavailable"
    if covered < days:
        return f"Forecast covers {covered} of {days} days so far"
    return None


def packing_dto(row: TripPackingItem, items_by_id: dict) -> dict:
    item = items_by_id.get(row.item_id) if row.item_id else None
    return {
        "id": row.id,
        "item_id": row.item_id,
        "label": row.label,
        "packed": row.packed,
        "position": row.position,
        "image_url": item.image_url if item else None,
        "category": item.category if item else None,
    }


def trip_items(db: Session, trip: Trip) -> dict:
    ids = list(trip.capsule_item_ids or [])
    ids += [i for plan in trip.day_plans or [] for i in plan.get("item_ids", [])]
    ids += [row.item_id for row in trip.packing_items if row.item_id]
    return load_items(db, trip.user_id, ids)


def capsule_stats(capsule: list[dict], packing: list[TripPackingItem]) -> dict:
    slots = [item["slot"] for item in capsule]
    combinations = slots.count("top") * slots.count("bottom") + slots.count("full")
    return {
        "items": len(capsule),
        "outfit_combinations": combinations,
        "packed": sum(1 for row in packing if row.packed),
        "total": len(packing),
    }


def day_plans_dto(trip: Trip, items_by_id: dict, public: bool = False) -> list[dict]:
    weather_by_day = {day["date"]: day for day in trip.forecast or []}
    plans = []
    for plan in trip.day_plans or []:
        items = [item_dto(items_by_id[i]) for i in plan.get("item_ids", []) if i in items_by_id]
        if public:
            items = [{key: item[key] for key in ("url", "category", "name", "slot")} for item in items]
        plans.append({
            "date": plan["date"], "activity": plan.get("activity"),
            "weather": weather_by_day.get(plan["date"]), "items": items,
        })
    return plans


def trip_dto(db: Session, trip: Trip) -> dict:
    items_by_id = trip_items(db, trip)
    capsule = [item_dto(items_by_id[i]) for i in trip.capsule_item_ids or [] if i in items_by_id]
    packing = list(trip.packing_items)
    return {
        "id": trip.id,
        "destination": trip.destination,
        "country": _country(trip),
        "latitude": trip.latitude,
        "longitude": trip.longitude,
        "start_date": trip.start_date.isoformat(),
        "end_date": trip.end_date.isoformat(),
        "days": (trip.end_date - trip.start_date).days + 1,
        "activities": trip.activities or [],
        "forecast": trip.forecast or [],
        "capsule": capsule,
        "day_plans": day_plans_dto(trip, items_by_id),
        "packing_items": [packing_dto(row, items_by_id) for row in packing],
        "share_url": share_url(trip.share_token) if trip.share_token else None,
        "stats": capsule_stats(capsule, packing),
        "forecast_note": forecast_note(trip),
    }


def _country(trip: Trip) -> str | None:
    # The destination is stored as "City, Country" after geocoding
    _, separator, country = trip.destination.rpartition(", ")
    return country if separator else None


def plan_trip(db: Session, user: User, trip: Trip):
    """(Re)builds forecast, capsule, day plans and the packing checklist. Does not commit."""
    today = date.today()
    trip.forecast = []
    if trip.latitude is not None:
        first = max(trip.start_date, today)
        last = min(trip.end_date, today + timedelta(days=weather.MAX_FORECAST_DAYS - 1))
        if first <= last:
            try:
                trip.forecast = weather.daily_forecast(trip.latitude, trip.longitude, first, last)
            except weather.WeatherError:
                trip.forecast = []
    items = clean_for_trip(active_items(db, user.id).all(), trip.start_date)
    plan = build_trip_plan(items, trip.start_date, trip.end_date, trip.activities or [], trip.forecast)
    trip.capsule_item_ids = plan.capsule_ids
    trip.day_plans = plan.day_plans

    existing = list(trip.packing_items)
    by_item = {row.item_id: row for row in existing if row.item_id}
    by_label = {row.label.lower(): row for row in existing if not row.item_id}
    ordered = []
    for item_id in plan.capsule_ids:
        row = by_item.pop(item_id, None) or TripPackingItem(item_id=item_id, label=plan.labels[item_id], packed=False)
        ordered.append(row)
    for label in plan.extras:
        row = by_label.pop(label.lower(), None) or TripPackingItem(label=label, packed=False)
        ordered.append(row)
    # Custom lines the user added stay; clothes no longer in the capsule go
    ordered += list(by_label.values())
    for row in by_item.values():
        trip.packing_items.remove(row)
    for position, row in enumerate(ordered):
        row.position = position
        if row not in trip.packing_items:
            trip.packing_items.append(row)
    trip.packing_items.sort(key=lambda row: row.position)


@router.get("/trips", dependencies=TRIPS)
def list_trips(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    trips = db.query(Trip).filter(Trip.user_id == user.id).order_by(Trip.start_date.desc(), Trip.id.desc()).all()
    items_by_id = load_items(db, user.id, [i for trip in trips for i in (trip.capsule_item_ids or [])[:4]])
    return {"trips": [{
        "id": trip.id,
        "destination": trip.destination,
        "start_date": trip.start_date.isoformat(),
        "end_date": trip.end_date.isoformat(),
        "days": (trip.end_date - trip.start_date).days + 1,
        "activities": trip.activities or [],
        "packed": sum(1 for row in trip.packing_items if row.packed),
        "total": len(trip.packing_items),
        "shared": trip.share_token is not None,
        "cover_urls": [items_by_id[i].image_url for i in (trip.capsule_item_ids or [])[:4] if i in items_by_id],
    } for trip in trips]}


@router.post("/trips", status_code=201, dependencies=TRIPS)
def create_trip(req: TripCreate, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    if req.end_date < req.start_date:
        raise HTTPException(status_code=422, detail="The trip can't end before it starts")
    if (req.end_date - req.start_date).days + 1 > MAX_TRIP_DAYS:
        raise HTTPException(status_code=422, detail=f"Trips can be up to {MAX_TRIP_DAYS} days")
    active_trips = db.query(Trip).filter(Trip.user_id == user.id, Trip.end_date >= date.today()).count()
    entitlements.check_limit(db, user, "trips", current=active_trips)
    ratelimit.enforce(f"daily-trip-create:{user.id}", 20, 60)

    destination = req.destination.strip()
    latitude = longitude = None
    try:
        place = weather.geocode(destination)
    except weather.WeatherError:
        place = False  # lookup down: keep the trip, without a forecast
    if place is None:
        raise HTTPException(status_code=422, detail="We couldn't find that place")
    if place:
        latitude, longitude = place["latitude"], place["longitude"]
        destination = place["name"] + (f", {place['country']}" if place.get("country") else "")

    trip = Trip(user_id=user.id, destination=destination, latitude=latitude, longitude=longitude,
                start_date=req.start_date, end_date=req.end_date, activities=req.activities)
    db.add(trip)
    plan_trip(db, user, trip)
    db.commit()
    db.refresh(trip)
    return trip_dto(db, trip)


@router.get("/trips/{trip_id}", dependencies=TRIPS)
def read_trip(trip_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    return trip_dto(db, owned_trip(db, user, trip_id))


@router.post("/trips/{trip_id}/regenerate", dependencies=TRIPS)
def regenerate_trip(trip_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    trip = owned_trip(db, user, trip_id)
    plan_trip(db, user, trip)
    db.commit()
    db.refresh(trip)
    return trip_dto(db, trip)


@router.delete("/trips/{trip_id}", status_code=204, dependencies=TRIPS)
def delete_trip(trip_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    db.delete(owned_trip(db, user, trip_id))
    db.commit()
    return Response(status_code=204)


def owned_packing(db: Session, trip: Trip, packing_id: int) -> TripPackingItem:
    row = db.query(TripPackingItem).filter(TripPackingItem.id == packing_id, TripPackingItem.trip_id == trip.id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Checklist item not found")
    return row


@router.post("/trips/{trip_id}/packing", status_code=201, dependencies=TRIPS)
def add_packing_item(trip_id: int, req: PackingCreate, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    trip = owned_trip(db, user, trip_id)
    if len(trip.packing_items) >= 200:
        raise HTTPException(status_code=422, detail="This checklist is full")
    position = max((row.position for row in trip.packing_items), default=-1) + 1
    row = TripPackingItem(trip_id=trip.id, label=req.label.strip(), packed=False, position=position)
    db.add(row)
    db.commit()
    db.refresh(row)
    return packing_dto(row, {})


@router.patch("/trips/{trip_id}/packing/{packing_id}", dependencies=TRIPS)
def update_packing_item(trip_id: int, packing_id: int, req: PackingUpdate, db: Session = Depends(get_db),
                        user: User = Depends(get_current_db_user)):
    trip = owned_trip(db, user, trip_id)
    row = owned_packing(db, trip, packing_id)
    row.packed = req.packed
    db.commit()
    db.refresh(row)
    return packing_dto(row, load_items(db, user.id, [row.item_id]))


@router.delete("/trips/{trip_id}/packing/{packing_id}", status_code=204, dependencies=TRIPS)
def delete_packing_item(trip_id: int, packing_id: int, db: Session = Depends(get_db),
                        user: User = Depends(get_current_db_user)):
    trip = owned_trip(db, user, trip_id)
    db.delete(owned_packing(db, trip, packing_id))
    db.commit()
    return Response(status_code=204)


@router.post("/trips/{trip_id}/share", dependencies=TRIPS)
def share_trip(trip_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    trip = owned_trip(db, user, trip_id)
    if not trip.share_token:
        trip.share_token = new_token()
        db.commit()
    return {"share_url": share_url(trip.share_token), "token": trip.share_token}


@router.delete("/trips/{trip_id}/share", status_code=204, dependencies=TRIPS)
def unshare_trip(trip_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    trip = owned_trip(db, user, trip_id)
    trip.share_token = None
    db.commit()
    return Response(status_code=204)


@public_router.get("/trips/{token}", dependencies=TRIPS)
def public_trip(token: str, request: Request, db: Session = Depends(get_db)):
    ratelimit.enforce(f"daily-public-trip:{ratelimit.client_ip(request)}", 60, 60)
    trip = None
    if 16 <= len(token) <= 64:
        trip = db.query(Trip).filter(Trip.share_token == token).first()
    if trip is None:
        raise HTTPException(status_code=404, detail="Trip not found")
    items_by_id = trip_items(db, trip)
    capsule = [item_dto(items_by_id[i]) for i in trip.capsule_item_ids or [] if i in items_by_id]
    packing = list(trip.packing_items)
    return {
        "destination": trip.destination,
        "country": _country(trip),
        "start_date": trip.start_date.isoformat(),
        "end_date": trip.end_date.isoformat(),
        "days": (trip.end_date - trip.start_date).days + 1,
        "activities": trip.activities or [],
        "forecast": trip.forecast or [],
        "day_plans": day_plans_dto(trip, items_by_id, public=True),
        "packing_items": [
            {"label": row.label, "packed": row.packed,
             "image_url": items_by_id[row.item_id].image_url if row.item_id in items_by_id else None}
            for row in packing
        ],
        "stats": capsule_stats(capsule, packing),
    }
