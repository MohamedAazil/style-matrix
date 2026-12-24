"""Human stylist marketplace: profiles, paid wardrobe reviews, and the stylist desk.

Clients pick items to share and pay through the payments provider (a demo one by
default). A stylist sees only requests assigned to them, and only the items the
client put in each request. Demo stylists have no account, so they answer paid
requests automatically with outfits built from the shared items.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_db_user, require_feature
from app.models import ClothingItem, Stylist, StylistRequest, User
from app.outfit_rules import slot_for_category
from app.providers import payments
from app.ratelimit import enforce
from app.social.common import notify, now
from app.wardrobe_ops import get_owned_items

MAX_REQUEST_ITEMS = 30
MAX_OUTFITS = 6
STATUSES = ("pending_payment", "paid", "in_review", "completed", "canceled")
OPEN_STATUSES = ("pending_payment", "paid", "in_review")

DEMO_STYLISTS = [
    {
        "name": "Maya Okafor",
        "headline": "Capsule wardrobes for busy professionals",
        "bio": "Ten years dressing founders and consultants. I build a week of outfits from what you already own, then point out the one or two pieces that would unlock the most new combinations.",
        "specialties": ["Capsule wardrobe", "Workwear", "Minimalism"],
        "price_cents": 4900, "rating": 4.9, "review_count": 212,
        "avatar_url": "https://placehold.co/160x160/1e1b4b/c7d2fe?text=MO",
    },
    {
        "name": "Leo Marchetti",
        "headline": "Smart-casual and menswear refreshes",
        "bio": "Former buyer for a Milan menswear house. Expect honest notes on fit, proportion and colour, and outfits you can wear on Monday.",
        "specialties": ["Menswear", "Smart casual", "Fit"],
        "price_cents": 3900, "rating": 4.8, "review_count": 147,
        "avatar_url": "https://placehold.co/160x160/172554/bfdbfe?text=LM",
    },
    {
        "name": "Priya Raman",
        "headline": "Colour, events and occasion dressing",
        "bio": "Weddings, galas, first dates and big presentations. I work out what flatters you and plan looks around the events on your calendar.",
        "specialties": ["Colour analysis", "Events", "Occasion wear"],
        "price_cents": 5900, "rating": 4.9, "review_count": 98,
        "avatar_url": "https://placehold.co/160x160/4c0519/fecdd3?text=PR",
    },
    {
        "name": "Sam Lindqvist",
        "headline": "Sustainable style on a budget",
        "bio": "Wear more of what you own and buy less. I find the forgotten pieces in your wardrobe and pair them with your favourites.",
        "specialties": ["Sustainable", "Budget", "Streetwear"],
        "price_cents": 2900, "rating": 4.7, "review_count": 64,
        "avatar_url": "https://placehold.co/160x160/052e16/bbf7d0?text=SL",
    },
]

router = APIRouter(dependencies=[Depends(require_feature("stylists"))])


class RequestIn(BaseModel):
    stylist_id: int
    item_ids: list[int] = Field(min_length=1, max_length=MAX_REQUEST_ITEMS)
    goals: str | None = Field(default=None, max_length=2000)


class StylistProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    headline: str | None = Field(default=None, max_length=120)
    bio: str | None = Field(default=None, max_length=2000)
    specialties: list[str] = Field(default_factory=list, max_length=8)
    price_cents: int = Field(ge=500, le=100000)
    active: bool = True


class OutfitIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    item_ids: list[int] = Field(min_length=1, max_length=10)


class ReplyIn(BaseModel):
    notes: str = Field(min_length=1, max_length=5000)
    outfits: list[OutfitIn] = Field(default_factory=list, max_length=MAX_OUTFITS)


def ensure_demo_stylists(db: Session) -> None:
    """Adds the demo stylists once. Safe to call on every request."""
    existing = {name for (name,) in db.query(Stylist.name).filter(Stylist.is_demo.is_(True))}
    missing = [data for data in DEMO_STYLISTS if data["name"] not in existing]
    for data in missing:
        db.add(Stylist(is_demo=True, active=True, currency="USD", **data))
    if missing:
        db.commit()


def stylist_view(stylist: Stylist) -> dict:
    fee = payments.platform_fee(stylist.price_cents)
    return {
        "id": stylist.id,
        "name": stylist.name,
        "headline": stylist.headline,
        "bio": stylist.bio,
        "avatar_url": stylist.avatar_url,
        "specialties": stylist.specialties or [],
        "price_cents": stylist.price_cents,
        "platform_fee_cents": fee,
        "stylist_payout_cents": stylist.price_cents - fee,
        "currency": stylist.currency,
        "rating": stylist.rating,
        "review_count": stylist.review_count,
        "is_demo": stylist.is_demo,
        "active": stylist.active,
    }


def items_for(db: Session, request: StylistRequest, ids: list[int] | None = None) -> dict[int, ClothingItem]:
    """The client's items in this request (optionally a subset), keyed by id. Never anything outside item_ids."""
    allowed = set(request.item_ids)
    wanted = [item_id for item_id in (ids if ids is not None else request.item_ids) if item_id in allowed]
    if not wanted:
        return {}
    return {item.id: item for item in db.query(ClothingItem).filter(
        ClothingItem.id.in_(wanted), ClothingItem.user_id == request.client_user_id)}


