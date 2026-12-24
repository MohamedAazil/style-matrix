"""Unguessable tokens for share links and API keys."""
import hashlib
import secrets


def new_token(nbytes: int = 24) -> str:
    """URL-safe random token, 32 characters for the default 24 bytes."""
    return secrets.token_urlsafe(nbytes)


def hash_token(value: str) -> str:
    """SHA-256 hex digest. Store this, never the token, when the token is a credential."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def tokens_match(value: str, expected_hash: str) -> bool:
    return secrets.compare_digest(hash_token(value), expected_hash)
