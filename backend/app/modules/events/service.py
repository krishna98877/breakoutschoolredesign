from datetime import datetime, timezone

from app.core.config import settings
from app.database.supabase import client, insert_with_fallback, insert_with_optional
from app.modules.emails.service import send_confirmation_email
from app.modules.events import ticket_types
from app.modules.seats.service import get_seat_summary

DEFAULT_EVENT_SLUG = "after-hours"

# Legacy insert shape for tables that predate the multi-event migration
_LEGACY_EVENT_KEYS = ["slug", "name", "attendee_count", "created_at"]

# Referral codes that override an event's price_inr. Keyed by event slug, then
# by lowercased/trimmed code. Add new codes here — no DB migration needed.
REFERRAL_PRICES: dict[str, dict[str, int]] = {}


def resolve_referral_price_inr(event: dict, referral_code: str | None) -> tuple[int, bool]:
    """Returns (price_inr, referral_applied). Falls back to the event's normal
    price_inr when there's no code, or the code doesn't match this event."""
    base_price = int(event.get("price_inr") or settings.ticket_amount_inr)
    if not referral_code:
        return base_price, False
    overrides = REFERRAL_PRICES.get(event.get("slug", ""), {})
    override_price = overrides.get(referral_code.strip().lower())
    if override_price is None:
        return base_price, False
    return override_price, True


# Completed historical events. Their rows stay in the database forever, but
# nothing in code may ever recreate them: seed_missing_events skips these
# slugs (so a deleted row stays deleted) and list_events does not seed-list
# them (existing DB rows still surface through the database loop below).
# _merge_seed keeps reading the dict for email copy, which is read-only.
RETIRED_EVENT_SLUGS = frozenset({
    "after-hours",
    "mumbai-networking",
    "bangalore-networking",
    "mumbai-pitch",
})


def _seed_events() -> dict[str, dict]:
    # Defaults used to create the DB row on first reference and to fill fields the
    # events table doesn't have yet (pre-migration). Once the row exists in
    # Supabase, the database is the source of truth — a new city only needs a new
    # `events` row. The email_* fields are copy for the confirmation email only.
    return {
        # NOTE: after-hours (IIT Delhi), mumbai-networking, bangalore-networking
        # and mumbai-pitch were permanently removed here — same precedent as
        # iit-delhi below. Those events are over / never happening; their rows
        # stay in the database (history preserved) but nothing in code may
        # list them as seeds or recreate them. Existing DB rows still resolve
        # via the database loop in list_events and via resolve_event.
        # NOTE: iit-delhi was permanently removed (migration
        # 030_remove_iit_delhi.sql). It must NOT reappear in this seed dict:
        # a seeded slug is what makes a missing row get re-created on read, so
        # keeping it here would resurrect the event the moment anyone asked for
        # it. GET /events/iit-delhi must stay a 404 forever.
        "bandra-networking": {
            "slug": "bandra-networking",
            "name": "The Unlisted — Bandra",
            "city": "Mumbai",
            "price_inr": settings.bandra_networking_ticket_amount_inr,
            "capacity": settings.bandra_networking_total_seats,
            "status": "active",
            "email_short_name": "The Unlisted — Bandra",
            "email_location": "in Bandra, Mumbai",
            "email_date": "Sunday, 11 October 2026 · 5:00 PM – 7:00 PM",
            "email_venue": "Bandra, Mumbai — exact venue shared with confirmed attendees over email",
        },
        "bandra-private": {
            "slug": "bandra-private",
            "name": "Private Group — Bandra",
            "city": "Mumbai",
            "price_inr": settings.bandra_private_ticket_amount_inr,
            "capacity": settings.bandra_private_total_seats,
            "status": "active",
            "email_short_name": "Private Group — Bandra",
            "email_location": "in Bandra, Mumbai",
            "email_date": "Sunday, 11 October 2026 · 5:00 PM – 7:00 PM",
            "email_venue": "Bandra, Mumbai — exact venue shared with confirmed attendees over email",
        },
    }


def _get_event_row(slug: str) -> dict | None:
    resp = client.request("GET", "/events", params={"slug": f"eq.{slug}", "select": "*"})
    if resp.status_code >= 400:
        return None
    rows = resp.json()
    return rows[0] if rows else None


