"""Style profiles ("Work", "Weekend") that steer outfit suggestions.

Everyone may keep one profile; Pro unlocks more and switching between them.
The active profile's description is blended into the suggestion search through
suggestion_hooks. A free user's profile only counts if it is their first one,
so profiles made while on Pro stop steering after a downgrade.
"""
from sqlalchemy.orm import Session

from app import suggestion_hooks
from app.entitlements import is_pro
from app.models import StyleProfile, User

NAME_MAX = 40
DESCRIPTION_MAX = 300

# Starting points offered in the UI
PRESETS = [
    {"name": "Work", "description": "smart business casual, polished, tailored, office appropriate"},
    {"name": "Weekend", "description": "relaxed casual, comfortable, easygoing weekend style"},
    {"name": "Evening", "description": "elevated evening wear, dressy, going out"},
    {"name": "Active", "description": "sporty athleisure, comfortable, movement friendly"},
]


def list_profiles(db: Session, user_db_id: int) -> list[StyleProfile]:
    return db.query(StyleProfile).filter(StyleProfile.user_id == user_db_id).order_by(
        StyleProfile.created_at, StyleProfile.id).all()


def first_profile_id(db: Session, user_db_id: int) -> int | None:
    profiles = list_profiles(db, user_db_id)
    return profiles[0].id if profiles else None


def usable(db: Session, user: User, profile: StyleProfile) -> bool:
    return is_pro(db, user) or profile.id == first_profile_id(db, user.id)


def profile_dict(profile: StyleProfile, locked: bool = False) -> dict:
    return {
        "id": profile.id,
        "name": profile.name,
        "description": profile.description,
        "is_active": profile.is_active,
        "locked": locked,
        "created_at": profile.created_at.isoformat() if profile.created_at else None,
    }


@suggestion_hooks.context_provider
def active_style_profile(ctx: suggestion_hooks.SuggestionContext) -> str | None:
    db = ctx.db
    profile = db.query(StyleProfile).filter(
        StyleProfile.user_id == ctx.user_db_id, StyleProfile.is_active.is_(True)).first()
    if profile is None or not (profile.description or "").strip():
        return None
    user = db.get(User, ctx.user_db_id)
    if user is None or not usable(db, user, profile):
        return None
    ctx.extras["style_profile"] = profile.name
    return profile.description.strip()
