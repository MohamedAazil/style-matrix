"""Calendar connections, event sync and outfit plans for upcoming events."""
import hashlib
import hmac
import logging
import os
import secrets
import time
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app import weather
from app.daily.classify import classify_event, prompt_for
from app.daily.common import (
    get_or_create_settings, item_dto, load_items, local_day_bounds, outfits_to_dto, suggest, zone_for,
)
from app.models import CalendarConnection, CalendarEvent, User
from app.providers.calendar import ConnectionInfo, get_calendar_provider
from app.tokens import new_token

logger = logging.getLogger(__name__)

SYNC_DAYS = 14


# --- OAuth state --------------------------------------------------------------

# How long a calendar connect link stays valid
STATE_TTL_SECONDS = 15 * 60
# Used when OAUTH_STATE_SECRET is unset: states then only survive this process, which is
# fine for a round trip of a few minutes but means "connect again" after a restart
_FALLBACK_STATE_SECRET = secrets.token_bytes(32)


def _state_key() -> bytes:
    configured = os.getenv("OAUTH_STATE_SECRET", "")
    return configured.encode("utf-8") if configured else _FALLBACK_STATE_SECRET


def _state_mac(user: User, provider: str, nonce: str, issued: str, redirect_uri: str) -> str:
    message = "\n".join((str(user.user_id), provider, nonce, issued, redirect_uri or ""))
    return hmac.new(_state_key(), message.encode("utf-8"), hashlib.sha256).hexdigest()


def make_state(user: User, provider: str, redirect_uri: str = "", now: float | None = None) -> str:
    """Ties the OAuth round trip to this user, provider and redirect URI, for STATE_TTL_SECONDS.
    Keyed with a server secret, so it cannot be computed from the user id."""
    nonce = new_token(12)
    issued = str(int(now if now is not None else time.time()))
    return f"{nonce}.{issued}.{_state_mac(user, provider, nonce, issued, redirect_uri)}"


def check_state(user: User, provider: str, state: str, redirect_uri: str = "", now: float | None = None) -> bool:
    parts = (state or "").split(".")
    if len(parts) != 3 or not all(parts):
        return False
    nonce, issued, digest = parts
    if not issued.isdigit():
        return False
    age = (now if now is not None else time.time()) - int(issued)
    if age < -60 or age > STATE_TTL_SECONDS:
        return False
    return hmac.compare_digest(_state_mac(user, provider, nonce, issued, redirect_uri), digest)


# --- Events -------------------------------------------------------------------

def connection_dto(db: Session, connection: CalendarConnection) -> dict:
    count = db.query(CalendarEvent).filter(CalendarEvent.connection_id == connection.id).count()
    return {
        "provider": connection.provider,
        "account_email": connection.account_email,
        "status": connection.status,
        "connected_at": connection.connected_at.isoformat() if connection.connected_at else None,
        "last_synced_at": connection.last_synced_at.isoformat() if connection.last_synced_at else None,
        "event_count": count,
    }


def events_dto(db: Session, user: User, events: list[CalendarEvent]) -> list[dict]:
    items_by_id = load_items(db, user.id, [i for event in events for i in (event.planned_item_ids or [])])
    return [event_dto(event, items_by_id) for event in events]


def event_dto(event: CalendarEvent, items_by_id: dict) -> dict:
    return {
        "id": event.id,
        "title": event.title,
        "description": event.description,
        "location": event.location,
        "starts_at": event.starts_at.isoformat(),
        "ends_at": event.ends_at.isoformat() if event.ends_at else None,
        "all_day": event.all_day,
        "source": event.source,
        "occasion": event.occasion,
        "dress_code": event.dress_code,
        "classified_by": event.classified_by,
        "plan_status": event.plan_status,
        "planned_items": [item_dto(items_by_id[i]) for i in (event.planned_item_ids or []) if i in items_by_id],
    }


def apply_classification(event: CalendarEvent):
    result, by = classify_event(event.title, event.description, event.location)
    event.occasion = result["occasion"]
    event.dress_code = result["dress_code"]
    event.classified_by = by


def upcoming_window(db: Session, user: User, days: int, now: datetime | None = None) -> tuple[datetime, datetime]:
    """From the start of the user's local today, `days` days ahead, in UTC."""
    settings = get_or_create_settings(db, user)
    tz = zone_for(settings.timezone)
    today = (now or datetime.now(timezone.utc)).astimezone(tz).date()
    start, _ = local_day_bounds(today, tz)
    _, end = local_day_bounds(today + timedelta(days=days - 1), tz)
    return start, end


