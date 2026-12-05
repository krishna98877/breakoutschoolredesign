import csv
from io import StringIO

from fastapi import HTTPException, status

from app.core.config import settings
from app.database.supabase import client
from app.modules.events.service import DEFAULT_EVENT_SLUG, list_events
from app.modules.events.ticket_types import resolve_tier
from app.modules.payments.service import (
    _load_order_tiers,
    _require_open_event,
    insert_completed_payment,
)
from app.modules.registrations.service import create_registration
from app.modules.seats.service import get_seat_summary, reserve_seats
from app.modules.payments.service import link_payment_registration
from app.modules.loyalty import service as loyalty


def _fetch_all_rows(table: str, select: str = "*") -> list[dict]:
    resp = client.request("GET", f"/{table}", params={"select": select, "order": "created_at.desc"})
    return resp.json() if resp.status_code < 400 else []


def _events_by_id() -> dict[str, dict]:
    resp = client.request("GET", "/events", params={"select": "*"})
    if resp.status_code >= 400:
        return {}
    return {row["id"]: row for row in resp.json() if row.get("id")}


def get_loyalty_report() -> dict:
    """Loyalty visibility for the admin dashboard: active entitlements,
    remaining uses, who holds a benefit, redemption history, discount given,
    source payment/registration and the event each redemption was spent on.
    Read-only — the engine itself lives in app.modules.loyalty."""
    from app.modules.loyalty.service import loyalty_report

    return loyalty_report()


def _annotate_event(rows: list[dict], events_by_id: dict[str, dict]) -> list[dict]:
    # Rows without an event_id predate the multi-event migration → Delhi event
    for row in rows:
        ev = events_by_id.get(row.get("event_id"))
        row["event_slug"] = ev.get("slug", DEFAULT_EVENT_SLUG) if ev else DEFAULT_EVENT_SLUG
        row["event_name"] = ev.get("name", "After Hours — IIT Delhi") if ev else "After Hours — IIT Delhi"
        row["event_city"] = (ev.get("city") or "Delhi") if ev else "Delhi"
    return rows


def _filter_by_event(rows: list[dict], event_slug: str | None) -> list[dict]:
    if not event_slug:
        return rows
    return [row for row in rows if row.get("event_slug") == event_slug]


def _unique_emails() -> list[dict]:
    # select=* so this keeps working whether or not the phone column exists yet
    users = _fetch_all_rows("users", select="*")
    login_events = _fetch_all_rows("login_events", select="email, user_id, created_at")

    merged: dict[str, dict] = {}

    for row in users:
      email = (row.get("email") or "").strip().lower()
      if not email:
          continue
      merged[email] = {
          "email": email,
          "full_name": row.get("full_name", ""),
          "phone": row.get("phone") or "",
          "user_id": row.get("id", ""),
          "source": "users",
          "login_count": 0,
      }

    for row in login_events:
        email = (row.get("email") or "").strip().lower()
        if not email:
            continue
        existing = merged.get(email)
        if existing is None:
            merged[email] = {
                "email": email,
                "full_name": "",
                "phone": "",
                "user_id": row.get("user_id", ""),
                "source": "login_events",
                "login_count": 1,
            }
        else:
            existing["login_count"] = int(existing.get("login_count", 0)) + 1
            existing["source"] = "users+login_events"

    return sorted(merged.values(), key=lambda item: item["email"])


def _event_attendees() -> list[dict]:
    rows = _fetch_all_rows("event_attendees", select="*")
    return rows


def _event_breakdown(
    registrations: list[dict],
    attendees: list[dict],
    payments: list[dict],
) -> list[dict]:
    breakdown = []
    for event in list_events():
        slug = event["slug"]
        completed = [p for p in payments if p.get("event_slug") == slug and p.get("status") == "completed"]
        breakdown.append({
            "slug": slug,
            "name": event.get("name", ""),
            "city": event.get("city", ""),
            "price_inr": int(event.get("price_inr") or 0),
            "capacity": int(event.get("capacity") or 0),
            "status": event.get("status", "active"),
            "seats": get_seat_summary(slug, default_total=event.get("capacity")),
            "registration_count": sum(1 for r in registrations if r.get("event_slug") == slug),
            "attendee_count": sum(1 for a in attendees if a.get("event_slug") == slug),
            "revenue_inr": sum(p.get("amount", 0) for p in completed) // 100,
        })
    return breakdown