def seed_missing_events() -> dict[str, bool]:
    """OPT-IN startup seed — only runs when SEED_EVENTS_ON_STARTUP=1.

    Deliberately NOT called from any request handler. Reads must never create
    rows: the old `_ensure_event_row()` insert-on-GET meant any slug present in
    code could resurrect a row the database no longer had (exactly how a
    removed event would have come back). Startup seeding is explicit, logged
    and off by default so production never gets an unrequested write.
    """
    created: dict[str, bool] = {}
    for slug, seed in _seed_events().items():
        if slug in RETIRED_EVENT_SLUGS:
            # A removed historical event must never come back, even if an
            # operator runs the opt-in startup seed.
            continue
        if _get_event_row(slug) is not None:
            continue
        created[slug] = False
        try:
            resp = insert_with_fallback(
                "events",
                [{
                    "slug": slug,
                    "name": seed["name"],
                    "city": seed.get("city"),
                    "price_inr": seed.get("price_inr"),
                    "capacity": seed.get("capacity"),
                    "status": seed.get("status", "active"),
                    "attendee_count": 0,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }],
                _LEGACY_EVENT_KEYS,
            )
            created[slug] = resp.status_code < 400
        except Exception:
            created[slug] = False
    return created


def _get_event_row_by_id(event_id: str) -> dict | None:
    if not event_id:
        return None
    resp = client.request("GET", "/events", params={"id": f"eq.{event_id}", "select": "*"})
    if resp.status_code >= 400 or not resp.json():
        return None
    return resp.json()[0]


def _merge_seed(row: dict) -> dict:
    """DB row is the source of truth; seed values only fill fields the row
    does not carry (pre-migration gaps)."""
    slug = row.get("slug", "")
    merged = dict(_seed_events().get(slug, {}))
    for key, value in row.items():
        if value is not None:
            merged[key] = value
    merged.setdefault("slug", slug)
    merged.setdefault("status", "active")
    if not merged.get("price_inr"):
        merged["price_inr"] = settings.ticket_amount_inr
    if not merged.get("capacity"):
        merged["capacity"] = settings.total_seats
    return merged


def resolve_event(slug: str | None) -> tuple[dict | None, dict | None]:
    """(event, alias) for a requested slug.

    Alias lookup runs FIRST so /events/bandra and /events/bandra-private
    resolve to the canonical Bandra event while every historical row keeps
    pointing at its original event id — nothing is renamed, nothing rewritten.
    Unknown slug -> (None, None) -> the router turns that into a 404.
    """
    if not slug:
        return None, None
    alias = ticket_types.find_alias(slug)
    row = None
    if alias:
        row = _get_event_row_by_id(alias.get("event_id"))
    if row is None:
        row = _get_event_row(slug)
    if row is None:
        return None, alias
    return _merge_seed(row), alias


def get_event(slug: str) -> dict | None:
    """Alias-aware event lookup. Returns None for unknown slugs (404)."""
    event, _alias = resolve_event(slug)
    return event


def list_events() -> list[dict]:
    """Legacy unfiltered list (admin exports). Kept byte-compatible."""
    events = [get_event(slug) for slug in _seed_events() if slug not in RETIRED_EVENT_SLUGS]
    resp = client.request("GET", "/events", params={"select": "*", "order": "created_at.asc"})
    if resp.status_code < 400:
        known = {e["slug"] for e in events if e}
        for row in resp.json():
            if row.get("slug") and row["slug"] not in known:
                events.append(get_event(row["slug"]))
    return [e for e in events if e]


# ─────────────────────────────────────────────────────────────────────────────
# Public catalog — the API surface the website renders from.
# ─────────────────────────────────────────────────────────────────────────────

_LIFECYCLES = ("draft", "published", "completed", "cancelled", "archived")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_dt(value) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        text = str(value).replace("Z", "+00:00")
        parsed = datetime.fromisoformat(text)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def lifecycle_of(event: dict) -> str:
    """Normalised lifecycle. Falls back to the legacy `status` column so the
    API behaves correctly before migration 027 has run."""
    value = event.get("lifecycle")
    if value in _LIFECYCLES:
        return value
    return "published" if event.get("status", "active") == "active" else "archived"