def upcoming_events(db: Session, user: User, days: int) -> list[CalendarEvent]:
    start, end = upcoming_window(db, user, days)
    return db.query(CalendarEvent).filter(
        CalendarEvent.user_id == user.id,
        CalendarEvent.starts_at >= start,
        CalendarEvent.starts_at < end,
    ).order_by(CalendarEvent.starts_at, CalendarEvent.id).all()


def sync_connection(db: Session, user: User, connection: CalendarConnection) -> int:
    """Pulls the next SYNC_DAYS of events, updates changed ones, drops cancelled ones. Commits."""
    now = datetime.now(timezone.utc)
    start, end = upcoming_window(db, user, SYNC_DAYS, now)
    info = ConnectionInfo(
        account_email=connection.account_email, access_token=connection.access_token,
        refresh_token=connection.refresh_token, expires_at=connection.token_expires_at,
    )
    external = get_calendar_provider().list_events(connection.provider, info, start, end)
    existing = {
        event.external_id: event
        for event in db.query(CalendarEvent).filter(
            CalendarEvent.user_id == user.id, CalendarEvent.source == connection.provider,
        )
    }
    seen = set()
    for item in external:
        seen.add(item.external_id)
        event = existing.get(item.external_id)
        if event is None:
            event = CalendarEvent(user_id=user.id, connection_id=connection.id, source=connection.provider,
                                  external_id=item.external_id, plan_status="none")
            db.add(event)
            changed = True
        else:
            changed = (event.title, event.description, event.location) != (item.title, item.description, item.location)
        event.connection_id = connection.id
        event.title = item.title
        event.description = item.description
        event.location = item.location
        event.starts_at = item.starts_at
        event.ends_at = item.ends_at
        event.all_day = item.all_day
        if changed and event.classified_by != "user":
            apply_classification(event)
    # Upcoming events that vanished from the calendar were cancelled or moved out of range
    for external_id, event in existing.items():
        if external_id not in seen and start <= event.starts_at < end:
            db.delete(event)
    connection.last_synced_at = now
    connection.status = "connected"
    db.commit()
    return len(external)


# --- Planning -----------------------------------------------------------------

def forecast_by_date(db: Session, user: User, start: date, end: date) -> dict[str, dict]:
    """{"YYYY-MM-DD": {"temperature", "condition"}} at the user's saved location, or {}."""
    settings = get_or_create_settings(db, user)
    if settings.latitude is None or settings.longitude is None:
        return {}
    last = min(end, date.today() + timedelta(days=weather.MAX_FORECAST_DAYS - 1))
    if last < start:
        return {}
    try:
        days = weather.daily_forecast(settings.latitude, settings.longitude, start, last)
    except weather.WeatherError:
        logger.warning("Forecast lookup failed")
        return {}
    result = {}
    for day in days:
        highs = [value for value in (day.get("temp_max"), day.get("temp_min")) if value is not None]
        result[day["date"]] = {
            "temperature": sum(highs) / len(highs) if highs else None,
            "condition": day.get("condition"),
        }
    return result


def plan_event(db: Session, user: User, event: CalendarEvent, forecast: dict | None = None,
               avoid: list[int] | None = None) -> bool:
    """Suggests an outfit for the event (different from `avoid` if possible). Does not commit."""
    settings = get_or_create_settings(db, user)
    tz = zone_for(settings.timezone)
    event_day = event.starts_at.astimezone(timezone.utc if event.all_day else tz).date()
    if forecast is None:
        forecast = forecast_by_date(db, user, event_day, event_day)
    day_weather = forecast.get(event_day.isoformat())
    raw = suggest(db, user, prompt_for(event.occasion, event.dress_code), weather=day_weather,
                  personalize=settings.personalization_enabled)
    outfits = outfits_to_dto(db, user, raw)
    if avoid is not None:
        outfits = [outfit for outfit in outfits if set(outfit["item_ids"]) != set(avoid)]
    if not outfits:
        return False
    event.planned_item_ids = outfits[0]["item_ids"]
    event.plan_status = "suggested"
    return True


def plan_upcoming(db: Session, user: User, days: int, replan: bool = False) -> tuple[int, list[CalendarEvent]]:
    events = upcoming_events(db, user, days)
    todo = [event for event in events if event.plan_status != "accepted" and (replan or event.plan_status == "none")]
    if not todo:
        return 0, events
    start, end = upcoming_window(db, user, days)
    forecast = forecast_by_date(db, user, start.date(), end.date())
    planned = sum(1 for event in todo if plan_event(db, user, event, forecast))
    db.commit()
    return planned, events


def owned_event(db: Session, user: User, event_id: int) -> CalendarEvent:
    event = db.query(CalendarEvent).filter(CalendarEvent.id == event_id, CalendarEvent.user_id == user.id).first()
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return event