def get_dashboard() -> dict:
    seat_resp = client.request("GET", "/seats", params={"select": "*", "limit": "1"})
    reserved = 0
    if seat_resp.status_code < 400 and seat_resp.json():
        reserved = seat_resp.json()[0].get("reserved", 0)
    total = settings.total_seats
    remaining = total - reserved

    events_by_id = _events_by_id()
    payments = _annotate_event(_fetch_all_rows("payments", select="*"), events_by_id)
    revenue_paise = sum(p.get("amount", 0) for p in payments)

    login_events = _fetch_all_rows("login_events", select="email, user_id, created_at")
    unique_emails = _unique_emails()
    event_attendees = _annotate_event(_event_attendees(), events_by_id)
    registrations = _annotate_event(_fetch_all_rows("registrations", select="*"), events_by_id)

    return {
        "total_seats": total,
        "reserved_seats": reserved,
        "remaining_seats": remaining,
        "revenue_inr": revenue_paise // 100,
        "revenue_paise": revenue_paise,
        "total_login_events": len(login_events),
        "unique_email_count": len(unique_emails),
        "event_attendee_count": len(event_attendees),
        "registration_count": len(registrations),
        "events": _event_breakdown(registrations, event_attendees, payments),
        "latest_registrations": registrations[:5],
        "latest_payments": payments[:5],
    }


def export_emails_csv() -> str:
    rows = _unique_emails()

    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["Email", "Full Name", "Phone", "User ID", "Source", "Login Count"])

    for row in rows:
        writer.writerow([
            row.get("email", ""),
            row.get("full_name", ""),
            row.get("phone", ""),
            row.get("user_id", ""),
            row.get("source", ""),
            row.get("login_count", 0),
        ])

    return output.getvalue()


def export_event_attendees_csv(event_slug: str | None = None) -> str:
    rows = _filter_by_event(_annotate_event(_event_attendees(), _events_by_id()), event_slug)

    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["Event", "City", "Email", "Full Name", "Phone", "User ID", "Seat #", "Payment ID", "Order ID", "Created At"])

    for row in rows:
        writer.writerow([
            row.get("event_name", ""),
            row.get("event_city", ""),
            row.get("email", ""),
            row.get("full_name", ""),
            row.get("phone", ""),
            row.get("user_id", ""),
            row.get("seat_number", ""),
            row.get("payment_id", ""),
            row.get("order_id", ""),
            row.get("created_at", ""),
        ])

    return output.getvalue()


def export_registrations_csv(event_slug: str | None = None) -> str:
    data = _filter_by_event(_annotate_event(_fetch_all_rows("registrations", select="*"), _events_by_id()), event_slug)

    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["Event", "City", "Seat #", "Email", "Full Name", "Phone", "User ID", "Order ID", "Payment ID", "Status", "Registered At", "Meet Request"])

    for row in data:
        writer.writerow([
            row.get("event_name", ""),
            row.get("event_city", ""),
            f"#{row.get('seat_number', '')}",
            row.get("email", ""),
            row.get("full_name", ""),
            row.get("phone", ""),
            row.get("user_id", ""),
            row.get("order_id", ""),
            row.get("payment_id", ""),
            row.get("status", ""),
            row.get("created_at", ""),
            # Admin-gated export (require_admin on the router): the ONLY
            # customer-facing surface where answers appear. Formula-guarded.
            _csv_cell(row.get("meet_request") or ""),
        ])

    return output.getvalue()


# ─── Manual (offline) purchases — UPI / QR / bank transfer received ──────────

