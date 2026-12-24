"""Gap analysis and shopping, resale of unworn items, and the Pro plan.

router         mounted at /api/money (signed-in user)
public_router  mounted at /api/public/money (no login: payment webhooks)
"""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings, provider_status
from app.database import get_db
from app.deps import get_current_db_user, require_feature
from app.entitlements import PRO, check_limit, consume, get_plan, is_pro
from app.models import AffiliateClick, BillingEvent, CheckoutSession, ClothingItem, ResaleListing, StyleProfile, User
from app.money import billing, gaps, profiles, resale as resale_logic
from app.providers import affiliate as affiliate_provider
from app.providers import payments as payments_provider
from app.providers import resale as resale_provider
from app.ratelimit import client_ip, enforce
from app.wardrobe_ops import active_items

router = APIRouter()
public_router = APIRouter()

shopping = [Depends(require_feature("shopping"))]
reselling = [Depends(require_feature("resale"))]
billing_on = [Depends(require_feature("billing"))]

# Typical affiliate commission, for the estimated earnings report
COMMISSION_RATE = 0.08


def _mode(kind: str) -> str:
    return provider_status(kind, get_settings())[0]


def _now() -> datetime:
    return datetime.now(timezone.utc)


# =============================================================================
# Shop the gaps
# =============================================================================

SlotName = Literal["top", "bottom", "full", "outer", "shoes", "accessory"]


