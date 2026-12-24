"""Payments: subscription checkout, billing portal, webhooks and one-off charges.

The mock never takes money. Its checkout URL opens a demo page in the app
(/billing/demo-checkout?session=...) where the user confirms; the billing
feature then marks the session complete. A Stripe provider would implement
PaymentsProvider with the same methods and be selected with PAYMENTS_PROVIDER=stripe.
"""
import hashlib
import hmac
import json
import secrets
import uuid
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlencode

from app.config import env_bool, get_settings
from app.providers.base import ProviderRegistry

# Share the marketplace keeps from each stylist booking
PLATFORM_FEE_RATE = 0.20


class PaymentsError(Exception):
    pass


class InvalidSignature(PaymentsError):
    pass


class WebhookNotConfigured(PaymentsError):
    """No signing secret is set, so events cannot be trusted."""


def insecure_webhooks_allowed() -> bool:
    """Unsigned webhooks are only accepted when explicitly opted into for a local demo."""
    return env_bool("PAYMENTS_WEBHOOK_INSECURE_DEMO", False)


def new_customer_id() -> str:
    return f"cus_demo_{secrets.token_hex(10)}"


@dataclass
class CheckoutSessionInfo:
    id: str
    url: str
    # "open", "completed" or "expired"
    status: str
    plan: str
    customer_id: str | None = None


@dataclass
class WebhookEvent:
    id: str
    # e.g. "checkout.session.completed", "customer.subscription.deleted"
    type: str
    data: dict = field(default_factory=dict)


@dataclass
class ChargeResult:
    id: str
    # "succeeded" or "failed"
    status: str
    amount_cents: int
    currency: str
    fee_cents: int = 0


class PaymentsProvider(Protocol):
    name: str

    def create_checkout_session(self, user_ref: str, plan: str, success_url: str, cancel_url: str,
                                customer_id: str | None = None) -> CheckoutSessionInfo: ...

    def retrieve_checkout_session(self, session_id: str) -> CheckoutSessionInfo | None: ...

    def create_portal_url(self, customer_id: str, return_url: str) -> str: ...

    def parse_webhook(self, payload: bytes, signature: str | None) -> WebhookEvent: ...

    def charge(self, amount_cents: int, currency: str, description: str, customer_ref: str) -> ChargeResult: ...


def platform_fee(amount_cents: int) -> int:
    return round(amount_cents * PLATFORM_FEE_RATE)


def sign_payload(payload: bytes, secret: str) -> str:
    """HMAC-SHA256 hex signature, as the mock webhook expects in the signature header."""
    return hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()


class MockPaymentsProvider:
    name = "mock"

    def __init__(self):
        self.sessions: dict[str, CheckoutSessionInfo] = {}
        self.charges: list[ChargeResult] = []

    def create_checkout_session(self, user_ref: str, plan: str, success_url: str, cancel_url: str,
                                customer_id: str | None = None) -> CheckoutSessionInfo:
        """`customer_id` reuses the user's stored customer; otherwise a random one is issued
        (never derived from the user id, so it cannot be guessed)."""
        session_id = f"cs_demo_{uuid.uuid4().hex}"
        url = f"{get_settings().app_public_url}/billing/demo-checkout?{urlencode({'session': session_id, 'plan': plan})}"
        session = CheckoutSessionInfo(id=session_id, url=url, status="open", plan=plan,
                                      customer_id=customer_id or new_customer_id())
        self.sessions[session_id] = session
        return session

    def retrieve_checkout_session(self, session_id: str) -> CheckoutSessionInfo | None:
        return self.sessions.get(session_id)

    def complete_checkout_session(self, session_id: str) -> CheckoutSessionInfo | None:
        """Demo only: what the hosted checkout would do when the user pays."""
        session = self.sessions.get(session_id)
        if session:
            session.status = "completed"
        return session

    def create_portal_url(self, customer_id: str, return_url: str) -> str:
        return f"{get_settings().app_public_url}/pricing?{urlencode({'portal': 'demo', 'customer': customer_id})}"

    def parse_webhook(self, payload: bytes, signature: str | None) -> WebhookEvent:
        secret = get_settings().payments_webhook_secret
        if secret:
            if not signature or not hmac.compare_digest(sign_payload(payload, secret), signature):
                raise InvalidSignature("Bad webhook signature")
        elif not insecure_webhooks_allowed():
            raise WebhookNotConfigured("PAYMENTS_WEBHOOK_SECRET is not set")
        try:
            body = json.loads(payload or b"{}")
            return WebhookEvent(id=body["id"], type=body["type"], data=body.get("data") or {})
        except (ValueError, KeyError, TypeError) as error:
            raise PaymentsError("Malformed webhook payload") from error

    def charge(self, amount_cents: int, currency: str, description: str, customer_ref: str) -> ChargeResult:
        result = ChargeResult(id=f"ch_demo_{uuid.uuid4().hex[:16]}", status="succeeded",
                              amount_cents=amount_cents, currency=currency, fee_cents=platform_fee(amount_cents))
        self.charges.append(result)
        return result


registry = ProviderRegistry("payments", "payments_provider")
registry.register("mock", MockPaymentsProvider)


def get_payments_provider() -> PaymentsProvider:
    return registry.get()