def _csv_cell(value: object) -> str:
    """Spreadsheet-safe cell: a leading = + - @ (or tab/newline) would turn an
    admin CSV download into a formula on open. A single leading quote forces
    text treatment in Excel/Sheets and is invisible in the cell display."""
    text = "" if value is None else str(value)
    if text[:1] in ("=", "+", "-", "@", "\t", "\n", "\r"):
        return "'" + text
    return text


def record_manual_purchase(
    *,
    user_id: str,
    event_slug: str,
    payment_reference: str,
    quantity: int = 1,
    ticket_type_id: str | None = None,
    meet_request: object = None,
) -> dict:
    """Record a payment that already arrived OUTSIDE Razorpay (the static QR
    and the rzp.io page link cannot take a dynamic discounted amount, so the
    operator records it here after money is seen).

    Exactly like the Razorpay path: server-side pricing, reserve seats, create
    the registration, hard-link payment<->registration, and grant loyalty via
    the same engine (a full-price 99900 single Private Group buy grants, a
    75000 buy or a multi-quantity order does not). `payment_reference` is the
    idempotency key — the same UPI UTR recorded twice never sells two seats.

    The amount is NEVER accepted from the client: it is the resolved tier's
    price times quantity.
    """
    if quantity < 1:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="quantity must be at least 1")
    ref = (payment_reference or "").strip()
    if len(ref) < 3:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="payment_reference is required")

    # Idempotency: this exact reference was already recorded (retry / double
    # submit from the ops screen).
    existing = client.request(
        "GET",
        "/payments",
        params={"payment_id": f"eq.{ref}", "select": "payment_id, order_id, amount, status", "limit": "1"},
    )
    if existing.status_code < 400 and existing.json():
        row = existing.json()[0]
        return {
            "already_processed": True,
            "payment_id": ref,
            "order_id": row.get("order_id") or f"manual-{ref}",
            "registration_id": "",
            "event_slug": event_slug,
            "quantity": quantity,
            "original_amount_paise": int(row.get("amount") or 0),
            "final_amount_paise": int(row.get("amount") or 0),
            "loyalty_granted": False,
        }

    event, alias = _require_open_event(event_slug, ticket_type_id)
    slug = event.get("slug", event_slug)
    tiers = _load_order_tiers(event)
    tier = resolve_tier(
        event,
        tiers,
        tier_id=ticket_type_id,
        tier_slug=(alias or {}).get("ticket_type_slug"),
    )

    if tier is None:
        seats = get_seat_summary(slug, default_total=event.get("capacity"), create_if_missing=False)
        if seats["remaining"] < quantity:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Not enough seats available")
        price_inr = int(event.get("price_inr") or 0)
        tier_id, tier_slug = None, None
    else:
        if tier["remaining"] < quantity:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Not enough seats available")
        price_inr = int(tier["price_inr"])
        tier_id, tier_slug = tier["id"], tier["slug"]

    total_paise = price_inr * 100 * quantity
    if total_paise < 100:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Amount must be at least 100 paise")

    order_id = f"manual-{ref}"
    insert_completed_payment(
        user_id=user_id,
        payment_id=ref,
        order_id=order_id,
        amount_paise=total_paise,
        event_id=event.get("id"),
        ticket_type_id=tier_id,
    )
    reserve_seats(quantity, slug)
    registration = create_registration(
        user_id, ref, order_id, quantity, slug,
        amount_inr=total_paise // 100,
        ticket_type_id=tier_id,
        meet_request=meet_request,
    )
    if registration.get("id"):
        link_payment_registration(ref, registration["id"])

    granted = loyalty.grant_for_purchase(
        user_id=user_id,
        payment_id=ref,
        registration_id=registration.get("id"),
        event_slug=slug,
        ticket_slug=tier_slug,
        charged_paise=total_paise,
    )

    return {
        "already_processed": False,
        "payment_id": ref,
        "order_id": order_id,
        "registration_id": registration.get("id", ""),
        "event_slug": slug,
        "quantity": quantity,
        "original_amount_paise": total_paise,
        "final_amount_paise": total_paise,
        "loyalty_granted": bool(granted),
    }
