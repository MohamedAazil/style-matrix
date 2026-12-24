"""Subscription state changes shared by the demo checkout and the payment webhook."""
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.entitlements import FREE, PLANS, PRO, METRIC_PERIODS, entitlements_summary, get_limit, get_plan
from app.models import CheckoutSession, Notification, StyleProfile, Subscription, Trip, User

PERIOD_DAYS = 30

METRIC_LABELS = {
    "tryons": "Virtual try-ons",
    "chat_messages": "Stylist chat messages",
    "imports": "Order imports",
    "trips": "Trips planned",
    "style_profiles": "Style profiles",
    "listing_drafts": "Written resale listings",
}
PERIOD_LABELS = {"month": "this month", "day": "today", "total": "in total"}

# Shown on the pricing page next to the limits
PLAN_HIGHLIGHTS = {
    FREE: [
        "Unlimited wardrobe and outfit ideas",
        "3 virtual try-ons a month",
        "20 stylist chat messages a day",
        "1 trip and 1 style profile",
    ],
    PRO: [
        "Unlimited virtual try-ons",
        "Unlimited stylist chat and order imports",
        "Unlimited trips with packing lists",
        "Multiple style profiles, like Work and Weekend",
        "Priority access to new features",
    ],
}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def get_subscription(db: Session, user: User) -> Subscription | None:
    return db.query(Subscription).filter(Subscription.user_id == user.id).first()


def plans_catalog() -> list[dict]:
    return [
        {"id": plan_id, **{key: plan[key] for key in ("name", "price_cents", "currency", "interval")},
         "limits": plan["limits"], "highlights": PLAN_HIGHLIGHTS.get(plan_id, [])}
        for plan_id, plan in PLANS.items()
    ]


def total_usage(db: Session, user: User, metric: str) -> int:
    if metric == "trips":
        return db.query(Trip).filter(Trip.user_id == user.id).count()
    if metric == "style_profiles":
        return db.query(StyleProfile).filter(StyleProfile.user_id == user.id).count()
    return 0


def meters(db: Session, user: User, plan: str) -> list[dict]:
    summary = entitlements_summary(db, user)
    rows = []
    for metric, period in METRIC_PERIODS.items():
        used = summary["usage"].get(metric) if period != "total" else total_usage(db, user, metric)
        rows.append({
            "metric": metric,
            "label": METRIC_LABELS.get(metric, metric.replace("_", " ").capitalize()),
            "period": period,
            "period_label": PERIOD_LABELS[period],
            "used": used or 0,
            "limit": get_limit(plan, metric),
        })
    return rows


def subscription_dict(subscription: Subscription | None) -> dict | None:
    if subscription is None:
        return None
    return {
        "plan": subscription.plan,
        "status": subscription.status,
        "provider": subscription.provider,
        "current_period_end": subscription.current_period_end.isoformat() if subscription.current_period_end else None,
        "cancel_at_period_end": subscription.cancel_at_period_end,
        "has_portal": bool(subscription.provider_customer_id),
    }


def billing_overview(db: Session, user: User, mode: str) -> dict:
    plan = get_plan(db, user)
    return {
        "plan": plan,
        "mode": mode,
        "subscription": subscription_dict(get_subscription(db, user)),
        "plans": plans_catalog(),
        "meters": meters(db, user, plan),
    }


def activate_pro(db: Session, user: User, provider: str, customer_id: str | None = None,
                 subscription_id: str | None = None, period_end: datetime | None = None) -> Subscription:
    """Puts the user on Pro and leaves a note in their inbox. Commits."""
    subscription = get_subscription(db, user)
    was_pro = get_plan(db, user) == PRO
    if subscription is None:
        subscription = Subscription(user_id=user.id)
        db.add(subscription)
    subscription.plan = PRO
    subscription.status = "active"
    subscription.provider = provider
    subscription.provider_customer_id = customer_id or subscription.provider_customer_id
    subscription.provider_subscription_id = (subscription_id or subscription.provider_subscription_id
                                             or f"sub_demo_{uuid.uuid4().hex[:14]}")
    subscription.current_period_end = period_end or now_utc() + timedelta(days=PERIOD_DAYS)
    subscription.cancel_at_period_end = False
    if not was_pro:
        db.add(Notification(user_id=user.id, kind="billing", title="Welcome to Pro",
                            body="Unlimited try-ons, chat, trips and style profiles are now on.",
                            data={"url": "/pricing"}))
    db.commit()
    db.refresh(subscription)
    return subscription


def complete_checkout(db: Session, session: CheckoutSession, provider: str, customer_id: str | None = None,
                      subscription_id: str | None = None) -> Subscription | None:
    """Marks a checkout session paid and upgrades its user. Safe to call twice."""
    if session.status != "completed":
        session.status = "completed"
        session.completed_at = now_utc()
    user = db.get(User, session.user_id)
    if session.plan != PRO or user is None:
        db.commit()
        return None
    return activate_pro(db, user, provider, customer_id=customer_id, subscription_id=subscription_id)


def downgrade(db: Session, subscription: Subscription, status: str = "canceled") -> None:
    subscription.plan = FREE
    subscription.status = status
    subscription.cancel_at_period_end = False
    db.commit()


def parse_time(value) -> datetime | None:
    """Accepts a unix timestamp or an ISO string from a webhook payload."""
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value, tz=timezone.utc)
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None