def item_view(item: ClothingItem, detailed: bool = False) -> dict:
    view = {"id": item.id, "url": item.image_url, "category": item.category}
    if detailed:
        view.update({"name": item.name, "color": item.color, "brand": item.brand})
    return view


def request_view(db: Session, request: StylistRequest, for_stylist: bool = False) -> dict:
    items = items_for(db, request)
    outfits = []
    for outfit in request.recommended_outfits or []:
        outfits.append({"name": outfit.get("name"),
                        "items": [item_view(items[item_id]) for item_id in outfit.get("item_ids", []) if item_id in items]})
    view = {
        "id": request.id,
        "status": request.status,
        "goals": request.goals,
        "price_cents": request.price_cents,
        "platform_fee_cents": request.platform_fee_cents,
        "stylist_payout_cents": request.price_cents - request.platform_fee_cents,
        "currency": request.currency,
        "payment_reference": request.payment_reference,
        "notes": request.notes,
        "recommended_outfits": outfits,
        "items": [item_view(items[item_id], detailed=for_stylist) for item_id in request.item_ids if item_id in items],
        "item_count": len(request.item_ids),
        "created_at": request.created_at,
        "updated_at": request.updated_at,
        "completed_at": request.completed_at,
    }
    if for_stylist:
        # Clients stay anonymous to stylists
        view["client_label"] = f"Client #{request.client_user_id:04d}"
    else:
        view["stylist"] = stylist_view(request.stylist)
    return view


# ---------------------------------------------------------------------------
# Marketplace (client side)
# ---------------------------------------------------------------------------