@router.get("/shop/gaps", dependencies=shopping)
def shop_gaps(slot: SlotName | None = None, limit: int = Query(24, ge=1, le=60),
              db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    """Catalog products ranked by how many new outfits each would unlock."""
    catalog = affiliate_provider.get_affiliate_catalog()
    pieces = gaps.pieces_from_items(active_items(db, user.id).all())
    analysis = gaps.analyse(catalog.list_products(slot=slot), pieces)
    products = []
    for entry in analysis["products"][:limit]:
        product = entry.pop("product")
        products.append({**product.to_dict(), **entry})
    return {"mode": _mode("affiliate"), "summary": analysis["summary"], "products": products}


class ClickRequest(BaseModel):
    product_id: str = Field(min_length=1, max_length=100)
    placement: str = Field("shop_gaps", min_length=1, max_length=40, pattern=r"^[a-z0-9_\-]+$")


@router.post("/shop/click", dependencies=shopping)
def shop_click(body: ClickRequest, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    """Records the click for revenue reporting and returns the tracked merchant URL."""
    enforce(f"money:click:{user.id}", 60)
    catalog = affiliate_provider.get_affiliate_catalog()
    product = catalog.get_product(body.product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    url = catalog.tracking_url(product, user.user_id, body.placement)
    db.add(AffiliateClick(user_id=user.id, product_id=product.id, merchant=product.merchant, price=product.price,
                          placement=body.placement, url=url))
    db.commit()
    return {"url": url, "mode": _mode("affiliate")}


@router.get("/shop/clicks", dependencies=shopping)
def shop_clicks(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    """The user's own outbound clicks and the commission they would earn the app."""
    rows = db.query(AffiliateClick.merchant, func.count(AffiliateClick.id), func.coalesce(func.sum(AffiliateClick.price), 0.0)) \
        .filter(AffiliateClick.user_id == user.id).group_by(AffiliateClick.merchant).all()
    by_merchant = [
        {"merchant": merchant, "clicks": clicks, "click_value": round(value, 2),
         "estimated_commission": round(value * COMMISSION_RATE, 2)}
        for merchant, clicks, value in sorted(rows, key=lambda row: (-row[1], row[0] or ""))
    ]
    recent_rows = db.query(AffiliateClick).filter(AffiliateClick.user_id == user.id) \
        .order_by(AffiliateClick.created_at.desc(), AffiliateClick.id.desc()).limit(10).all()
    catalog = affiliate_provider.get_affiliate_catalog()
    recent = []
    for click in recent_rows:
        product = catalog.get_product(click.product_id)
        recent.append({"product_id": click.product_id, "name": product.name if product else click.product_id,
                       "merchant": click.merchant, "price": click.price, "placement": click.placement,
                       "created_at": click.created_at.isoformat()})
    return {
        "total_clicks": sum(row["clicks"] for row in by_merchant),
        "estimated_commission": round(sum(row["estimated_commission"] for row in by_merchant), 2),
        "commission_rate": COMMISSION_RATE,
        "by_merchant": by_merchant,
        "recent": recent,
    }


# =============================================================================
# Resell
# =============================================================================

PlatformName = Literal["ebay", "vinted", "depop"]
OPEN_STATUSES = ("draft", "listed")


def _owned_item(db: Session, user: User, item_id: int) -> ClothingItem:
    item = db.query(ClothingItem).filter(ClothingItem.id == item_id, ClothingItem.user_id == user.id).first()
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return item


def _owned_listing(db: Session, user: User, listing_id: int) -> ResaleListing:
    listing = db.query(ResaleListing).filter(ResaleListing.id == listing_id, ResaleListing.user_id == user.id).first()
    if listing is None:
        raise HTTPException(status_code=404, detail="Listing not found")
    return listing


def _open_listings_by_item(db: Session, user: User) -> dict[int, list[dict]]:
    grouped: dict[int, list[dict]] = {}
    for listing in db.query(ResaleListing).filter(ResaleListing.user_id == user.id,
                                                  ResaleListing.status.in_(OPEN_STATUSES)).order_by(ResaleListing.id):
        grouped.setdefault(listing.item_id, []).append(resale_logic.listing_dict(listing))
    return grouped


@router.get("/resale/candidates", dependencies=reselling)
def resale_candidates(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    """Items never worn, or not worn in six months, with a suggested price."""
    now = _now()
    stats = resale_logic.wear_stats(db, user.id)
    listings = _open_listings_by_item(db, user)
    candidates = []
    for item in active_items(db, user.id).order_by(ClothingItem.id).all():
        entry = resale_logic.quote(item, stats.get(item.id), now)
        if item.resale_status == "listed" or item.id in listings or resale_logic.is_candidate(entry, item, now):
            entry["listings"] = listings.get(item.id, [])
            candidates.append(entry)
    candidates.sort(key=lambda entry: (bool(entry["listings"]), -(entry["idle_days"] or 0), entry["item"]["id"]))
    return {
        "mode": _mode("resale"),
        "idle_days": resale_logic.IDLE_DAYS,
        "potential_value": round(sum(entry["suggested"]["price"] for entry in candidates), 2),
        "candidates": candidates,
    }


@router.get("/resale/items/{item_id}", dependencies=reselling)
def resale_item(item_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    """The same quote for any owned item, e.g. when opened from the wardrobe."""
    item = _owned_item(db, user, item_id)
    entry = resale_logic.quote(item, resale_logic.wear_stats(db, user.id).get(item.id))
    entry["listings"] = _open_listings_by_item(db, user).get(item.id, [])
    return entry


class DraftRequest(BaseModel):
    item_id: int
    platform: PlatformName


@router.post("/resale/drafts", dependencies=reselling)
def create_draft(body: DraftRequest, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    """A listing draft with written title, description and suggested price.
    Returns the open listing instead if this item is already on that platform."""
    item = _owned_item(db, user, body.item_id)
    if item.resale_status == "sold":
        raise HTTPException(status_code=409, detail="This item has already been sold")
    existing = db.query(ResaleListing).filter(
        ResaleListing.user_id == user.id, ResaleListing.item_id == item.id,
        ResaleListing.platform == body.platform, ResaleListing.status.in_(OPEN_STATUSES)).first()
    if existing:
        return resale_logic.listing_dict(existing, item)
    enforce(f"money:draft:{user.id}", 20)
    stats = resale_logic.wear_stats(db, user.id).get(item.id)
    entry = resale_logic.quote(item, stats)
    price = entry["suggested"]["price"]
    # Written drafts use the plan's allowance; past it the template writer still gives a draft
    try:
        consume(db, user, "listing_drafts")
        use_model = True
    except HTTPException as error:
        if error.status_code != 402:
            raise
        use_model = False
    text = resale_logic.write_listing(
        resale_logic.listing_facts(item, body.platform, price, worn=entry["last_worn_at"] is not None),
        use_model=use_model)
    listing = ResaleListing(user_id=user.id, item_id=item.id, platform=body.platform, title=text["title"],
                            description=text["description"], suggested_price=price, price=price, currency="USD")
    db.add(listing)
    db.commit()
    db.refresh(listing)
    return {**resale_logic.listing_dict(listing, item), "generated_by": text["generated_by"]}


class ListingUpdate(BaseModel):
    title: str | None = Field(None, min_length=3, max_length=resale_logic.TITLE_MAX)
    description: str | None = Field(None, max_length=resale_logic.DESCRIPTION_MAX)
    price: float | None = Field(None, gt=0, le=100000)


@router.patch("/resale/listings/{listing_id}", dependencies=reselling)
def update_listing(listing_id: int, body: ListingUpdate, db: Session = Depends(get_db),
                   user: User = Depends(get_current_db_user)):
    listing = _owned_listing(db, user, listing_id)
    if listing.status != "draft":
        raise HTTPException(status_code=409, detail="Only drafts can be edited")
    for field in ("title", "description", "price"):
        value = getattr(body, field)
        if value is not None:
            setattr(listing, field, value.strip() if isinstance(value, str) else round(value, 2))
    db.commit()
    db.refresh(listing)
    return resale_logic.listing_dict(listing, db.get(ClothingItem, listing.item_id))


@router.post("/resale/listings/{listing_id}/publish", dependencies=reselling)
def publish_listing(listing_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    listing = _owned_listing(db, user, listing_id)
    item = db.get(ClothingItem, listing.item_id)
    if listing.status != "draft":
        raise HTTPException(status_code=409, detail="This listing is already published or closed")
    if item.resale_status == "sold":
        raise HTTPException(status_code=409, detail="This item has already been sold")
    draft = resale_provider.ListingDraft(platform=listing.platform, title=listing.title,
                                         description=listing.description or "", price=listing.price or 0,
                                         currency=listing.currency, image_urls=[item.image_url] if item.image_url else [],
                                         category=resale_logic.category_name(item.category))
    try:
        result = resale_provider.get_resale_provider().publish(draft)
    except resale_provider.ResaleError as error:
        raise HTTPException(status_code=502, detail=f"The marketplace refused the listing: {error}")
    listing.status = result.status
    listing.external_id = result.external_id
    listing.external_url = result.url
    item.resale_status = "listed"
    db.commit()
    db.refresh(listing)
    return {**resale_logic.listing_dict(listing, item), "mode": _mode("resale")}


class SoldRequest(BaseModel):
    price: float | None = Field(None, gt=0, le=100000)


@router.post("/resale/listings/{listing_id}/sold", dependencies=reselling)
def mark_sold(listing_id: int, body: SoldRequest | None = None, db: Session = Depends(get_db),
              user: User = Depends(get_current_db_user)):
    """The item sold: it leaves the wardrobe and suggestions, and other listings close."""
    listing = _owned_listing(db, user, listing_id)
    if listing.status not in OPEN_STATUSES:
        raise HTTPException(status_code=409, detail="This listing is already closed")
    provider = resale_provider.get_resale_provider()
    now = _now()
    if body and body.price:
        listing.price = round(body.price, 2)
    listing.status = "sold"
    listing.sold_at = now
    if listing.external_id and hasattr(provider, "mark_sold"):
        provider.mark_sold(listing.external_id)
    others = db.query(ResaleListing).filter(ResaleListing.user_id == user.id, ResaleListing.item_id == listing.item_id,
                                            ResaleListing.id != listing.id, ResaleListing.status.in_(OPEN_STATUSES)).all()
    for other in others:
        if other.status == "listed" and other.external_id:
            try:
                provider.withdraw(other.platform, other.external_id)
            except resale_provider.ResaleError:
                pass
        other.status = "withdrawn"
    item = db.get(ClothingItem, listing.item_id)
    item.resale_status = "sold"
    item.sold_at = now
    db.commit()
    db.refresh(listing)
    return resale_logic.listing_dict(listing, item)


@router.post("/resale/listings/{listing_id}/withdraw", dependencies=reselling)
def withdraw_listing(listing_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    listing = _owned_listing(db, user, listing_id)
    if listing.status not in OPEN_STATUSES:
        raise HTTPException(status_code=409, detail="This listing is already closed")
    if listing.status == "listed" and listing.external_id:
        try:
            resale_provider.get_resale_provider().withdraw(listing.platform, listing.external_id)
        except resale_provider.ResaleError as error:
            raise HTTPException(status_code=502, detail=f"The marketplace refused: {error}")
    listing.status = "withdrawn"
    item = db.get(ClothingItem, listing.item_id)
    still_listed = db.query(ResaleListing).filter(ResaleListing.item_id == item.id, ResaleListing.id != listing.id,
                                                  ResaleListing.status == "listed").count()
    if item.resale_status == "listed" and not still_listed:
        item.resale_status = None
    db.commit()
    db.refresh(listing)
    return resale_logic.listing_dict(listing, item)


@router.get("/resale/listings", dependencies=reselling)
def list_listings(status: Literal["draft", "listed", "sold", "withdrawn"] | None = None,
                  db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    query = db.query(ResaleListing, ClothingItem).join(ClothingItem, ClothingItem.id == ResaleListing.item_id) \
        .filter(ResaleListing.user_id == user.id)
    if status:
        query = query.filter(ResaleListing.status == status)
    rows = query.order_by(ResaleListing.updated_at.desc(), ResaleListing.id.desc()).all()
    listings = [resale_logic.listing_dict(listing, item) for listing, item in rows]
    all_rows = db.query(ResaleListing).filter(ResaleListing.user_id == user.id).all()
    return {
        "mode": _mode("resale"),
        "stats": {
            "drafts": sum(1 for row in all_rows if row.status == "draft"),
            "listed": sum(1 for row in all_rows if row.status == "listed"),
            "sold": sum(1 for row in all_rows if row.status == "sold"),
            "earned": round(sum(row.price or 0 for row in all_rows if row.status == "sold"), 2),
            "asking": round(sum(row.price or 0 for row in all_rows if row.status == "listed"), 2),
        },
        "listings": listings,
    }


# =============================================================================
# Plans and billing
# =============================================================================

@router.get("/plan", dependencies=billing_on)
def current_plan(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    """Small and cheap, for the plan badge."""
    subscription = billing.get_subscription(db, user)
    return {"plan": get_plan(db, user), "mode": _mode("payments"),
            "cancel_at_period_end": bool(subscription and subscription.cancel_at_period_end)}


@router.get("/billing", dependencies=billing_on)
def billing_overview(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    return billing.billing_overview(db, user, _mode("payments"))


class CheckoutRequest(BaseModel):
    plan: Literal["pro"] = PRO


@router.post("/billing/checkout", dependencies=billing_on)
def start_checkout(body: CheckoutRequest | None = None, db: Session = Depends(get_db),
                   user: User = Depends(get_current_db_user)):
    plan = (body or CheckoutRequest()).plan
    if is_pro(db, user):
        raise HTTPException(status_code=409, detail="You're already on Pro")
    enforce(f"money:checkout:{user.id}", 10)
    app_url = get_settings().app_public_url
    provider = payments_provider.get_payments_provider()
    try:
        existing = billing.get_subscription(db, user)
        info = provider.create_checkout_session(user.user_id, plan, success_url=f"{app_url}/pricing?checkout=success",
                                                cancel_url=f"{app_url}/pricing?checkout=canceled",
                                                customer_id=existing.provider_customer_id if existing else None)
    except payments_provider.PaymentsError as error:
        raise HTTPException(status_code=502, detail=f"Checkout is unavailable: {error}")
    db.add(CheckoutSession(user_id=user.id, session_id=info.id, plan=plan, status=info.status, url=info.url))
    db.commit()
    return {"session_id": info.id, "url": info.url, "mode": _mode("payments")}


def _owned_session(db: Session, user: User, session_id: str) -> CheckoutSession:
    session = db.query(CheckoutSession).filter(CheckoutSession.session_id == session_id,
                                               CheckoutSession.user_id == user.id).first()
    if session is None:
        raise HTTPException(status_code=404, detail="Checkout session not found")
    return session


def _session_dict(session: CheckoutSession) -> dict:
    plan = billing.PLANS.get(session.plan, {})
    return {"session_id": session.session_id, "plan": session.plan, "plan_name": plan.get("name", session.plan),
            "price_cents": plan.get("price_cents"), "currency": plan.get("currency", "USD"),
            "interval": plan.get("interval"), "status": session.status,
            "highlights": billing.PLAN_HIGHLIGHTS.get(session.plan, []), "mode": _mode("payments")}


@router.get("/billing/checkout/{session_id}", dependencies=billing_on)
def get_checkout(session_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    return _session_dict(_owned_session(db, user, session_id))


def _demo_payments():
    provider = payments_provider.get_payments_provider()
    if not hasattr(provider, "complete_checkout_session"):
        raise HTTPException(status_code=400, detail="Demo checkout is only available in demo mode")
    return provider


@router.post("/billing/checkout/{session_id}/confirm", dependencies=billing_on)
def confirm_demo_checkout(session_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    """Demo mode stands in for the hosted payment page: confirming 'pays' and upgrades."""
    provider = _demo_payments()
    session = _owned_session(db, user, session_id)
    if session.status == "expired":
        raise HTTPException(status_code=409, detail="This checkout was canceled. Start a new one.")
    info = provider.complete_checkout_session(session_id)
    billing.complete_checkout(db, session, provider.name, customer_id=info.customer_id if info else None)
    return billing.billing_overview(db, user, _mode("payments"))


@router.post("/billing/checkout/{session_id}/cancel", dependencies=billing_on)
def cancel_checkout(session_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    session = _owned_session(db, user, session_id)
    if session.status == "open":
        session.status = "expired"
        db.commit()
    return _session_dict(session)


@router.post("/billing/portal", dependencies=billing_on)
def billing_portal(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    subscription = billing.get_subscription(db, user)
    if subscription is None or not subscription.provider_customer_id:
        raise HTTPException(status_code=400, detail="There is no subscription to manage yet")
    url = payments_provider.get_payments_provider().create_portal_url(
        subscription.provider_customer_id, f"{get_settings().app_public_url}/pricing")
    return {"url": url, "mode": _mode("payments")}


class CancelRequest(BaseModel):
    # Demo only: drop to Free right away instead of at the end of the period
    immediately: bool = False


@router.post("/billing/cancel", dependencies=billing_on)
def cancel_subscription(body: CancelRequest | None = None, db: Session = Depends(get_db),
                        user: User = Depends(get_current_db_user)):
    """Demo stand-in for the billing portal's cancel button."""
    _demo_payments()
    subscription = billing.get_subscription(db, user)
    if subscription is None or not is_pro(db, user):
        raise HTTPException(status_code=400, detail="You're not on a paid plan")
    if body and body.immediately:
        billing.downgrade(db, subscription)
    else:
        subscription.cancel_at_period_end = True
        db.commit()
    return billing.billing_overview(db, user, _mode("payments"))


@router.post("/billing/resume", dependencies=billing_on)
def resume_subscription(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    _demo_payments()
    subscription = billing.get_subscription(db, user)
    if subscription is None or not is_pro(db, user):
        raise HTTPException(status_code=400, detail="You're not on a paid plan")
    subscription.cancel_at_period_end = False
    db.commit()
    return billing.billing_overview(db, user, _mode("payments"))


# --- Payment webhook (public) -------------------------------------------------

def _handle_event(db: Session, provider_name: str, event: payments_provider.WebhookEvent) -> int | None:
    """Applies one webhook event. Returns the user it concerned, if any."""
    data = event.data or {}
    if event.type == "checkout.session.completed":
        session_id = data.get("session_id") or data.get("id")
        session = db.query(CheckoutSession).filter(CheckoutSession.session_id == session_id).first() if session_id else None
        if session is None:
            return None
        billing.complete_checkout(db, session, provider_name, customer_id=data.get("customer_id") or data.get("customer"),
                                  subscription_id=data.get("subscription_id") or data.get("subscription"))
        return session.user_id

    if event.type in ("customer.subscription.updated", "customer.subscription.deleted", "invoice.payment_failed"):
        from app.models import Subscription

        subscription_id = data.get("subscription_id") or data.get("subscription")
        customer_id = data.get("customer_id") or data.get("customer")
        query = db.query(Subscription)
        if subscription_id:
            subscription = query.filter(Subscription.provider_subscription_id == subscription_id).first()
        elif customer_id:
            subscription = query.filter(Subscription.provider_customer_id == customer_id).first()
        else:
            subscription = None
        if subscription is None:
            return None
        if event.type == "customer.subscription.deleted":
            billing.downgrade(db, subscription)
        elif event.type == "invoice.payment_failed":
            subscription.status = "past_due"
            db.commit()
        else:
            status = data.get("status")
            if status in ("active", "past_due", "canceled"):
                subscription.status = status
                if status == "canceled":
                    subscription.plan = "free"
            period_end = billing.parse_time(data.get("current_period_end"))
            if period_end:
                subscription.current_period_end = period_end
            if "cancel_at_period_end" in data:
                subscription.cancel_at_period_end = bool(data["cancel_at_period_end"])
            db.commit()
        return subscription.user_id
    return None


@public_router.post("/webhooks/payments")
async def payments_webhook(request: Request, db: Session = Depends(get_db),
                           x_payments_signature: str | None = Header(default=None),
                           stripe_signature: str | None = Header(default=None)):
    enforce(f"money:webhook:{client_ip(request)}", 120)
    payload = await request.body()
    provider = payments_provider.get_payments_provider()
    try:
        event = provider.parse_webhook(payload, x_payments_signature or stripe_signature)
    except payments_provider.WebhookNotConfigured:
        raise HTTPException(status_code=503, detail="webhook not configured")
    except payments_provider.InvalidSignature:
        raise HTTPException(status_code=400, detail="Invalid signature")
    except payments_provider.PaymentsError:
        raise HTTPException(status_code=400, detail="Malformed event")

    if db.query(BillingEvent).filter(BillingEvent.event_id == event.id).first():
        return {"received": True, "duplicate": True}
    record = BillingEvent(provider=provider.name, event_id=event.id, event_type=event.type, payload=event.data)
    db.add(record)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return {"received": True, "duplicate": True}
    user_id = _handle_event(db, provider.name, event)
    if user_id is not None:
        record.user_id = user_id
        db.commit()
    return {"received": True, "duplicate": False}


# =============================================================================
# Style profiles
# =============================================================================

class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=profiles.NAME_MAX)
    description: str = Field("", max_length=profiles.DESCRIPTION_MAX)
    activate: bool = True


class ProfileUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=profiles.NAME_MAX)
    description: str | None = Field(None, max_length=profiles.DESCRIPTION_MAX)


def _profiles_response(db: Session, user: User) -> dict:
    pro = is_pro(db, user)
    rows = profiles.list_profiles(db, user.id)
    first_id = rows[0].id if rows else None
    return {
        "plan": PRO if pro else "free",
        "limit": billing.get_limit(get_plan(db, user), "style_profiles"),
        "profiles": [profiles.profile_dict(row, locked=not pro and row.id != first_id) for row in rows],
        "active_id": next((row.id for row in rows if row.is_active), None),
        "presets": profiles.PRESETS,
    }


def _owned_profile(db: Session, user: User, profile_id: int) -> StyleProfile:
    profile = db.query(StyleProfile).filter(StyleProfile.id == profile_id, StyleProfile.user_id == user.id).first()
    if profile is None:
        raise HTTPException(status_code=404, detail="Profile not found")
    return profile


def _activate(db: Session, user: User, profile: StyleProfile | None):
    db.query(StyleProfile).filter(StyleProfile.user_id == user.id).update({StyleProfile.is_active: False})
    if profile is not None:
        profile.is_active = True


def _require_usable(db: Session, user: User, profile: StyleProfile):
    if not profiles.usable(db, user, profile):
        raise HTTPException(status_code=402, detail={
            "code": "pro_required",
            "message": "Switching between style profiles is a Pro feature.",
            "plan": "free",
        })


@router.get("/profiles", dependencies=billing_on)
def list_style_profiles(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    return _profiles_response(db, user)


@router.post("/profiles", dependencies=billing_on)
def create_style_profile(body: ProfileIn, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    count = db.query(StyleProfile).filter(StyleProfile.user_id == user.id).count()
    check_limit(db, user, "style_profiles", current=count)
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Give the profile a name")
    if db.query(StyleProfile).filter(StyleProfile.user_id == user.id, func.lower(StyleProfile.name) == name.lower()).first():
        raise HTTPException(status_code=409, detail="You already have a profile with that name")
    profile = StyleProfile(user_id=user.id, name=name, description=body.description.strip() or None)
    db.add(profile)
    db.flush()
    if body.activate:
        _activate(db, user, profile)
    db.commit()
    return _profiles_response(db, user)


@router.patch("/profiles/{profile_id}", dependencies=billing_on)
def update_style_profile(profile_id: int, body: ProfileUpdate, db: Session = Depends(get_db),
                         user: User = Depends(get_current_db_user)):
    profile = _owned_profile(db, user, profile_id)
    if body.name is not None:
        name = body.name.strip()
        clash = db.query(StyleProfile).filter(StyleProfile.user_id == user.id, StyleProfile.id != profile.id,
                                              func.lower(StyleProfile.name) == name.lower()).first()
        if not name or clash:
            raise HTTPException(status_code=409, detail="You already have a profile with that name")
        profile.name = name
    if body.description is not None:
        profile.description = body.description.strip() or None
    db.commit()
    return _profiles_response(db, user)


@router.post("/profiles/{profile_id}/activate", dependencies=billing_on)
def activate_style_profile(profile_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    profile = _owned_profile(db, user, profile_id)
    _require_usable(db, user, profile)
    _activate(db, user, profile)
    db.commit()
    return _profiles_response(db, user)


@router.post("/profiles/deactivate", dependencies=billing_on)
def deactivate_style_profiles(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    _activate(db, user, None)
    db.commit()
    return _profiles_response(db, user)


@router.delete("/profiles/{profile_id}", dependencies=billing_on)
def delete_style_profile(profile_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    db.delete(_owned_profile(db, user, profile_id))
    db.commit()
    return _profiles_response(db, user)
