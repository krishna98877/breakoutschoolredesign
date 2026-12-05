from datetime import datetime, timezone

from fastapi import HTTPException, status

from app.core.config import settings
from app.database.supabase import client, insert_with_optional
from app.modules.events.service import (
    event_registration_open,
    get_event,
    lifecycle_of,
    resolve_event,
    resolve_referral_price_inr,
)
from app.modules.events.ticket_types import resolve_tier, synthetic_tier, tiers_with_stock
from app.modules.loyalty import service as loyalty
from app.modules.payments.razorpay import client as rz_client
from app.modules.seats.service import get_seat_summary

_LEGACY_PAYMENT_KEYS = ["user_id", "amount", "status", "created_at"]
# Columns that only exist after migrations 033/034. If they are absent the row
# is retried WITHOUT them — never downgraded to _LEGACY_PAYMENT_KEYS first, or
# order_id/payment_id/event_id would be lost on a pre-migration database.
_OPTIONAL_PAYMENT_KEYS = ("ticket_type_id", "registration_id")

# Note keys the CLIENT may never set: they decide what is charged and what
# verification later trusts. Anything supplied by the client under these names
# is dropped before the order is created (tampered discount/final amount —
# including a smuggled loyalty coupon or entitlement id).
_SERVER_ONLY_NOTE_KEYS = (
    "event_slug",
    "ticket_paise",
    "original_amount_paise",
    "amount_paise",
    "final_amount_paise",
    "discount_paise",
    "discount_amount_paise",
    "discount_percent",
    "entitlement_id",
    "loyalty_coupon_code",
    "ticket_type_id",
    "ticket_slug",
    "referral_code",
)


def _event_price_inr(event: dict) -> int:
    return int(event.get("price_inr") or settings.ticket_amount_inr)


def _receipt_prefix(event_slug: str) -> str:
    # "after-hours" -> "ah", "mumbai-networking" -> "mn"
    return "".join(word[0] for word in event_slug.split("-") if word)[:4] or "ev"


def _insert_payment_row(payment_record: dict):
    return insert_with_optional(
        "payments", [payment_record], _LEGACY_PAYMENT_KEYS, _OPTIONAL_PAYMENT_KEYS
    )


def _load_order_tiers(event: dict) -> list[dict]:
    tiers = tiers_with_stock(event.get("id"))
    if tiers:
        return tiers
    seats = get_seat_summary(
        event.get("slug", ""), default_total=event.get("capacity"), create_if_missing=False
    )
    return [synthetic_tier(event, seats)]


def _require_open_event(event_slug: str, ticket_type_id: str | None) -> tuple[dict, dict | None]:
    """Resolve + authorise. There is no default event: a missing/invalid slug
    is a 404, a closed event is not purchasable."""
    event, alias = resolve_event(event_slug)
    if event is None or lifecycle_of(event) == "draft":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    if lifecycle_of(event) != "published":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Event not found",
        )
    return event, alias


