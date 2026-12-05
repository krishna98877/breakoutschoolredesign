from pydantic import BaseModel


class RegistrationResponse(BaseModel):
    id: str
    user_id: str
    payment_id: str
    order_id: str
    seat_number: int
    status: str
    created_at: str
