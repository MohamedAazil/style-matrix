"""Hosted virtual try-on through a Replicate-style predictions API.

Set TRYON_API_TOKEN and TRYON_MODEL_VERSION (and TRYON_API_URL for another
host with the same API). Without them `is_configured()` is false, `status()`
is "not_configured" and create_job raises TryOnNotConfigured.

Jobs are asynchronous: create_job starts one, get_job polls it.

The input field names follow IDM-VTON style models (human_img, garm_img,
garment_des, category). Override them with TRYON_INPUT_KEYS, e.g.
TRYON_INPUT_KEYS=person=human_img,garment=garm_img,description=garment_des,category=category
"""
import os
from dataclasses import dataclass

import httpx

from app.config import get_settings, tryon_configured

TIMEOUT_SECONDS = 30
DEFAULT_INPUT_KEYS = {"person": "human_img", "garment": "garm_img", "description": "garment_des", "category": "category"}
# Provider status -> ours
STATUS_MAP = {
    "starting": "queued",
    "processing": "processing",
    "succeeded": "succeeded",
    "failed": "failed",
    "canceled": "failed",
}
# Garment categories the models accept
CATEGORIES = ("upper_body", "lower_body", "dresses")


class TryOnError(Exception):
    pass


class TryOnNotConfigured(TryOnError):
    pass


@dataclass
class TryOnResult:
    external_id: str
    # "queued", "processing", "succeeded" or "failed"
    status: str
    result_url: str | None = None
    error: str | None = None


def is_configured() -> bool:
    return tryon_configured()


def status() -> str:
    return "configured" if is_configured() else "not_configured"


def input_keys() -> dict:
    keys = dict(DEFAULT_INPUT_KEYS)
    for pair in os.getenv("TRYON_INPUT_KEYS", "").split(","):
        if "=" in pair:
            ours, theirs = pair.split("=", 1)
            if ours.strip() in keys and theirs.strip():
                keys[ours.strip()] = theirs.strip()
    return keys


def _client(client: httpx.Client | None) -> httpx.Client:
    if client is not None:
        return client
    settings = get_settings()
    return httpx.Client(
        base_url=settings.tryon_api_url,
        headers={"Authorization": f"Bearer {settings.tryon_api_token}"},
        timeout=TIMEOUT_SECONDS,
    )


def _parse(data: dict) -> TryOnResult:
    output = data.get("output")
    if isinstance(output, list):
        output = output[-1] if output else None
    return TryOnResult(
        external_id=data["id"],
        status=STATUS_MAP.get(data.get("status"), "processing"),
        result_url=output if isinstance(output, str) else None,
        error=str(data["error"]) if data.get("error") else None,
    )


def create_job(person_image_url: str, garment_image_url: str, category: str = "upper_body",
               description: str = "", client: httpx.Client | None = None) -> TryOnResult:
    """Starts a render of the garment on the person. Pass `client` in tests
    (an httpx.Client with a MockTransport and base_url set)."""
    if not is_configured():
        raise TryOnNotConfigured("Virtual try-on is not configured")
    if category not in CATEGORIES:
        raise TryOnError(f"Unknown garment category {category}")
    keys = input_keys()
    payload = {
        "version": get_settings().tryon_model_version,
        "input": {
            keys["person"]: person_image_url,
            keys["garment"]: garment_image_url,
            keys["description"]: description or "a garment",
            keys["category"]: category,
        },
    }
    http = _client(client)
    try:
        response = http.post("/predictions", json=payload)
        response.raise_for_status()
        return _parse(response.json())
    except (httpx.HTTPError, KeyError, ValueError) as error:
        raise TryOnError(f"Try-on request failed: {error}") from error
    finally:
        if client is None:
            http.close()


def get_job(external_id: str, client: httpx.Client | None = None) -> TryOnResult:
    if not is_configured():
        raise TryOnNotConfigured("Virtual try-on is not configured")
    http = _client(client)
    try:
        response = http.get(f"/predictions/{external_id}")
        response.raise_for_status()
        return _parse(response.json())
    except (httpx.HTTPError, KeyError, ValueError) as error:
        raise TryOnError(f"Try-on status check failed: {error}") from error
    finally:
        if client is None:
            http.close()
