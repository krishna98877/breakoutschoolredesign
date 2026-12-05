from fastapi import APIRouter, HTTPException, Query, status

from app.modules.events import ticket_types
from app.modules.events.service import (
    build_event_dto,
    lifecycle_of,
    list_public_events,
    resolve_event,
)
from app.modules.seats.service import get_seat_summary

router = APIRouter(prefix="/events", tags=["events"])

_WINDOWS = ("upcoming", "past", "all")


def _not_found() -> HTTPException:
    # Unknown slug, draft event, or removed event -> a real 404. There is no
    # default event: nothing here can fall back to another slug.
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")


def _load(slug: str) -> tuple[dict, dict | None]:
    event, alias = resolve_event(slug)
    if event is None or lifecycle_of(event) == "draft":
        raise _not_found()
    return event, alias


@router.get("")
def list_events_endpoint(
    window: str = Query("upcoming", description="upcoming | past | all"),
):
    """Public event listing — the only source the website renders from.

    Default `upcoming` returns published events that have not started yet, so
    past events never appear in the main listing. Drafts are never returned.
    """
    if window not in _WINDOWS:
        raise HTTPException(status_code=400, detail=f"window must be one of {_WINDOWS}")
    return {"events": list_public_events(window), "window": window}


@router.get("/{slug}")
def get_event_endpoint(slug: str, referral_code: str | None = None):
    """Event detail. 404 for unknown/draft/removed slugs — no fallback event."""
    event, alias = _load(slug)
    return build_event_dto(event, alias=alias, referral_code=referral_code)


@router.get("/{slug}/ticket-types")
def ticket_types_endpoint(slug: str):
    """Ticket tiers for an event (DB-driven; a future event may have 1 or 5)."""
    event, alias = _load(slug)
    tiers = ticket_types.tiers_with_stock(event.get("id"))
    if not tiers:
        # Migration 028 not applied yet: the event row itself is the tier.
        seats = get_seat_summary(slug, default_total=event.get("capacity"), create_if_missing=False)
        tiers = [ticket_types.synthetic_tier(event, seats)]
    return {
        "slug": event.get("slug", ""),
        "requested_slug": (alias or {}).get("slug") or event.get("slug", ""),
        "requested_tier_slug": (alias or {}).get("ticket_type_slug"),
        "ticket_types": tiers,
    }


@router.get("/{slug}/seats")
def event_seats_endpoint(slug: str):
    """Per-tier seat availability, derived from registrations."""
    event, alias = _load(slug)
    dto = build_event_dto(event, alias=alias)
    return {
        "slug": dto["slug"],
        "requested_slug": dto["requested_slug"],
        "total": dto["capacity_total"],
        "remaining": dto["seats_remaining"],
        "registration_open": dto["registration_open"],
        "tiers": [
            {
                "slug": tier["slug"],
                "name": tier["name"],
                "capacity": tier["capacity"],
                "sold": tier["sold"],
                "remaining": tier["remaining"],
            }
            for tier in dto["tiers"]
        ],
    }
