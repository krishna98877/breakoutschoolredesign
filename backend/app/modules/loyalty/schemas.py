from pydantic import BaseModel


class DiscountPreviewRequest(BaseModel):
    event_slug: str
    ticket_type_id: str | None = None
    # Optional user-supplied loyalty code (e.g. BS-10OFF-A7K9; older
    # BS-5OFF- codes validate identically). Read-only:
    # previewing/validating it never consumes a use.
    coupon_code: str | None = None


class DiscountPreviewResponse(BaseModel):
    eligible: bool = False
    coupon_applied: bool = False
    loyalty_applied: bool
    original_amount_paise: int
    discount_type: str | None = None
    discount_percent: int | None = None
    discount_amount_paise: int
    final_amount_paise: int
    remaining_uses: int | None = None
    reason: str = ""


class LoyaltyBenefitResponse(BaseModel):
    has_entitlement: bool
    eligible: bool
    status: str
    discount_type: str | None = None
    discount_percent: int | None = None
    total_uses: int | None = None
    remaining_uses: int | None = None
    uses_remaining: str = ""
    # This account's own code. Null when there is no benefit, when it is
    # exhausted/expired, or before migration 035 has run.
    coupon_code: str | None = None
    label: str = ""
    message: str = ""