@router.get("/stylists")
def list_stylists(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    ensure_demo_stylists(db)
    stylists = (db.query(Stylist).filter(Stylist.active.is_(True))
                .order_by(Stylist.is_demo, Stylist.rating.desc().nulls_last(), Stylist.id).all())
    return {"results": [stylist_view(stylist) for stylist in stylists if stylist.user_id != user.id],
            "platform_fee_rate": payments.PLATFORM_FEE_RATE}


@router.get("/stylists/{stylist_id}")
def get_stylist(stylist_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    ensure_demo_stylists(db)
    stylist = db.query(Stylist).filter(Stylist.id == stylist_id, Stylist.active.is_(True)).first()
    if stylist is None:
        raise HTTPException(status_code=404, detail="Stylist not found")
    return stylist_view(stylist)


def own_request(db: Session, user: User, request_id: int) -> StylistRequest:
    request = db.query(StylistRequest).filter(StylistRequest.id == request_id, StylistRequest.client_user_id == user.id).first()
    if request is None:
        raise HTTPException(status_code=404, detail="Request not found")
    return request


@router.post("/stylist-requests", status_code=201)
def create_request(body: RequestIn, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    enforce(f"stylist-request:{user.id}", 20, 3600)
    stylist = db.query(Stylist).filter(Stylist.id == body.stylist_id, Stylist.active.is_(True)).first()
    if stylist is None:
        raise HTTPException(status_code=404, detail="Stylist not found")
    if stylist.user_id == user.id:
        raise HTTPException(status_code=400, detail="You can't book a review with yourself")
    items = get_owned_items(db, user.id, body.item_ids)
    goals = (body.goals or "").strip() or None
    request = StylistRequest(
        client_user_id=user.id, stylist_id=stylist.id, item_ids=[item.id for item in items], goals=goals,
        status="pending_payment", price_cents=stylist.price_cents,
        platform_fee_cents=payments.platform_fee(stylist.price_cents), currency=stylist.currency,
    )
    db.add(request)
    db.commit()
    db.refresh(request)
    return request_view(db, request)


@router.get("/stylist-requests")
def list_requests(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    requests = (db.query(StylistRequest).filter(StylistRequest.client_user_id == user.id)
                .order_by(StylistRequest.id.desc()).limit(50).all())
    return {"results": [request_view(db, request) for request in requests]}


@router.get("/stylist-requests/{request_id}")
def get_request(request_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    return request_view(db, own_request(db, user, request_id))


@router.post("/stylist-requests/{request_id}/pay")
def pay_request(request_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    request = own_request(db, user, request_id)
    if request.status != "pending_payment":
        raise HTTPException(status_code=409, detail="This request is already paid or closed")
    try:
        charge = payments.get_payments_provider().charge(
            request.price_cents, request.currency, f"Wardrobe review with {request.stylist.name}", f"user:{user.id}")
    except payments.PaymentsError as error:
        raise HTTPException(status_code=502, detail=f"Payment failed: {error}")
    if charge.status != "succeeded":
        raise HTTPException(status_code=402, detail="Payment was declined")
    request.status = "paid"
    request.payment_reference = charge.id
    if request.stylist.is_demo:
        demo_reply(db, request)
    elif request.stylist.user_id:
        notify(db, request.stylist.user_id, "stylist_request", "New wardrobe review",
               "A client booked a review and shared their wardrobe with you.", f"/stylist-desk?request={request.id}")
    db.commit()
    db.refresh(request)
    return request_view(db, request)


@router.post("/stylist-requests/{request_id}/cancel")
def cancel_request(request_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    request = own_request(db, user, request_id)
    if request.status not in ("pending_payment", "paid"):
        raise HTTPException(status_code=409, detail="Only requests the stylist hasn't started can be canceled")
    request.status = "canceled"
    db.commit()
    return request_view(db, request)


# ---------------------------------------------------------------------------
# Demo stylists answer on their own
# ---------------------------------------------------------------------------

def build_outfits(items: list[ClothingItem], limit: int = 3) -> list[dict]:
    """Simple slot-based outfits from the shared items: a top or dress, bottoms, shoes, and a layer."""
    by_slot: dict[str, list[ClothingItem]] = {}
    for item in items:
        by_slot.setdefault(slot_for_category(item.category) or "other", []).append(item)

    def pick(slot: str, index: int) -> ClothingItem | None:
        pool = by_slot.get(slot) or []
        return pool[index % len(pool)] if pool else None

    names = ["Everyday go-to", "Smart and sharp", "Weekend easy", "Evening out", "Layered look", "Fresh combo"]
    outfits, seen = [], set()
    for index in range(limit * 2):
        pieces = []
        if by_slot.get("full") and (index % 2 == 1 or not (by_slot.get("top") and by_slot.get("bottom"))):
            pieces.append(pick("full", index))
        else:
            pieces += [pick("top", index), pick("bottom", index)]
        pieces += [pick("outer", index) if index % 2 else None, pick("shoes", index), pick("accessory", index) if index % 3 == 0 else None]
        ids = list(dict.fromkeys(piece.id for piece in pieces if piece is not None))
        if len(ids) >= 2 and tuple(sorted(ids)) not in seen:
            seen.add(tuple(sorted(ids)))
            outfits.append({"name": names[len(outfits) % len(names)], "item_ids": ids})
        if len(outfits) >= limit:
            break
    return outfits


def demo_reply(db: Session, request: StylistRequest) -> None:
    items = [item for item in items_for(db, request).values()]
    items.sort(key=lambda item: request.item_ids.index(item.id))
    outfits = build_outfits(items)
    slots = {slot_for_category(item.category) for item in items}
    gaps = [label for slot, label in (("shoes", "a versatile pair of shoes"), ("outer", "a light layer such as a blazer or overshirt"),
                                      ("bottom", "a neutral pair of trousers")) if slot not in slots]
    goal = f'You said: "{request.goals}". ' if request.goals else ""
    lines = [
        f"Thanks for sharing {len(items)} pieces with me. {goal}Here is how I would wear what you already own.",
        f"I've put together {len(outfits)} outfit{'s' if len(outfits) != 1 else ''} below." if outfits else
        "I couldn't build complete outfits from these pieces alone, so share a few more items next time.",
    ]
    if gaps:
        lines.append("To get more combinations, the gap I'd fill first is " + gaps[0] + ".")
    lines.append(f"Warmly, {request.stylist.name}")
    request.notes = "\n\n".join(lines)
    request.recommended_outfits = outfits
    request.status = "completed"
    request.completed_at = now()
    notify(db, request.client_user_id, "stylist_reply", f"{request.stylist.name} replied",
           "Your wardrobe review is ready.", f"/stylists?request={request.id}")


# ---------------------------------------------------------------------------
# Stylist desk (users with the stylist role)
# ---------------------------------------------------------------------------

def my_stylist(db: Session, user: User) -> Stylist:
    stylist = db.query(Stylist).filter(Stylist.user_id == user.id).first()
    if stylist is None:
        raise HTTPException(status_code=403, detail="Set up a stylist profile to use the stylist desk")
    return stylist


def assigned_request(db: Session, stylist: Stylist, request_id: int) -> StylistRequest:
    request = db.query(StylistRequest).filter(
        StylistRequest.id == request_id, StylistRequest.stylist_id == stylist.id,
        StylistRequest.status.in_(("paid", "in_review", "completed"))).first()
    if request is None:
        raise HTTPException(status_code=404, detail="Request not found")
    return request


@router.get("/stylist-profile")
def get_stylist_profile(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    stylist = db.query(Stylist).filter(Stylist.user_id == user.id).first()
    return {"profile": stylist_view(stylist) if stylist else None, "platform_fee_rate": payments.PLATFORM_FEE_RATE}


@router.put("/stylist-profile")
def save_stylist_profile(body: StylistProfileIn, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    stylist = db.query(Stylist).filter(Stylist.user_id == user.id).first()
    if stylist is None:
        stylist = Stylist(user_id=user.id, is_demo=False, currency="USD", review_count=0, price_cents=body.price_cents, name=body.name)
        db.add(stylist)
    stylist.name = body.name.strip()
    stylist.headline = (body.headline or "").strip() or None
    stylist.bio = (body.bio or "").strip() or None
    stylist.specialties = [tag.strip()[:30] for tag in body.specialties if tag.strip()]
    stylist.price_cents = body.price_cents
    stylist.active = body.active
    db.commit()
    db.refresh(stylist)
    return {"profile": stylist_view(stylist), "platform_fee_rate": payments.PLATFORM_FEE_RATE}


@router.get("/desk/requests")
def desk_requests(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    stylist = my_stylist(db, user)
    requests = (db.query(StylistRequest)
                .filter(StylistRequest.stylist_id == stylist.id, StylistRequest.status.in_(("paid", "in_review", "completed")))
                .order_by(StylistRequest.id.desc()).limit(100).all())
    completed = [request for request in requests if request.status == "completed"]
    return {
        "results": [request_view(db, request, for_stylist=True) for request in requests],
        "stats": {
            "open": sum(1 for request in requests if request.status in ("paid", "in_review")),
            "completed": len(completed),
            "earned_cents": sum(request.price_cents - request.platform_fee_cents for request in completed),
        },
    }


@router.get("/desk/requests/{request_id}")
def desk_request(request_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    return request_view(db, assigned_request(db, my_stylist(db, user), request_id), for_stylist=True)


@router.post("/desk/requests/{request_id}/start")
def start_review(request_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    request = assigned_request(db, my_stylist(db, user), request_id)
    if request.status != "paid":
        raise HTTPException(status_code=409, detail="This review has already started")
    request.status = "in_review"
    db.commit()
    return request_view(db, request, for_stylist=True)


@router.post("/desk/requests/{request_id}/reply")
def reply(request_id: int, body: ReplyIn, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    stylist = my_stylist(db, user)
    request = assigned_request(db, stylist, request_id)
    if request.status not in ("paid", "in_review"):
        raise HTTPException(status_code=409, detail="This review is already complete")
    allowed = set(request.item_ids)
    outfits = []
    for outfit in body.outfits:
        ids = list(dict.fromkeys(outfit.item_ids))
        if not set(ids) <= allowed:
            raise HTTPException(status_code=400, detail="Outfits can only use items the client shared")
        outfits.append({"name": outfit.name.strip(), "item_ids": ids})
    request.notes = body.notes.strip()
    request.recommended_outfits = outfits
    request.status = "completed"
    request.completed_at = now()
    notify(db, request.client_user_id, "stylist_reply", f"{stylist.name} replied",
           "Your wardrobe review is ready.", f"/stylists?request={request.id}")
    db.commit()
    return request_view(db, request, for_stylist=True)
