from fastapi import APIRouter, Depends, HTTPException, status

from app.core.dependencies import get_current_user
from app.modules.loyalty.schemas import (
    DiscountPreviewRequest,
    DiscountPreviewResponse,
    LoyaltyBenefitResponse,
)
from app.modules.loyalty.service import benefit_summary, calculate_discount

router = APIRouter(prefix="/loyalty", tags=["loyalty"])


@router.get("/benefit", response_model=LoyaltyBenefitResponse)
def loyalty_benefit(user: dict = Depends(get_current_user)):
    """What the signed-in user's benefit looks like right now.

    Display only: the checkout and the profile render these numbers, they never
    submit them. Every price the backend charges is recalculated server-side.
    """
    return benefit_summary(user["sub"])


@router.post("/preview", response_model=DiscountPreviewResponse)
def loyalty_preview(body: DiscountPreviewRequest, user: dict = Depends(get_current_user)):
    """Server-calculated discount for one event + tier, without creating an
    order. Read-only: it never consumes a use and never writes a row — that
    includes validating an optional coupon_code.

    coupon_code tri-state: None = auto entitlement, "" = declined, "CODE" =
    validate CODE against this user's entitlement (strict)."""
    if not body.event_slug:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="event_slug is required")
    result = calculate_discount(
        user["sub"],
        body.event_slug,
        body.ticket_type_id,
        coupon_code=body.coupon_code,
    )
    if result.get("reason") == "event_not_found":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    return result
