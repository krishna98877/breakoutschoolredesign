from pydantic import BaseModel


class CreateOrderRequest(BaseModel):
    notes: dict = {}
    # Optional on the wire so older clients keep working — the service rejects
    # a missing value with 400. There is no default event anywhere in this API.
    event_slug: str | None = None
    referral_code: str | None = None
    ticket_type_id: str | None = None
    ticket_type_slug: str | None = None
    # Loyalty coupon tri-state (server validates the code, never the client):
    #   None / absent -> auto-apply the account's active entitlement
    #   ""            -> customer declined the discount (full price)
    #   "BS-10OFF-.." -> strict: validate against THIS user or fail with 400
    loyalty_coupon_code: str | None = None


class CreateOrderResponse(BaseModel):
    order_id: str
    amount: int
    currency: str
    key_id: str = ""
    event_slug: str
    ticket_type_id: str | None = None
    ticket_slug: str | None = None
    # Loyalty discount, as calculated by the backend. `amount` above is
    # already final_amount_paise — the client only renders these numbers.
    original_amount_paise: int = 0
    discount_type: str | None = None
    discount_percent: int | None = None
    discount_amount_paise: int = 0
    final_amount_paise: int = 0
    loyalty_applied: bool = False
    remaining_uses: int | None = None


class VerifyPaymentRequest(BaseModel):
    order_id: str
    payment_id: str
    signature: str
    # Fallback only — the order notes captured at creation are authoritative.
    event_slug: str | None = None
    # Optional answer to "Who would you like to meet?" Stored on the
    # registration row (admin eyes only). Never sent to Razorpay — it travels
    # in this server-to-server call, not in order notes. Max 500 chars,
    # server-sanitized; longer input is truncated, never rejected.
    meet_request: str | None = None


class VerifyPaymentResponse(BaseModel):
    verified: bool
    order_id: str
    payment_id: str
    quantity: int = 1
    event_slug: str = ""
    ticket_type_id: str | None = None
    already_processed: bool = False
    amount_inr: int = 0
    # What order creation said would be charged, and what was actually spent.
    original_amount_paise: int = 0
    discount_paise: int = 0
    final_amount_paise: int = 0
    loyalty_applied: bool = False
    loyalty_consumed: bool = False
    # True when THIS purchase earned a new 10% x 3 benefit (the engine decides:
    # full-price 99900 Private Group, qty 1, no live benefit already). Display
    # only — the router already ran grant_for_purchase before responding.
    loyalty_granted: bool = False
    remaining_uses: int | None = None
    reject_reason: str | None = None


class PaymentResponse(BaseModel):
    id: str
    order_id: str
    payment_id: str
    amount: int
    status: str
    user_id: str
    created_at: str
