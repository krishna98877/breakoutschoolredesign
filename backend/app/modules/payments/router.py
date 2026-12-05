from fastapi import APIRouter, Depends, HTTPException, status

from app.core.dependencies import get_current_user
from app.modules.loyalty import service as loyalty
from app.modules.payments.schemas import CreateOrderRequest, VerifyPaymentRequest, VerifyPaymentResponse
from app.modules.payments.service import (
    create_order,
    get_payment,
    link_payment_registration,
    verify_payment,
)
from app.modules.registrations.service import create_registration
from app.modules.seats.service import reserve_seats

router = APIRouter(prefix="/payments", tags=["payments"])


@router.post("/create-order")
def create_order_endpoint(body: CreateOrderRequest, user: dict = Depends(get_current_user)):
    # event_slug is optional on the wire for backward compatibility, but this
    # API has NO default event: omitting it is an explicit 400, never a silent
    # charge against some other event.
    return create_order(
        user["sub"],
        body.event_slug,
        body.notes,
        body.referral_code,
        body.ticket_type_id,
        body.loyalty_coupon_code,
        body.ticket_type_slug,
    )


@router.post("/verify", response_model=VerifyPaymentResponse)
def verify_payment_endpoint(body: VerifyPaymentRequest, user: dict = Depends(get_current_user)):
    if not body.order_id or not body.payment_id or not body.signature:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing fields")

    result = verify_payment(body.order_id, body.payment_id, body.signature, user["sub"], body.event_slug)

    if result["verified"] and not result.get("already_processed"):
        event_slug = result.get("event_slug") or body.event_slug or ""
        reserve_seats(result["quantity"], event_slug)
        registration = create_registration(
            user["sub"], body.payment_id, body.order_id, result["quantity"], event_slug,
            amount_inr=result.get("amount_inr"),
            ticket_type_id=result.get("ticket_type_id"),
            meet_request=body.meet_request,
        )
        # Hard payment <-> registration link (migration 033), best-effort.
        if registration.get("id"):
            link_payment_registration(body.payment_id, registration["id"])

        # ── Loyalty: consume ONE use, only now, only once ───────────────────
        # Never at page load, never on create-order, never on a failed payment.
        # Idempotency key = registration_id, so a retried verify (or a
        # concurrent double-click) cannot spend the same use twice.
        info = result.get("loyalty") or {}
        if info.get("applied") and info.get("entitlement_id"):
            consumption = loyalty.redeem_for_registration(
                user_id=user["sub"],
                entitlement_id=info.get("entitlement_id"),
                event_id=registration.get("event_id"),
                registration_id=registration.get("id"),
                discount_amount_paise=int(info.get("discount_paise") or 0),
            )
            result["loyalty_consumed"] = bool(consumption.get("consumed"))
            if consumption.get("remaining_uses") is not None:
                result["remaining_uses"] = consumption.get("remaining_uses")
            else:
                result["remaining_uses"] = None

        # ── Grant: a completed full-price Rs750 Private Group buy earns 10% x3
        # (idempotent per payment, never while an active benefit exists).
        granted = loyalty.grant_for_purchase(
            user_id=user["sub"],
            payment_id=body.payment_id,
            registration_id=registration.get("id"),
            event_slug=event_slug,
            ticket_slug=result.get("ticket_slug"),
            charged_paise=int(result.get("final_amount_paise") or 0),
        )
        result["loyalty_granted"] = bool(granted)

    return result


@router.get("/{payment_id}")
def get_payment_endpoint(payment_id: str, user: dict = Depends(get_current_user)):
    return get_payment(payment_id)
