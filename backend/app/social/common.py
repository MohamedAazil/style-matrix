"""Small helpers shared by the social modules."""
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Notification


def now() -> datetime:
    return datetime.now(timezone.utc)


def aware(value: datetime | None) -> datetime | None:
    """Treats naive datetimes from the database as UTC."""
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=timezone.utc)


def public_url(path: str) -> str:
    return f"{get_settings().app_public_url}{path}"


def notify(db: Session, user_id: int, kind: str, title: str, body: str, url: str) -> None:
    """Adds an inbox notification. The caller commits."""
    db.add(Notification(user_id=user_id, kind=kind, title=title, body=body, data={"url": url}, channel="in_app"))
