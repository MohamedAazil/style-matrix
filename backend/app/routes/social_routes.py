"""Ask-friends polls, public lookbook and style twins, and the stylist marketplace.

router         mounted at /api/social (signed-in user)
public_router  mounted at /api/public/social (no login: poll voting, public lookbooks)

The logic lives in app/social; each part has its own feature flag.
"""
from fastapi import APIRouter

from app.social import lookbook, polls, stylists

router = APIRouter()
public_router = APIRouter()

router.include_router(polls.router)
router.include_router(lookbook.router)
router.include_router(stylists.router)

public_router.include_router(polls.public_router)
public_router.include_router(lookbook.public_router)
