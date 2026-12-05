from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings
from app.core.security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)) -> dict:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    payload = decode_access_token(credentials.credentials)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )
    return payload


def _admin_emails() -> set[str]:
    return {e.strip().lower() for e in settings.admin_emails.split(",") if e.strip()}


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    """Admin-role gate for /admin/* (loyalty codes, customer exports).

    The database has no role column, so membership comes from the ADMIN_EMAILS
    env var, matched against the email inside the signed JWT. Default is an
    empty allowlist: with no configuration this DENIES everyone — a deploy can
    never accidentally expose admin data to ordinary authenticated users.
    """
    email = str(user.get("email") or "").strip().lower()
    if not email or email not in _admin_emails():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    return user
