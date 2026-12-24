"""Opt-in public profile, lookbook of saved outfits, and style twins.

Everything is private by default. A profile appears publicly only with is_public,
and in other people's style twins only with show_in_twins as well. Public responses
carry outfit image URLs and categories, never item ids, names, prices or wear data.
"""
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_db_user, require_feature
from app.models import ClothingItem, LookbookEntry, PublicProfile, SavedOutfit, User
from app.ratelimit import client_ip, enforce
from app.social.common import public_url
from app.wardrobe_ops import ACTIVE_ITEM_SQL, outfit_item

HANDLE_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9_.]{1,28}[a-z0-9])$")
RESERVED_HANDLES = {
    "admin", "api", "app", "help", "login", "logout", "me", "new", "p", "root", "settings", "signup",
    "stylematrix", "style_matrix", "support", "system", "u", "www",
}
MAX_ENTRIES = 60
TWINS_LIMIT = 6
FEED_LIMIT = 24
# Fewer clothes than this and the average says little about someone's style
MIN_ITEMS_FOR_TWINS = 3

router = APIRouter(dependencies=[Depends(require_feature("lookbook"))])
public_router = APIRouter(dependencies=[Depends(require_feature("lookbook"))])


class ProfileIn(BaseModel):
    handle: str = Field(min_length=3, max_length=30)
    display_name: str | None = Field(default=None, max_length=60)
    bio: str | None = Field(default=None, max_length=500)
    is_public: bool = False
    show_in_twins: bool = False


class EntryIn(BaseModel):
    saved_outfit_id: int
    caption: str | None = Field(default=None, max_length=280)


class EntryUpdate(BaseModel):
    caption: str | None = Field(default=None, max_length=280)


class OrderIn(BaseModel):
    entry_ids: list[int] = Field(max_length=MAX_ENTRIES)


def clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def normalize_handle(handle: str) -> str:
    handle = handle.strip().lstrip("@").lower()
    if not HANDLE_PATTERN.match(handle) or ".." in handle:
        raise HTTPException(status_code=400, detail="Handles use 3-30 lowercase letters, numbers, dots or underscores")
    if handle in RESERVED_HANDLES:
        raise HTTPException(status_code=400, detail="That handle is reserved")
    return handle


def wardrobe_size(db: Session, user_id: int) -> int:
    return db.execute(text(
        f"SELECT COUNT(*) FROM clothing_items WHERE user_id = :user_id AND embedding IS NOT NULL AND {ACTIVE_ITEM_SQL}"
    ), {"user_id": user_id}).scalar_one()


def refresh_style_embedding(db: Session, user_id: int) -> None:
    """Stores the mean of the user's wardrobe embeddings on their profile. The caller commits."""
    db.execute(text(f"""
        UPDATE public_profiles SET style_embedding = (
            SELECT AVG(embedding) FROM clothing_items
            WHERE user_id = :user_id AND embedding IS NOT NULL AND {ACTIVE_ITEM_SQL}
        ) WHERE user_id = :user_id
    """), {"user_id": user_id})


def profile_view(profile: PublicProfile | None) -> dict:
    if profile is None:
        return {"exists": False, "handle": None, "display_name": None, "bio": None, "avatar_url": None,
                "is_public": False, "show_in_twins": False, "public_url": None}
    return {
        "exists": True,
        "handle": profile.handle,
        "display_name": profile.display_name,
        "bio": profile.bio,
        "avatar_url": profile.avatar_url,
        "is_public": profile.is_public,
        "show_in_twins": profile.show_in_twins,
        "public_url": public_url(f"/p/u/{profile.handle}"),
    }


def entry_rows(db: Session, user_id: int, limit: int = MAX_ENTRIES):
    """[(entry, outfit, [ClothingItem])] for entries whose outfit still has clothes."""
    pairs = (db.query(LookbookEntry, SavedOutfit)
             .join(SavedOutfit, SavedOutfit.id == LookbookEntry.saved_outfit_id)
             .filter(LookbookEntry.user_id == user_id, SavedOutfit.user_id == user_id)
             .order_by(LookbookEntry.position, LookbookEntry.id)
             .limit(limit).all())
    wanted = {item_id for _, outfit in pairs for item_id in outfit.item_ids}
    items = {item.id: item for item in db.query(ClothingItem).filter(ClothingItem.id.in_(wanted), ClothingItem.user_id == user_id)} if wanted else {}
    rows = []
    for entry, outfit in pairs:
        present = [items[item_id] for item_id in outfit.item_ids if item_id in items]
        if present:
            rows.append((entry, outfit, present))
    return rows


