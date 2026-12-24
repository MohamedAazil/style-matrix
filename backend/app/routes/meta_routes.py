"""Health check and feature flags. Both are public and cheap: no database, no models."""
from fastapi import APIRouter

from app.config import features_status

router = APIRouter()


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/api/features")
def features():
    return features_status()
