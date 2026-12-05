from fastapi import APIRouter, Depends

from app.core.dependencies import get_current_user
from app.database.supabase import client

router = APIRouter(prefix="/registrations", tags=["registrations"])

DEFAULT_EVENT_SLUG = "after-hours"


def _events_by_id() -> dict[str, dict]:
    resp = client.request("GET", "/events", params={"select": "*"})
    if resp.status_code >= 400:
        return {}
    return {row["id"]: row for row in resp.json() if row.get("id")}


@router.get("/my")
def my_registrations(user: dict = Depends(get_current_user), event: str | None = None):
    resp = client.request("GET", "/registrations", params={"user_id": f"eq.{user['sub']}"})
    registrations = resp.json() if resp.status_code < 400 else []

    events = _events_by_id()
    for row in registrations:
        # "Who would you like to meet?" answers are admin eyes only — the
        # owner sees their booking here, never anyone's answers (including
        # their own stored copy; the form is write-only for customers).
        row.pop("meet_request", None)
        ev = events.get(row.get("event_id"))
        # Rows from before the multi-event migration belong to the Delhi event
        row["event_slug"] = ev.get("slug", DEFAULT_EVENT_SLUG) if ev else DEFAULT_EVENT_SLUG
        row["event_name"] = ev.get("name", "") if ev else ""
        row["event_city"] = (ev.get("city") or "") if ev else ""

    if event:
        registrations = [r for r in registrations if r["event_slug"] == event]

    return {"registrations": registrations}
