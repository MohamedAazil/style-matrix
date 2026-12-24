"""Today's outfit, the notification inbox, and the morning job that pushes it."""
import logging
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app import weather
from app.daily.classify import OCCASION_PRIORITY, prompt_for
from app.daily.common import (
    get_or_create_settings, is_clean, local_day_bounds, outfits_to_dto, suggest, zone_for,
)
from app.models import CalendarEvent, Notification, PushSubscription, User, UserSettings
from app.providers.push import PushMessage, get_push_provider
from app.wardrobe_ops import active_items

logger = logging.getLogger(__name__)

# A morning notification still goes out this long after its time, e.g. if the scheduler was down
SEND_WINDOW = timedelta(hours=3)
WEEKDAY_PROMPT = "a stylish everyday outfit"
WEEKEND_PROMPT = "a relaxed weekend outfit"


def greeting_for(hour: int) -> str:
    if hour < 12:
        return "Good morning"
    if hour < 18:
        return "Good afternoon"
    return "Good evening"


def fetch_current_weather(latitude: float | None, longitude: float | None) -> dict | None:
    if latitude is None or longitude is None:
        return None
    try:
        return weather.current_weather(latitude, longitude)
    except weather.WeatherError:
        logger.warning("Weather lookup failed")
        return None


def event_brief(event: CalendarEvent) -> dict:
    return {
        "id": event.id,
        "title": event.title,
        "starts_at": event.starts_at.isoformat(),
        "all_day": event.all_day,
        "occasion": event.occasion,
        "dress_code": event.dress_code,
    }


def todays_events(db: Session, user: User, day: date, tz) -> list[CalendarEvent]:
    start, end = local_day_bounds(day, tz)
    return db.query(CalendarEvent).filter(
        CalendarEvent.user_id == user.id,
        CalendarEvent.starts_at >= start,
        CalendarEvent.starts_at < end,
    ).order_by(CalendarEvent.starts_at).all()


def key_event(events: list[CalendarEvent]) -> CalendarEvent | None:
    """The event that decides what to wear: the dressiest one of the day."""
    def rank(event):
        occasion = event.occasion or "casual"
        return OCCASION_PRIORITY.index(occasion) if occasion in OCCASION_PRIORITY else len(OCCASION_PRIORITY)
    return min(events, key=rank) if events else None


def build_today(db: Session, user: User, latitude: float | None = None, longitude: float | None = None,
                now: datetime | None = None) -> dict:
    settings = get_or_create_settings(db, user)
    tz = zone_for(settings.timezone)
    now = now or datetime.now(timezone.utc)
    local_now = now.astimezone(tz)
    today = local_now.date()

    if latitude is None or longitude is None:
        latitude, longitude = settings.latitude, settings.longitude
        location_name = settings.location_name
    else:
        location_name = None
    current = fetch_current_weather(latitude, longitude)

    events = todays_events(db, user, today, tz)
    main_event = key_event(events)
    if main_event is not None:
        prompt = prompt_for(main_event.occasion, main_event.dress_code)
    else:
        prompt = WEEKEND_PROMPT if today.weekday() >= 5 else WEEKDAY_PROMPT

    items = active_items(db, user.id).all()
    in_wash = sum(1 for item in items if not is_clean(item, now))

    raw = suggest(db, user, prompt, weather=current, personalize=settings.personalization_enabled)
    outfits = outfits_to_dto(db, user, raw)

    parts = []
    if current and current.get("temperature") is not None:
        parts.append(f"{round(current['temperature'])}°C and {current['condition']}")
    if main_event is not None:
        if main_event.all_day:
            parts.append(main_event.title)
        else:
            parts.append(f"{main_event.title} at {main_event.starts_at.astimezone(tz):%H:%M}")
    elif events == []:
        parts.append("Nothing on the calendar")
    headline = " · ".join(parts)

    return {
        "date": today.isoformat(),
        "greeting": greeting_for(local_now.hour),
        "headline": headline,
        "weather": None if current is None else {**current, "location_name": location_name},
        "events": [event_brief(event) for event in events],
        "laundry": {"available": len(items) - in_wash, "in_wash": in_wash},
        "prompt": prompt,
        "outfits": [{"score": outfit["score"], "items": outfit["items"]} for outfit in outfits],
        "total_items": len(items),
    }


# --- Notifications ----------------------------------------------------------

def notification_dto(row: Notification) -> dict:
    return {
        "id": row.id,
        "kind": row.kind,
        "title": row.title,
        "body": row.body,
        "data": row.data,
        "channel": row.channel,
        "push_status": row.push_status,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "read_at": row.read_at.isoformat() if row.read_at else None,
    }