def create_order(
    user_id: str,
    event_slug: str,
    notes: dict | None = None,
    referral_code: str | None = None,
    ticket_type_id: str | None = None,
    loyalty_coupon_code: str | None = None,
    ticket_type_slug: str | None = None,
) -> dict:
    if not event_slug:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="event_slug is required — this API has no default event",
        )

    event, alias = _require_open_event(event_slug, ticket_type_id)
    tiers = _load_order_tiers(event)
    tier = resolve_tier(
        event,
        tiers,
        tier_id=ticket_type_id,
        tier_slug=ticket_type_slug or (alias or {}).get("ticket_type_slug"),
    )

    if tier is None:
        # Event with no resolvable tier should not be sellable, but stay
        # defensive: fall back to the event row's own price/seat pool.
        seats = get_seat_summary(
            event.get("slug", ""), default_total=event.get("capacity"), create_if_missing=False
        )
        if seats["remaining"] <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Sold Out — all seats are reserved"
            )
        price_inr, referral_applied = resolve_referral_price_inr(event, referral_code)
        ticket_paise = price_inr * 100
        tier_id, tier_slug = None, None
    else:
        if not event_registration_open(event, tiers, sum(t["remaining"] for t in tiers)):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Registration is closed for this event",
            )
        if tier["remaining"] <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Sold Out — all seats are reserved"
            )
        # Client never dictates the amount: the tier's price, server-side.
        price_inr, referral_applied = resolve_referral_price_inr(
            {**event, "price_inr": tier["price_inr"]}, referral_code
        )
        ticket_paise = price_inr * 100
        tier_id, tier_slug = tier["id"], tier["slug"]

    if ticket_paise < 100:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Amount must be at least 100 paise"
        )

    # ── Loyalty (10% off next 3 events, user-applied coupon) ────────────────
    # The backend alone decides eligibility, the percentage, the discount and
    # the payable amount. Nothing a client sends is read here — including the
    # coupon: `loyalty_coupon_code` is validated against THIS user's
    # entitlement by the loyalty service, or the order is refused.
    discount = loyalty.calculate_discount(
        user_id,
        event.get("slug", event_slug),
        tier_id,
        ticket_paise,
        event=event,
        tier=tier,
        coupon_code=loyalty_coupon_code,
    )
    if (
        not discount["loyalty_applied"]
        and discount.get("reason") in loyalty.COUPON_ERROR_REASONS
    ):
        # The customer explicitly applied a code that cannot be granted —
        # failing loudly beats silently charging a different amount.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=loyalty.COUPON_ERROR_DETAIL,
        )
    final_paise = int(discount["final_amount_paise"])
    if final_paise < 100:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Amount must be at least 100 paise"
        )

    # Everything verification needs travels on the order itself, captured NOW:
    # the ORIGINAL tier price, the discount that was applied and the final
    # payable amount — so a later price change or a changed entitlement can
    # never corrupt verification. Spec names + legacy aliases are both written
    # so orders created before this deploy still verify correctly.
    order_notes = {
        k: v for k, v in dict(notes or {}).items() if k not in _SERVER_ONLY_NOTE_KEYS
    }
    order_notes["event_slug"] = event.get("slug", event_slug)
    order_notes["ticket_paise"] = ticket_paise  # ORIGINAL price — never overwritten
    order_notes["original_amount_paise"] = ticket_paise  # same value, spec name
    order_notes["amount_paise"] = final_paise
    order_notes["final_amount_paise"] = final_paise
    if discount["loyalty_applied"]:
        order_notes["discount_paise"] = discount["discount_amount_paise"]  # legacy name
        order_notes["discount_amount_paise"] = discount["discount_amount_paise"]
        order_notes["discount_percent"] = discount["discount_percent"]
        order_notes["entitlement_id"] = discount["entitlement_id"]
        if (loyalty_coupon_code or "").strip():
            # The validated code the customer actually applied (never any
            # client-supplied value that was not validated above).
            order_notes["loyalty_coupon_code"] = loyalty_coupon_code.strip().upper()
    if tier_id:
        order_notes["ticket_type_id"] = tier_id
    if tier_slug:
        order_notes["ticket_slug"] = tier_slug
    if referral_applied:
        order_notes["referral_code"] = referral_code.strip().lower()

    try:
        order = rz_client.order.create({
            "amount": final_paise,
            "currency": "INR",
            "receipt": f"{_receipt_prefix(event.get('slug', event_slug))}_{user_id[:8]}_"
                       f"{int(datetime.now(timezone.utc).timestamp())}",
            "notes": order_notes,
        })
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Razorpay order failed: {e}"
        )

    return {
        "order_id": order["id"],
        "amount": order["amount"],
        "currency": order["currency"],
        "key_id": settings.razorpay_key_id,
        "event_slug": event.get("slug", event_slug),
        "ticket_type_id": tier_id,
        "ticket_slug": tier_slug,
        # The discount block the checkout renders. Display only — the amount
        # above is already the discounted, backend-calculated figure.
        "original_amount_paise": int(discount["original_amount_paise"]),
        "discount_type": discount["discount_type"],
        "discount_percent": discount["discount_percent"],
        "discount_amount_paise": int(discount["discount_amount_paise"]),
        "final_amount_paise": final_paise,
        "loyalty_applied": bool(discount["loyalty_applied"]),
        "remaining_uses": discount["remaining_uses"],
    }


