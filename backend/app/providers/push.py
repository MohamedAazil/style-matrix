"""Web push. The mock records what would have been sent, so the demo and tests
can see it; the in-app inbox (notifications table) works either way.

To add real Web Push, implement PushProvider (e.g. with pywebpush and the
VAPID_* settings) and register it: registry.register("webpush", WebPushProvider),
then set PUSH_PROVIDER=webpush.
"""
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol

from app.providers.base import ProviderRegistry


@dataclass
class PushMessage:
    endpoint: str
    title: str
    body: str = ""
    # Opened when the notification is tapped, e.g. "/notifications"
    url: str = "/"
    data: dict = field(default_factory=dict)
    p256dh: str | None = None
    auth: str | None = None


@dataclass
class PushResult:
    id: str
    # "sent", "failed" or "expired" (the subscription is gone; delete it)
    status: str
    provider: str
    error: str | None = None


class PushProvider(Protocol):
    name: str

    def send(self, message: PushMessage) -> PushResult: ...


class MockPushProvider:
    name = "mock"

    def __init__(self):
        # [(sent_at, PushMessage)]
        self.sent: list[tuple[datetime, PushMessage]] = []

    def send(self, message: PushMessage) -> PushResult:
        self.sent.append((datetime.now(timezone.utc), message))
        return PushResult(id=f"mockpush_{uuid.uuid4().hex[:12]}", status="sent", provider=self.name)


registry = ProviderRegistry("push", "push_provider")
registry.register("mock", MockPushProvider)


def get_push_provider() -> PushProvider:
    return registry.get()
