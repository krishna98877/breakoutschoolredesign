from datetime import datetime, timezone

from app.database.supabase import client, insert_with_optional
from app.modules.events.service import DEFAULT_EVENT_SLUG, get_event, record_event_attendee

_LEGACY_REGISTRATION_KEYS = ["user_id", "seat_number", "created_at"]
# Only present after migrations 034/038; dropped from the row (not from
# order_id/payment_id/event_id) if the column does not exist yet.
_OPTIONAL_REGISTRATION_KEYS = ("ticket_type_id", "meet_request")

# "Who would you like to meet?" — free text, admin eyes only. Capped so one
# field cannot bloat the row; leading/trailing whitespace is noise.
MEET_REQUEST_MAX_LEN = 500


def sanitize_meet_request(value: object) -> str | None:
    """Clean an optional meet-request answer. Returns None when empty.

    Never raises: untrusted input degrades to "no answer", never a 500.
    """
    if value is None:
        return None
    try:
        text = str(value).strip()
    except Exception:
        return None
    if not text:
        return None
    return text[:MEET_REQUEST_MAX_LEN]


def _next_seat_base(event_id: str | None) -> int:
    # Seat numbers count within the event, so Delhi and Mumbai each start at #1
    if event_id:
        count_resp = client.request("GET", "/registrations", params={"select": "id", "event_id": f"eq.{event_id}"})
        if count_resp.status_code < 400:
            return len(count_resp.json())
    count_resp = client.request("GET", "/registrations", params={"select": "id"})
    return len(count_resp.json()) if count_resp.status_code < 400 else 0


def create_registration(
    user_id: str,
    payment_id: str,
    order_id: str,
    quantity: int = 1,
    event_slug: str = DEFAULT_EVENT_SLUG,
    amount_inr: int | None = None,
    ticket_type_id: str | None = None,
    meet_request: object = None,
) -> dict:
    # The answer travels with the registration row only (migration 038). It
    # is deliberately NOT copied to event_attendees, NOT put on Razorpay
    # order notes, and NOT returned to the caller — admin surfaces only.
    meet_answer = sanitize_meet_request(meet_request)
    event = get_event(event_slug) or {"slug": event_slug}
    event_id = event.get("id")

    user_resp = client.request("GET", "/users", params={"id": f"eq.{user_id}"})
    user_email = ""
    user_name = "Founder"
    user_phone = ""
    if user_resp.status_code < 400 and user_resp.json():
        user_email = (user_resp.json()[0].get("email") or "").strip().lower()
        user_name = user_resp.json()[0].get("full_name", "Founder")
        user_phone = (user_resp.json()[0].get("phone") or "").strip()

    base = _next_seat_base(event_id)
    created_at = datetime.now(timezone.utc).isoformat()
    rows = []
    for i in range(max(1, quantity)):
        row = {
            "user_id": user_id,
            "payment_id": payment_id,
            "order_id": order_id,
            "seat_number": base + i + 1,
            "status": "confirmed",
            "email": user_email,
            "full_name": user_name,
            "phone": user_phone,
            "created_at": created_at,
        }
        if event_id:
            row["event_id"] = event_id
        if ticket_type_id:
            # Which tier was bought — NULL for every historical registration.
            row["ticket_type_id"] = ticket_type_id
        if meet_answer:
            row["meet_request"] = meet_answer
        rows.append(row)

    insert_resp = insert_with_optional(
        "registrations", rows, _LEGACY_REGISTRATION_KEYS, _OPTIONAL_REGISTRATION_KEYS
    )

    if user_email:
        try:
            record_event_attendee(
                event, user_id, user_email, user_name, rows[0]["seat_number"],
                payment_id, order_id, quantity, phone=user_phone, amount_inr=amount_inr,
                ticket_type_id=ticket_type_id,
            )
        except Exception:
            pass

    created = insert_resp.json()[0] if insert_resp.status_code < 400 and insert_resp.json() else rows[0]
    return {
        "id": created.get("id", ""),
        "user_id": user_id,
        "event_id": event_id or "",
        "event_slug": event.get("slug", event_slug),
        "payment_id": payment_id,
        "order_id": order_id,
        "seat_number": rows[0]["seat_number"],
        "quantity": len(rows),
        "status": "confirmed",
        "created_at": created_at,
    }