def verify_payment(
    order_id: str,
    payment_id: str,
    signature: str,
    user_id: str,
    event_slug: str | None = None,
) -> dict:
    # Same payment verified twice (page refresh / retry) must not reserve seats again
    existing = client.request(
        "GET", "/payments",
        params={"payment_id": f"eq.{payment_id}", "status": "eq.completed", "select": "id"},
    )
    if existing.status_code < 400 and existing.json():
        return {
            "verified": True,
            "order_id": order_id,
            "payment_id": payment_id,
            "quantity": 0,
            "event_slug": event_slug or "",
            "already_processed": True,
        }

    try:
        rz_client.utility.verify_payment_signature({
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
            "razorpay_signature": signature,
        })
        verified = True
    except Exception:
        verified = False

    # The order's notes (set server-side at creation) are the authority on the
    # event, the tier AND the amount charged. The client-passed slug is only a
    # fallback for orders created before this deployment.
    resolved_slug = event_slug or ""
    notes: dict = {}
    try:
        order = rz_client.order.fetch(order_id)
        notes = order.get("notes") or {}
        if isinstance(notes, dict) and notes.get("event_slug"):
            resolved_slug = str(notes["event_slug"])
    except Exception:
        pass

    event = get_event(resolved_slug) or {}

    def _note_int(key: str) -> int:
        try:
            return int((notes or {}).get(key) or 0)
        except (TypeError, ValueError):
            return 0

    # Order notes (written server-side at creation) are the authority on the
    # ORIGINAL price, the discount applied and the FINAL amount payable. The
    # tier price is never re-read from the database here — a price changed
    # after order creation must not change what verification expects, and a
    # client-supplied amount is never trusted. Spec names are read first,
    # legacy aliases fall back for orders created before this deploy.
    original_paise = _note_int("original_amount_paise") or _note_int("ticket_paise")
    discount_paise = _note_int("discount_amount_paise") or _note_int("discount_paise")
    final_paise = _note_int("final_amount_paise")
    if not final_paise:
        final_paise = max(0, original_paise - discount_paise)
    if not original_paise:
        # Legacy orders created before these notes existed.
        original_paise = _event_price_inr(event) * 100 or 100
    if not final_paise:
        final_paise = original_paise

    reject_reason: str | None = None
    charged_paise = final_paise
    if verified:
        reported = 0
        try:
            payment = rz_client.payment.fetch(payment_id)
            reported = int(payment.get("amount") or 0)
        except Exception:
            reported = 0
        if reported and reported != final_paise:
            # What Razorpay captured does not match what this order said it
            # would charge: order creation wins, verification is rejected.
            verified = False
            reject_reason = "amount_mismatch"
        else:
            charged_paise = final_paise

    quantity = max(1, charged_paise // original_paise) if original_paise else 1

    payment_record = {
        "user_id": user_id,
        "order_id": order_id,
        "payment_id": payment_id,
        "amount": charged_paise,
        "status": "completed" if verified else "failed",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    if event.get("id"):
        payment_record["event_id"] = event["id"]
    if isinstance(notes, dict) and notes.get("ticket_type_id"):
        payment_record["ticket_type_id"] = notes["ticket_type_id"]
    _insert_payment_row(payment_record)

    loyalty_applied = bool(discount_paise and notes.get("entitlement_id"))
    result = {
        "verified": verified,
        "order_id": order_id,
        "payment_id": payment_id,
        "quantity": quantity,
        "event_slug": resolved_slug,
        "ticket_type_id": payment_record.get("ticket_type_id"),
        "already_processed": False,
        # Actual amount charged — source of truth for the confirmation email,
        # never recomputed from the base ticket price.
        "amount_inr": charged_paise // 100,
        "original_amount_paise": original_paise,
        "discount_paise": discount_paise,
        "final_amount_paise": charged_paise,
        "loyalty_applied": loyalty_applied,
        "reject_reason": reject_reason,
        # Internal (dropped by the response model): what the router needs to
        # consume the benefit and to recognise a qualifying Rs999 purchase.
        "ticket_slug": (notes or {}).get("ticket_slug"),
        # Internal: consumed by the router AFTER the registration exists.
        # Not part of the response model — the entitlement id never leaves.
        "loyalty": {
            "applied": loyalty_applied,
            "entitlement_id": (notes or {}).get("entitlement_id"),
            "discount_paise": discount_paise,
            "discount_percent": _note_int("discount_percent") or None,
            "final_amount_paise": charged_paise,
        },
    }
    return result


def link_payment_registration(payment_id: str, registration_id: str) -> None:
    """Hard-link payment -> registration (migration 033). Best-effort: if the
    column does not exist yet this fails silently and the soft link on
    payment_id still works exactly as before."""
    if not payment_id or not registration_id:
        return
    try:
        client.request(
            "PATCH",
            "/payments",
            params={"payment_id": f"eq.{payment_id}"},
            json={"registration_id": registration_id},
        )
    except Exception:
        pass


def insert_completed_payment(
    *,
    user_id: str,
    payment_id: str,
    order_id: str,
    amount_paise: int,
    event_id: str | None = None,
    ticket_type_id: str | None = None,
) -> dict:
    """Record a COMPLETED payment that arrived OUTSIDE the Razorpay verify
    flow (admin manual purchase for a UPI/QR/bank transfer already received).
    Same row shape verify_payment writes, so reporting, exports and loyalty
    treat it identically. `payment_id` is the ops-supplied reference and is
    the idempotency key."""
    record = {
        "user_id": user_id,
        "order_id": order_id,
        "payment_id": payment_id,
        "amount": int(amount_paise),
        "status": "completed",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    if event_id:
        record["event_id"] = event_id
    if ticket_type_id:
        record["ticket_type_id"] = ticket_type_id
    _insert_payment_row(record)
    return record


def get_payment(payment_id: str) -> dict:
    resp = client.request("GET", "/payments", params={"payment_id": f"eq.{payment_id}"})
    if resp.status_code >= 400 or not resp.json():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")
    return resp.json()[0]
