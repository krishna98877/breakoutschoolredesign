from fastapi import APIRouter, HTTPException, status

from app.modules.events.service import get_event
from app.modules.seats.service import get_seat_summary

router = APIRouter(prefix="/seats", tags=["seats"])


@router.get("")
def seats_summary(event: str | None = None):
    """Legacy seat summary.

    Response shape is unchanged so cached frontend bundles keep working, but
    an unknown slug is now a 404 instead of a reason to auto-create inventory
    for an event that no longer exists.
    """
    if event is None:
        # Pre-multi-event callers send no event at all -> the original row.
        # Read-only: a GET never inserts a seats row.
        return get_seat_summary(create_if_missing=False)

    row = get_event(event)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")

    # Aliases resolve to the canonical event's inventory row (e.g. the legacy
    # bandra-private slug now reports the real Bandra pool, not the archived
    # row whose seats.reserved had drifted to 20 against capacity 6).
    slug = row.get("slug") or event
    return get_seat_summary(slug, default_total=row.get("capacity"), create_if_missing=False)