def deliver(db: Session, user: User, kind: str, title: str, body: str | None, data: dict) -> Notification:
    """Stores the notification in the inbox and pushes it to every subscribed browser. Commits."""
    row = Notification(user_id=user.id, kind=kind, title=title, body=body, data=data, channel="in_app")
    subscriptions = db.query(PushSubscription).filter(PushSubscription.user_id == user.id).all()
    if subscriptions:
        provider = get_push_provider()
        statuses = []
        for subscription in subscriptions:
            message = PushMessage(
                endpoint=subscription.endpoint, title=title, body=body or "", url=data.get("url", "/"),
                data=data, p256dh=subscription.p256dh, auth=subscription.auth,
            )
            try:
                result = provider.send(message)
                statuses.append(result.status)
                if result.status == "expired":
                    db.delete(subscription)
            except Exception:
                logger.exception("Push send failed")
                statuses.append("failed")
        row.channel = "push"
        row.push_provider = provider.name
        row.push_status = "sent" if "sent" in statuses else ("expired" if statuses and set(statuses) == {"expired"} else "failed")
        row.sent_at = datetime.now(timezone.utc)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def send_morning_outfit(db: Session, user: User, now: datetime | None = None) -> Notification:
    today = build_today(db, user, now=now)
    outfit = today["outfits"][0] if today["outfits"] else None
    if outfit:
        names = [item["name"] for item in outfit["items"] if item.get("name")]
        wear = f"Wear: {', '.join(names)}." if names else "Your outfit is ready."
        body = " ".join(part for part in (today["headline"] + "." if today["headline"] else "", wear) if part)
        data = {
            "url": "/today",
            "item_ids": [item["id"] for item in outfit["items"]],
            "image_urls": [item["url"] for item in outfit["items"] if item.get("url")],
        }
    else:
        body = (today["headline"] + ". " if today["headline"] else "") + "Add or wash a few clothes and we'll pick an outfit."
        data = {"url": "/today"}
    return deliver(db, user, "morning_outfit", f"{today['greeting']}! Here's today's outfit", body, data)


def parse_notify_time(value: str) -> time:
    hours, minutes = value.split(":")
    return time(int(hours), int(minutes))


def next_notification_at(settings: UserSettings, now: datetime | None = None) -> datetime | None:
    if not settings.notify_enabled:
        return None
    now = now or datetime.now(timezone.utc)
    tz = zone_for(settings.timezone)
    local_now = now.astimezone(tz)
    notify_at = parse_notify_time(settings.notify_time)
    day = local_now.date()
    due = datetime.combine(day, notify_at, tzinfo=tz)
    if settings.last_notified_on == day or local_now >= due + SEND_WINDOW:
        due = datetime.combine(day + timedelta(days=1), notify_at, tzinfo=tz)
    elif local_now > due:
        # Due now; the next scheduler run sends it
        return now
    return due.astimezone(timezone.utc)


def is_due(settings: UserSettings, now: datetime) -> bool:
    tz = zone_for(settings.timezone)
    local_now = now.astimezone(tz)
    if settings.last_notified_on == local_now.date():
        return False
    due = datetime.combine(local_now.date(), parse_notify_time(settings.notify_time), tzinfo=tz)
    return due <= local_now < due + SEND_WINDOW


def send_due_notifications(db: Session, now: datetime | None = None) -> dict:
    """Sends each enabled user's morning outfit once per local day, at or soon after their time."""
    now = now or datetime.now(timezone.utc)
    counts = {"checked": 0, "sent": 0, "skipped": 0, "failed": 0}
    rows = db.query(UserSettings).filter(UserSettings.notify_enabled.is_(True)).order_by(UserSettings.id).all()
    for settings in rows:
        counts["checked"] += 1
        if not is_due(settings, now):
            counts["skipped"] += 1
            continue
        day = now.astimezone(zone_for(settings.timezone)).date()
        previous = settings.last_notified_on
        # Claim today's send first, so two overlapping scheduler runs cannot both send it
        claimed = db.query(UserSettings).filter(
            UserSettings.id == settings.id,
            or_(UserSettings.last_notified_on.is_(None), UserSettings.last_notified_on != day),
        ).update({"last_notified_on": day}, synchronize_session=False)
        db.commit()
        if not claimed:
            counts["skipped"] += 1
            continue
        try:
            user = db.get(User, settings.user_id)
            send_morning_outfit(db, user, now=now)
            db.commit()
            counts["sent"] += 1
        except Exception:
            logger.exception("Morning notification failed for settings %s", settings.id)
            db.rollback()
            # Let a later run retry
            db.query(UserSettings).filter(UserSettings.id == settings.id).update(
                {"last_notified_on": previous}, synchronize_session=False)
            db.commit()
            counts["failed"] += 1
    return counts