def event_registration_open(event: dict, tiers: list[dict], seats_remaining: int) -> bool:
    """One place that decides whether the buy button may exist."""
    if lifecycle_of(event) != "published":
        return False
    opens_at = _parse_dt(event.get("registration_opens_at"))
    closes_at = _parse_dt(event.get("registration_closes_at"))
    starts_at = _parse_dt(event.get("starts_at"))
    now = _now()
    if opens_at and now < opens_at:
        return False
    if closes_at and now > closes_at:
        return False
    if starts_at and now >= starts_at:
        return False
    return seats_remaining > 0


def _public_tiers(event: dict, seats_legacy: dict, preloaded_tiers: list[dict] | None = None) -> list[dict]:
    tiers = preloaded_tiers if preloaded_tiers is not None else ticket_types.tiers_with_stock(event.get("id"))
    if not tiers:
        return [ticket_types.synthetic_tier(event, seats_legacy)]
    return tiers


def build_event_dto(
    event: dict,
    *,
    alias: dict | None = None,
    referral_code: str | None = None,
    seats_legacy: dict | None = None,
    preloaded_tiers: list[dict] | None = None,
) -> dict:
    """Single event DTO used by GET /events, GET /events/{slug} and the
    ticket-type/seat sub-resources. Superset of the old response shape, so a
    pre-deploy frontend bundle that still reads `price_inr`/`seats` keeps
    working during the rollout."""
    slug = event.get("slug", "")
    tiers = (
        preloaded_tiers
        if preloaded_tiers
        else _public_tiers(
            event,
            seats_legacy or get_seat_summary(slug, default_total=event.get("capacity"), create_if_missing=False),
        )
    )

    capacity_total = sum(int(t["capacity"]) for t in tiers)
    seats_remaining = sum(int(t["remaining"]) for t in tiers)

    tier_hint = (alias or {}).get("ticket_type_slug")
    base_price = next(
        (int(t["price_inr"]) for t in tiers if tier_hint and t["slug"] == tier_hint),
        int(tiers[0]["price_inr"]) if tiers else int(event.get("price_inr") or 0),
    )
    price_inr, referral_applied = resolve_referral_price_inr(
        {**event, "price_inr": base_price}, referral_code
    )
    prices = [int(t["price_inr"]) for t in tiers]

    lifecycle = lifecycle_of(event)
    requested_slug = (alias or {}).get("slug") or slug

    return {
        # identity
        "id": event.get("id"),
        "slug": slug,
        "requested_slug": requested_slug,
        "canonical_slug": slug,
        "requested_tier_slug": tier_hint,
        # display
        "name": event.get("name", ""),
        "city": event.get("city") or "",
        "venue": event.get("venue") or "",
        "description": event.get("description") or "",
        "cover_image_url": event.get("cover_image_url") or "",
        "faq": event.get("faq") or [],
        "timezone": event.get("timezone") or "Asia/Kolkata",
        "starts_at": event.get("starts_at"),
        "ends_at": event.get("ends_at"),
        "registration_opens_at": event.get("registration_opens_at"),
        "registration_closes_at": event.get("registration_closes_at"),
        # state
        "lifecycle": lifecycle,
        "status": event.get("status", "active"),
        "registration_open": event_registration_open(event, tiers, seats_remaining),
        "sort_order": int(event.get("sort_order") or 0),
        # inventory (derived from registrations, never seats.reserved)
        "capacity_total": capacity_total,
        "capacity": capacity_total,  # legacy field name, kept for old bundles
        "seats_remaining": seats_remaining,
        "seats": {
            "total": capacity_total,
            "reserved": max(0, capacity_total - seats_remaining),
            "remaining": seats_remaining,
        },
        # pricing (legacy field kept for old bundles)
        "price_inr": price_inr,
        "price_from": min(prices) if prices else price_inr,
        "price_to": max(prices) if prices else price_inr,
        "referral_applied": referral_applied,
        "tiers": tiers,
    }


