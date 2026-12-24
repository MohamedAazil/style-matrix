"""Plans, limits and usage counters.

Any feature can gate itself with these helpers:

    from app.entitlements import consume, require_pro

    consume(db, user, "tryons")          # 402 once the monthly allowance is used up
    @router.post(..., dependencies=[Depends(require_pro)])

A 402 response carries {"code": "limit_reached" | "pro_required", ...} in its
detail, which the frontend turns into the upgrade prompt.
"""
from datetime import datetime, timezone

from fastapi import Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_db_user
from app.models import Subscription, UsageCounter, User

FREE = "free"
PRO = "pro"

# None means unlimited
PLANS = {
    FREE: {
        "name": "Free",
        "price_cents": 0,
        "currency": "USD",
        "interval": "month",
        "limits": {
            "tryons": 3,
            "trips": 1,
            "chat_messages": 20,
            "imports": 10,
            "style_profiles": 1,
            "listing_drafts": 20,
        },
    },
    PRO: {
        "name": "Pro",
        "price_cents": 799,
        "currency": "USD",
        "interval": "month",
        "limits": {
            "tryons": None,
            "trips": None,
            "chat_messages": None,
            "imports": None,
            "style_profiles": None,
            "listing_drafts": None,
        },
    },
}

# How each metric is counted: "month" and "day" use usage_counters for that
# period; "total" means the caller passes the current count (e.g. active trips).
METRIC_PERIODS = {
    "tryons": "month",
    "chat_messages": "day",
    "imports": "month",
    "trips": "total",
    "style_profiles": "total",
    # Written resale listings (the model call); when used up the template writer takes over
    "listing_drafts": "month",
}


def period_key(metric: str, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    period = METRIC_PERIODS[metric]
    if period == "month":
        return now.strftime("%Y-%m")
    if period == "day":
        return now.strftime("%Y-%m-%d")
    return "total"


def get_plan(db: Session, user: User) -> str:
    subscription = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if subscription is None or subscription.plan != PRO or subscription.status not in ("active", "past_due"):
        return FREE
    end = subscription.current_period_end
    if end is not None and end < datetime.now(timezone.utc):
        return FREE
    return PRO


def is_pro(db: Session, user: User) -> bool:
    return get_plan(db, user) == PRO


def get_limit(plan: str, metric: str) -> int | None:
    return PLANS[plan]["limits"][metric]


def get_usage(db: Session, user: User, metric: str) -> int:
    counter = db.query(UsageCounter).filter(
        UsageCounter.user_id == user.id,
        UsageCounter.metric == metric,
        UsageCounter.period == period_key(metric),
    ).first()
    return counter.count if counter else 0


def _limit_error(plan: str, metric: str, limit: int, used: int) -> HTTPException:
    return HTTPException(status_code=402, detail={
        "code": "limit_reached",
        "message": f"The {PLANS[plan]['name']} plan includes {limit} {metric.replace('_', ' ')}. Upgrade to Pro for more.",
        "metric": metric,
        "limit": limit,
        "used": used,
        "plan": plan,
    })


def check_limit(db: Session, user: User, metric: str, current: int | None = None, amount: int = 1) -> None:
    """Raises 402 if `amount` more of `metric` would go over the plan's limit.

    For "total" metrics pass `current`, the count that already exists. For per-period
    metrics this is only a pre-check; use `consume` to actually take the allowance."""
    if metric not in METRIC_PERIODS:
        raise KeyError(f"Unknown metric: {metric}")
    plan = get_plan(db, user)
    limit = get_limit(plan, metric)
    if limit is None:
        return
    used = current if current is not None else get_usage(db, user, metric)
    if used + amount > limit:
        raise _limit_error(plan, metric, limit, used)


def increment_usage(db: Session, user: User, metric: str, amount: int = 1) -> int:
    """Adds to this period's counter and commits. Returns the new count."""
    statement = insert(UsageCounter).values(
        user_id=user.id, metric=metric, period=period_key(metric), count=amount,
    ).on_conflict_do_update(
        constraint="uq_usage_counters_user_metric_period",
        set_={"count": UsageCounter.count + amount},
    ).returning(UsageCounter.count)
    count = db.execute(statement).scalar_one()
    db.commit()
    return count


def consume(db: Session, user: User, metric: str, amount: int = 1) -> int:
    """Takes `amount` of this period's allowance in one atomic statement and commits.
    Returns the new count, or raises 402 when it would go over the limit (nothing is taken).

    The limit is checked inside the upsert (ON CONFLICT ... WHERE count + amount <= limit),
    so concurrent requests cannot both squeeze past it. For per-period metrics only."""
    if metric not in METRIC_PERIODS:
        raise KeyError(f"Unknown metric: {metric}")
    if METRIC_PERIODS[metric] == "total":
        raise ValueError(f"{metric} is counted by the caller; use check_limit(current=...)")
    plan = get_plan(db, user)
    limit = get_limit(plan, metric)
    if limit is None:
        return increment_usage(db, user, metric, amount)
    if amount > limit:
        raise _limit_error(plan, metric, limit, get_usage(db, user, metric))
    statement = insert(UsageCounter).values(
        user_id=user.id, metric=metric, period=period_key(metric), count=amount,
    ).on_conflict_do_update(
        constraint="uq_usage_counters_user_metric_period",
        set_={"count": UsageCounter.count + amount},
        where=(UsageCounter.count + amount) <= limit,
    ).returning(UsageCounter.count)
    count = db.execute(statement).scalar_one_or_none()
    if count is None:
        raise _limit_error(plan, metric, limit, get_usage(db, user, metric))
    db.commit()
    return count


def refund(db: Session, user: User, metric: str, amount: int = 1) -> None:
    """Gives back allowance taken by `consume` when the work it paid for did not happen. Commits."""
    db.query(UsageCounter).filter(
        UsageCounter.user_id == user.id,
        UsageCounter.metric == metric,
        UsageCounter.period == period_key(metric),
    ).update({"count": func.greatest(UsageCounter.count - amount, 0)}, synchronize_session=False)
    db.commit()


def require_pro(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)) -> User:
    """Dependency for Pro-only endpoints."""
    if not is_pro(db, user):
        raise HTTPException(status_code=402, detail={
            "code": "pro_required",
            "message": "This is a Pro feature.",
            "plan": FREE,
        })
    return user


def entitlements_summary(db: Session, user: User) -> dict:
    """The plan, its limits and this period's usage, for the pricing page and badges."""
    plan = get_plan(db, user)
    return {
        "plan": plan,
        "limits": PLANS[plan]["limits"],
        "usage": {
            metric: get_usage(db, user, metric)
            for metric, period in METRIC_PERIODS.items()
            if period != "total"
        },
    }
