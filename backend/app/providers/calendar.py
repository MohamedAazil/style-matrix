"""Calendar connections for Google and Outlook.

The mock skips OAuth: authorize_url points straight back at the app with a demo
code, and list_events returns a realistic, stable set of upcoming events.
A real provider implements CalendarProvider and is registered under its name,
then selected with CALENDAR_PROVIDER.
"""
import hashlib
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from typing import Protocol
from urllib.parse import urlencode

from app.providers.base import ProviderRegistry

SOURCES = ("google", "outlook")


@dataclass
class ConnectionInfo:
    account_email: str | None
    access_token: str | None = None
    refresh_token: str | None = None
    expires_at: datetime | None = None


@dataclass
class ExternalEvent:
    external_id: str
    title: str
    starts_at: datetime
    ends_at: datetime | None = None
    all_day: bool = False
    location: str | None = None
    description: str | None = None


class CalendarProvider(Protocol):
    name: str

    def authorize_url(self, source: str, redirect_uri: str, state: str) -> str: ...

    def exchange_code(self, source: str, code: str, redirect_uri: str) -> ConnectionInfo: ...

    def list_events(self, source: str, connection: ConnectionInfo, start: datetime, end: datetime) -> list[ExternalEvent]: ...


# (day offset, local hour, duration hours, title, location, description); hour None means all day
DEMO_EVENTS = [
    (0, 9, 1, "Team standup", "Office", None),
    (1, 14, 1, "Client pitch with Acme Corp", "Acme HQ, 5th floor", "Present the Q1 proposal"),
    (2, 19, 2, "Dinner with Sam", "Lucca Trattoria", None),
    (3, 7, 1, "Morning run club", "Riverside Park", None),
    (4, 11, 1, "Job interview: Senior Designer", "Video call", None),
    (5, 20, 3, "Rooftop birthday party", "The Skyline Bar", "Cocktail attire"),
    (6, None, 0, "Weekend hike", "Blue Ridge trail", None),
    (8, 10, 2, "Quarterly board review", "Board room", None),
    (9, 18, 2, "Gallery opening", "Modern Art Space", None),
    (12, 15, 5, "Friend's wedding", "St. Mary's Garden", "Garden ceremony, semi-formal"),
]


class MockCalendarProvider:
    name = "mock"

    def authorize_url(self, source: str, redirect_uri: str, state: str) -> str:
        return f"{redirect_uri}?{urlencode({'code': f'demo-{source}', 'state': state, 'source': source})}"

    def exchange_code(self, source: str, code: str, redirect_uri: str) -> ConnectionInfo:
        domain = "gmail.com" if source == "google" else "outlook.com"
        return ConnectionInfo(account_email=f"demo.user@{domain}")

    def list_events(self, source: str, connection: ConnectionInfo, start: datetime, end: datetime) -> list[ExternalEvent]:
        # Offsets count from the start day, so the demo calendar is always upcoming
        base = datetime.combine(start.astimezone(timezone.utc).date(), time(0), tzinfo=timezone.utc)
        events = []
        for index, (offset, hour, hours, title, location, description) in enumerate(DEMO_EVENTS):
            # Google and Outlook show different halves, so connecting both adds more
            if (index % 2 == 0) != (source == "google"):
                continue
            day = base + timedelta(days=offset)
            starts_at = day if hour is None else day + timedelta(hours=hour)
            # Earlier today still counts, so today's events show all day
            if not (base <= starts_at < end):
                continue
            stable = hashlib.sha1(f"{source}-{title}-{day.date()}".encode()).hexdigest()[:16]
            events.append(ExternalEvent(
                external_id=f"demo-{stable}",
                title=title,
                starts_at=starts_at,
                ends_at=None if hour is None else starts_at + timedelta(hours=hours),
                all_day=hour is None,
                location=location,
                description=description,
            ))
        return events


registry = ProviderRegistry("calendar", "calendar_provider")
registry.register("mock", MockCalendarProvider)


def get_calendar_provider() -> CalendarProvider:
    return registry.get()
