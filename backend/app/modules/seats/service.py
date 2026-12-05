import time

from app.core.config import settings
from app.database.supabase import client

DEFAULT_EVENT_SLUG = "after-hours"


def _get_seat_row(event_slug: str) -> tuple[dict | None, bool]:
    """Returns (row, legacy_mode). legacy_mode means the seats table has no
    event_slug column yet (pre-migration); the single existing row belongs to
    the default (Delhi) event."""
    resp = client.request(
        "GET", "/seats",
        params={"event_slug": f"eq.{event_slug}", "select": "*", "limit": "1"},
    )
    if resp.status_code < 400:
        rows = resp.json()
        return (rows[0] if rows else None, False)

    if event_slug == DEFAULT_EVENT_SLUG:
        resp = client.request("GET", "/seats", params={"select": "*", "limit": "1"})
        if resp.status_code < 400:
            rows = resp.json()
            return (rows[0] if rows else None, True)
    return (None, True)


def get_seat_summary(
    event_slug: str = DEFAULT_EVENT_SLUG,
    default_total: int | None = None,
    *,
    create_if_missing: bool = True,
) -> dict:
    """Seat summary for an event.

    create_if_missing=False makes this a pure read: read paths (the public
    DTO, the listing) must never insert a seats row, otherwise asking for an
    event that no longer exists would silently re-create inventory for it.
    """
    row, legacy = _get_seat_row(event_slug)
    fallback_total = default_total if default_total is not None else settings.total_seats

    if row is None:
        if legacy and event_slug != DEFAULT_EVENT_SLUG:
            # Pre-migration there is nowhere to track this event's inventory;
            # never insert a slug-less row here or it would corrupt the Delhi count.
            return {"total": fallback_total, "reserved": 0, "remaining": fallback_total}
        if not create_if_missing:
            return {"total": fallback_total, "reserved": 0, "remaining": fallback_total}
        body = {"total": fallback_total, "reserved": 0}
        if not legacy:
            body["event_slug"] = event_slug
        client.request("POST", "/seats", json=body)
        return {"total": fallback_total, "reserved": 0, "remaining": fallback_total}

    reserved = int(row.get("reserved", 0) or 0)
    stored_total = int(row.get("total", fallback_total) or fallback_total)
    # Event capacity is authoritative. Older inventory rows can retain a
    # larger legacy total after an event is resized.
    total = min(stored_total, fallback_total) if default_total is not None else stored_total
    return {"total": total, "reserved": reserved, "remaining": max(0, total - reserved)}


def reserve_seats(quantity: int = 1, event_slug: str = DEFAULT_EVENT_SLUG, default_total: int | None = None) -> dict:
    # Optimistic-concurrency update: the PATCH only matches when `reserved`
    # still equals the value we read, so two simultaneous payments can never
    # overwrite each other's decrement. Retry with a fresh read on conflict.
    for attempt in range(5):
        row, _legacy = _get_seat_row(event_slug)
        if row is None:
            get_seat_summary(event_slug, default_total)
            row, _legacy = _get_seat_row(event_slug)
        if row is None:
            return {"ok": False, "remaining": get_seat_summary(event_slug, default_total)["remaining"]}

        reserved = row.get("reserved", 0)
        total = row.get("total", default_total if default_total is not None else settings.total_seats)
        new_reserved = reserved + quantity
        resp = client.request(
            "PATCH",
            "/seats",
            params={"id": f"eq.{row.get('id')}", "reserved": f"eq.{reserved}"},
            json={"reserved": new_reserved},
        )
        if resp.status_code < 400 and resp.json():
            return {"ok": True, "remaining": max(0, total - new_reserved)}
        time.sleep(0.2 * (attempt + 1))
    return {"ok": False, "remaining": get_seat_summary(event_slug, default_total)["remaining"]}