def public_items(items: list[ClothingItem]) -> list[dict]:
    return [{"url": item.image_url, "category": item.category} for item in items]


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------

@router.get("/profile")
def get_profile(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    profile = db.query(PublicProfile).filter(PublicProfile.user_id == user.id).first()
    return {**profile_view(profile), "wardrobe_size": wardrobe_size(db, user.id), "min_items_for_twins": MIN_ITEMS_FOR_TWINS}


@router.put("/profile")
def save_profile(body: ProfileIn, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    handle = normalize_handle(body.handle)
    profile = db.query(PublicProfile).filter(PublicProfile.user_id == user.id).first()
    if profile is None:
        profile = PublicProfile(user_id=user.id, handle=handle)
        db.add(profile)
    profile.handle = handle
    profile.display_name = clean(body.display_name)
    profile.bio = clean(body.bio)
    profile.is_public = body.is_public
    # Twins need a public profile: others open your lookbook from the match
    profile.show_in_twins = body.show_in_twins and body.is_public
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="That handle is taken")
    refresh_style_embedding(db, user.id)
    db.commit()
    db.refresh(profile)
    return {**profile_view(profile), "wardrobe_size": wardrobe_size(db, user.id), "min_items_for_twins": MIN_ITEMS_FOR_TWINS}


@router.delete("/profile")
def delete_profile(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    """Removes the public profile and unpublishes every lookbook entry."""
    db.query(LookbookEntry).filter(LookbookEntry.user_id == user.id).delete()
    db.query(PublicProfile).filter(PublicProfile.user_id == user.id).delete()
    db.commit()
    return {"deleted": True}


@router.get("/handles/{handle}/available")
def handle_available(handle: str, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    enforce(f"handle-check:{user.id}", 60)
    try:
        handle = normalize_handle(handle)
    except HTTPException as error:
        return {"handle": handle, "available": False, "reason": error.detail}
    owner = db.query(PublicProfile.user_id).filter(PublicProfile.handle == handle).scalar()
    return {"handle": handle, "available": owner is None or owner == user.id, "reason": None if owner in (None, user.id) else "That handle is taken"}


# ---------------------------------------------------------------------------
# Lookbook entries
# ---------------------------------------------------------------------------

def own_entry(db: Session, user: User, entry_id: int) -> LookbookEntry:
    entry = db.query(LookbookEntry).filter(LookbookEntry.id == entry_id, LookbookEntry.user_id == user.id).first()
    if entry is None:
        raise HTTPException(status_code=404, detail="Lookbook entry not found")
    return entry


@router.get("/lookbook")
def list_lookbook(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    return {"results": [
        {"id": entry.id, "saved_outfit_id": outfit.id, "name": outfit.name, "caption": entry.caption,
         "position": entry.position, "items": [outfit_item(item) for item in items]}
        for entry, outfit, items in entry_rows(db, user.id)
    ]}


@router.post("/lookbook", status_code=201)
def add_entry(body: EntryIn, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    outfit = db.query(SavedOutfit).filter(SavedOutfit.id == body.saved_outfit_id, SavedOutfit.user_id == user.id).first()
    if outfit is None:
        raise HTTPException(status_code=404, detail="Outfit not found")
    count = db.query(LookbookEntry).filter(LookbookEntry.user_id == user.id).count()
    if count >= MAX_ENTRIES:
        raise HTTPException(status_code=400, detail=f"A lookbook holds up to {MAX_ENTRIES} outfits")
    entry = LookbookEntry(user_id=user.id, saved_outfit_id=outfit.id, caption=clean(body.caption), position=count)
    db.add(entry)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="That outfit is already in your lookbook")
    return {"id": entry.id, "saved_outfit_id": outfit.id, "caption": entry.caption, "position": entry.position}


@router.patch("/lookbook/{entry_id}")
def update_entry(entry_id: int, body: EntryUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    entry = own_entry(db, user, entry_id)
    entry.caption = clean(body.caption)
    db.commit()
    return {"id": entry.id, "caption": entry.caption}


@router.put("/lookbook/order")
def reorder(body: OrderIn, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    entries = {entry.id: entry for entry in db.query(LookbookEntry).filter(LookbookEntry.user_id == user.id)}
    if set(body.entry_ids) != set(entries) or len(body.entry_ids) != len(entries):
        raise HTTPException(status_code=400, detail="List every lookbook entry exactly once")
    for position, entry_id in enumerate(body.entry_ids):
        entries[entry_id].position = position
    db.commit()
    return {"entry_ids": body.entry_ids}


@router.delete("/lookbook/{entry_id}")
def remove_entry(entry_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    db.delete(own_entry(db, user, entry_id))
    db.commit()
    return {"deleted": True}


# ---------------------------------------------------------------------------
# Style twins
# ---------------------------------------------------------------------------

def twin_rows(db: Session, user: User, limit: int):
    """Opted-in public profiles closest to the user's own average wardrobe embedding."""
    me = db.query(PublicProfile).filter(PublicProfile.user_id == user.id).first()
    if me is None or not me.show_in_twins:
        raise HTTPException(status_code=403, detail="Turn on style twins in your profile to find people with similar taste")
    refresh_style_embedding(db, user.id)
    db.commit()
    if wardrobe_size(db, user.id) < MIN_ITEMS_FOR_TWINS:
        return []
    return db.execute(text("""
        SELECT p.user_id, p.handle, p.display_name, p.avatar_url,
               1 - (p.style_embedding <=> me.style_embedding) AS similarity
        FROM public_profiles p
        JOIN public_profiles me ON me.user_id = :user_id
        WHERE p.user_id <> :user_id AND p.is_public AND p.show_in_twins
              AND p.style_embedding IS NOT NULL AND me.style_embedding IS NOT NULL
        ORDER BY p.style_embedding <=> me.style_embedding
        LIMIT :limit
    """), {"user_id": user.id, "limit": limit}).all()


def match_percent(similarity: float | None) -> int:
    return max(0, min(100, round((similarity or 0) * 100)))


@router.get("/twins")
def style_twins(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    rows = twin_rows(db, user, TWINS_LIMIT)
    results = []
    for row in rows:
        previews = [item for _, _, items in entry_rows(db, row.user_id, limit=2) for item in items][:4]
        results.append({"handle": row.handle, "display_name": row.display_name, "avatar_url": row.avatar_url,
                        "match": match_percent(row.similarity), "preview": public_items(previews),
                        "url": f"/p/u/{row.handle}"})
    return {"results": results, "wardrobe_size": wardrobe_size(db, user.id), "min_items_for_twins": MIN_ITEMS_FOR_TWINS}


@router.get("/twins/feed")
def twins_feed(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    """People like you wore this: recent lookbook outfits from your closest twins."""
    rows = twin_rows(db, user, TWINS_LIMIT)
    feed = []
    for row in rows:
        for entry, outfit, items in entry_rows(db, row.user_id, limit=8):
            feed.append({"handle": row.handle, "display_name": row.display_name, "match": match_percent(row.similarity),
                         "name": outfit.name, "caption": entry.caption, "created_at": entry.created_at,
                         "items": public_items(items)})
    feed.sort(key=lambda post: (post["created_at"] is not None, post["created_at"]), reverse=True)
    return {"results": feed[:FEED_LIMIT]}


# ---------------------------------------------------------------------------
# Public lookbook page
# ---------------------------------------------------------------------------

@public_router.get("/u/{handle}")
def public_lookbook(handle: str, request: Request, db: Session = Depends(get_db)):
    enforce(f"lookbook-view:{client_ip(request)}", 120)
    profile = db.query(PublicProfile).filter(PublicProfile.handle == handle.strip().lower(), PublicProfile.is_public.is_(True)).first()
    if profile is None:
        raise HTTPException(status_code=404, detail="Profile not found")
    return {
        "handle": profile.handle,
        "display_name": profile.display_name,
        "bio": profile.bio,
        "avatar_url": profile.avatar_url,
        "entries": [{"name": outfit.name, "caption": entry.caption, "items": public_items(items)}
                    for entry, outfit, items in entry_rows(db, profile.user_id)],
    }