def list_public_events(window: str = "upcoming") -> list[dict]:
    """The public listing. Database decides membership, not frontend JSX.

    upcoming (default): published events that have not started yet.
                        Past events never appear here.
    past:               completed / archived / cancelled, plus published
                        events whose start time has passed (archive view).
    all:                everything except drafts.
    """
    if window not in ("upcoming", "past", "all"):
        window = "upcoming"

    resp = client.request("GET", "/events", params={"select": "*", "order": "created_at.asc"})
    rows = resp.json() if resp.status_code < 400 else []

    now = _now()
    selected: list[dict] = []
    for row in rows:
        event = _merge_seed(row)
        lifecycle = lifecycle_of(event)
        starts_at = _parse_dt(event.get("starts_at"))

        if lifecycle == "draft":
            if window != "all":
                continue
            continue  # drafts are never public, even in `all`

        is_future = starts_at is None or starts_at > now
        if window == "upcoming":
            if lifecycle == "published" and is_future:
                selected.append(event)
        elif window == "past":
            if lifecycle in ("completed", "archived", "cancelled") or (
                lifecycle == "published" and not is_future
            ):
                selected.append(event)
        else:
            selected.append(event)

    def _sort_key(event: dict):
        starts_at = _parse_dt(event.get("starts_at"))
        # upcoming: soonest first; past: most recent first; both never-missing.
        ts = starts_at.timestamp() if starts_at else (0.0 if window != "past" else 0.0)
        order = int(event.get("sort_order") or 0)
        if window == "past":
            return (-ts, order)
        return (ts, order)

    selected.sort(key=_sort_key)

    tiers_by_event = ticket_types.tiers_with_stock_bulk(
        [str(e.get("id")) for e in selected if e.get("id")]
    )

    out = []
    for event in selected:
        try:
            eid = str(event.get("id") or "")
            out.append(build_event_dto(event, preloaded_tiers=tiers_by_event.get(eid)))
        except Exception:
            continue
    return out


_LEGACY_ATTENDEE_KEYS = [
    "event_id", "user_id", "email", "full_name", "seat_number", "payment_id", "order_id", "created_at",
]


def record_event_attendee(
    event: dict,
    user_id: str,
    email: str,
    full_name: str,
    seat_number: int,
    payment_id: str,
    order_id: str,
    quantity: int = 1,
    phone: str = "",
    amount_inr: int | None = None,
    ticket_type_id: str | None = None,
) -> dict:
    event_id = event.get("id")
    if not event_id:
        return {"skipped": True, "reason": "event row missing id"}

    existing = client.request("GET", "/event_attendees", params={"payment_id": f"eq.{payment_id}", "select": "id"})
    if existing.status_code < 400 and existing.json():
        return {"skipped": True, "reason": "already recorded"}

    attendee_row = {
        "event_id": event_id,
        "user_id": user_id,
        "email": email,
        "full_name": full_name,
        "phone": phone,
        "seat_number": seat_number,
        "payment_id": payment_id,
        "order_id": order_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    if ticket_type_id:
        attendee_row["ticket_type_id"] = ticket_type_id
    insert_resp = insert_with_optional(
        "event_attendees", [attendee_row], _LEGACY_ATTENDEE_KEYS, ("ticket_type_id",)
    )

    attendee_count = int(event.get("attendee_count", 0)) + max(1, quantity)
    client.request("PATCH", "/events", params={"id": f"eq.{event_id}"}, json={"attendee_count": attendee_count})

    try:
        if amount_inr is None:
            amount_inr = int(event.get("price_inr") or settings.ticket_amount_inr) * max(1, quantity)
        send_confirmation_email(
            email, full_name or "Founder", seat_number, order_id, payment_id,
            amount_inr, event,
        )
    except Exception:
        pass

    created = insert_resp.json()[0] if insert_resp.status_code < 400 and insert_resp.json() else attendee_row
    return {
        "id": created.get("id", ""),
        "event_id": event_id,
        "user_id": user_id,
        "email": email,
        "full_name": full_name,
        "seat_number": seat_number,
        "payment_id": payment_id,
        "order_id": order_id,
        "created_at": attendee_row["created_at"],
    }
