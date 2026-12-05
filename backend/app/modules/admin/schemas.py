from pydantic import BaseModel, Field


class ManualPurchaseRequest(BaseModel):
    """Record an OFFLINE payment (UPI / QR / bank transfer already received).

    The client never sends an amount: the server prices the tier, exactly
    like create-order. `payment_reference` is the ops-supplied unique id
    (UPI UTR, bank ref, ...); repeating it is idempotent, never a second sale.
    """
    user_id: str
    event_slug: str
    payment_reference: str = Field(min_length=3, max_length=64)
    quantity: int = 1
    ticket_type_id: str | None = None
    # Optional answer to "Who would you like to meet?", taken by the operator
    # with the payment details. Stored on the registration (admin eyes only).
    meet_request: str | None = Field(default=None, max_length=500)


class ManualPurchaseResponse(BaseModel):
    already_processed: bool = False
    payment_id: str
    order_id: str
    registration_id: str = ""
    event_slug: str
    quantity: int
    original_amount_paise: int
    final_amount_paise: int
    # True only when the engine granted (full-price 999 Private Group, qty 1).
    loyalty_granted: bool = False
