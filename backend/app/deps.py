"""FastAPI dependencies shared by the feature routers."""
import hmac

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.config import feature_enabled, get_settings
from app.crud import get_user
from app.database import get_db
from app.models import User
from app.services import get_current_user


def get_current_db_user(db: Session = Depends(get_db), user_id: str = Depends(get_current_user)) -> User:
    """The signed-in user's row, created on first use."""
    return get_user(db, user_id)


def require_feature(name: str):
    """Dependency that answers 404 while FEATURE_<NAME> is switched off."""
    def check():
        if not feature_enabled(name):
            raise HTTPException(status_code=404, detail="This feature is turned off")
    return check


def require_cron_secret(x_cron_secret: str | None = Header(default=None)):
    """For job endpoints a scheduler calls. Refuses everything while CRON_SECRET is unset."""
    secret = get_settings().cron_secret
    # Compare bytes: compare_digest refuses non-ASCII str, which would turn a bad header into a 500
    if not secret or not x_cron_secret or not hmac.compare_digest(
            secret.encode("utf-8"), x_cron_secret.encode("utf-8", "surrogateescape")):
        raise HTTPException(status_code=401, detail="Invalid cron secret")
