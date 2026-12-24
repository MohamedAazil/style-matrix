import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .routes import (
    assistant_routes,
    b2b_routes,
    daily_routes,
    feedback_routes,
    meta_routes,
    moat_routes,
    money_routes,
    recommendation_routes,
    social_routes,
    user_routes,
    vision_routes,
    wardrobe_routes,
)

app = FastAPI(title="Style Matrix API")

ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Health check and feature flags
app.include_router(meta_routes.router, tags=["Meta"])

# Signed-in routes. Every endpoint here scopes its data to the current user.
app.include_router(wardrobe_routes.router, prefix="/api/wardrobe", tags=["Wardrobe"])
app.include_router(recommendation_routes.router, prefix="/api/recommendation", tags=["Recommendation"])
app.include_router(feedback_routes.router, prefix="/api/feedback", tags=["Feedback"])
app.include_router(user_routes.router, prefix="/api", tags=["User Profile"])
app.include_router(daily_routes.router, prefix="/api/daily", tags=["Daily"])
app.include_router(assistant_routes.router, prefix="/api/assistant", tags=["Assistant"])
app.include_router(vision_routes.router, prefix="/api/vision", tags=["Vision"])
app.include_router(money_routes.router, prefix="/api/money", tags=["Money"])
app.include_router(social_routes.router, prefix="/api/social", tags=["Social"])
app.include_router(moat_routes.router, prefix="/api/moat", tags=["Insights Plus"])

# Public routes: no login. They expose only what a share link or webhook needs.
app.include_router(daily_routes.public_router, prefix="/api/public/daily", tags=["Public"])
app.include_router(assistant_routes.public_router, prefix="/api/public/assistant", tags=["Public"])
app.include_router(money_routes.public_router, prefix="/api/public/money", tags=["Public"])
app.include_router(social_routes.public_router, prefix="/api/public/social", tags=["Public"])
app.include_router(moat_routes.public_router, prefix="/api/public/moat", tags=["Public"])

# B2B API for retailers, authenticated with X-API-Key instead of a login
app.include_router(b2b_routes.router, prefix="/api/b2b/v1", tags=["B2B API v1"])
