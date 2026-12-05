import httpx
from datetime import datetime, timezone

from typing import Optional

from fastapi import BackgroundTasks, HTTPException, status

from app.core.config import settings
from app.core.security import create_access_token
from app.database.supabase import client

auth_headers = {
    "apikey": settings.supabase_anon_key,
    "Content-Type": "application/json",
}
auth_client = httpx.Client(base_url=settings.supabase_url, headers=auth_headers, timeout=30)

admin_auth_headers = {
    "apikey": settings.supabase_service_role_key,
    "Authorization": f"Bearer {settings.supabase_service_role_key}",
    "Content-Type": "application/json",
}
admin_auth_client = httpx.Client(base_url=settings.supabase_url, headers=admin_auth_headers, timeout=30)


def _normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def _save_user_row(user_id: str, email: str, full_name: str, phone: str = "") -> None:
    # Upsert so the users table always ends up with the email, even if a row
    # for this id already exists (plain insert would fail silently on conflict).
    row = {"id": user_id, "email": _normalize_email(email), "full_name": full_name}
    if (phone or "").strip():
        row["phone"] = phone.strip()
    try:
        resp = client.request(
            "POST",
            "/users",
            json=row,
            headers={"Prefer": "resolution=merge-duplicates,return=representation"},
        )
        # Pre-migration the users table has no phone column — retry without it
        if resp.status_code >= 400 and "phone" in row:
            row.pop("phone")
            client.request(
                "POST",
                "/users",
                json=row,
                headers={"Prefer": "resolution=merge-duplicates,return=representation"},
            )
    except Exception:
        pass


def _log_login(user_id: str, email: str) -> None:
    try:
        client.request(
            "POST",
            "/login_events",
            json={
                "user_id": user_id,
                "email": _normalize_email(email),
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
        )
    except Exception:
        pass


def signup(email: str, password: str, full_name: str, phone: str = "") -> dict:
    # Admin endpoint creates the user pre-confirmed without sending any email,
    # so Supabase's built-in email rate limit never applies.
    resp = admin_auth_client.post(
        "/auth/v1/admin/users",
        json={"email": email, "password": password, "email_confirm": True},
    )
    if resp.status_code >= 400:
        try:
            msg = resp.json().get("msg", "Signup failed")
        except Exception:
            msg = "Signup failed"
        if "already" in msg.lower():
            msg = "This email is already registered. Please sign in instead."
        elif "rate limit" in msg.lower():
            msg = "Too many attempts. Please try again in a few minutes."
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)
    user = resp.json()

    _save_user_row(user["id"], email, full_name, phone)

    token = create_access_token({"sub": user["id"], "email": email, "full_name": full_name})
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": user["id"], "email": email, "full_name": full_name},
    }


def login(email: str, password: str, background_tasks: Optional[BackgroundTasks] = None) -> dict:
    resp = auth_client.post("/auth/v1/token?grant_type=password", json={"email": email, "password": password})
    if resp.status_code >= 400:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    data = resp.json()
    user_id = data["user"]["id"]

    if background_tasks:
        background_tasks.add_task(_log_login, user_id, email)
    else:
        _log_login(user_id, email)

    user_resp = client.request("GET", "/users", params={"id": f"eq.{user_id}"})
    full_name = email
    users = user_resp.json() if user_resp.status_code < 400 else []
    if users:
        full_name = users[0].get("full_name", email)
        if not (users[0].get("email") or "").strip():
            _save_user_row(user_id, email, full_name)
    else:
        # Legacy accounts may have no users row at all — backfill it so the
        # email is always saved in our database.
        if background_tasks:
            background_tasks.add_task(_save_user_row, user_id, email, full_name)
        else:
            _save_user_row(user_id, email, full_name)

    token = create_access_token({"sub": user_id, "email": email, "full_name": full_name})
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": user_id, "email": email, "full_name": full_name},
    }
