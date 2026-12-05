from app.core.config import settings
from app.modules.emails.templates import CONFIRMATION_HTML

# Copy used when no event is passed (the original Delhi event)
_DEFAULT_EVENT_COPY = {
    "name": "After Hours — IIT Delhi",
    "email_short_name": "After Hours",
    "email_location": "at IIT Delhi",
    "email_date": "16 August 2026 · 5:00 PM",
    "email_venue": "IIT Delhi · Hauz Khas, New Delhi 110016",
}


def _event_copy(event: dict | None) -> dict:
    if not event:
        return _DEFAULT_EVENT_COPY
    city = event.get("city") or ""
    return {
        "name": event.get("name") or _DEFAULT_EVENT_COPY["name"],
        "email_short_name": event.get("email_short_name") or event.get("name") or _DEFAULT_EVENT_COPY["email_short_name"],
        "email_location": event.get("email_location") or (f"in {city}" if city else ""),
        "email_date": event.get("email_date") or "Details shared with confirmed attendees",
        "email_venue": event.get("email_venue") or city or "Venue shared with confirmed attendees",
    }


def send_confirmation_email(
    email: str,
    name: str,
    seat_number: int,
    order_id: str,
    payment_id: str,
    amount: int,
    event: dict | None = None,
) -> dict:
    if not settings.resend_api_key:
        return {"skipped": True, "reason": "RESEND_API_KEY not configured"}

    import resend
    resend.api_key = settings.resend_api_key

    copy = _event_copy(event)
    display_name = (name or "").strip() or "there"
    # Online events (mumbai-pitch) should not show the cafe/venue copy
    venue_lower = (copy.get("email_venue") or "").lower()
    location_lower = (copy.get("email_location") or "").lower()
    is_online = "online" in venue_lower or "online" in location_lower
    venue_note = (
        "&#x1F4A1; This is an online event — the video call link will be shared with confirmed attendees over email closer to the date."
        if is_online
        else "&#x2615; The first coffee or tea is on us. If you want anything extra from the caf&eacute; menu, please settle that directly with the venue while you're there."
    )
    html = (
        CONFIRMATION_HTML.replace("{attendee_name}", display_name)
        .replace("{seat_number}", str(seat_number).zfill(3))
        .replace("{order_id}", order_id)
        .replace("{payment_id}", payment_id)
        .replace("{amount}", f"{amount:,}")
        .replace("{event_short_name}", copy["email_short_name"])
        .replace("{event_location}", copy["email_location"])
        .replace("{event_full_name}", copy["name"])
        .replace("{event_date}", copy["email_date"])
        .replace("{event_venue}", copy["email_venue"])
        .replace("{venue_note}", venue_note)
    )

    params = {
        "from": settings.email_from,
        "to": [email],
        "reply_to": settings.email_reply_to,
        "subject": f"\U0001F389 Congratulations {display_name}! Payment confirmed — {copy['email_short_name']}",
        "html": html,
    }

    response = resend.Emails.send(params)
    return response
