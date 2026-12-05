from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse

from app.core.dependencies import get_current_user, require_admin
from app.modules.admin.schemas import ManualPurchaseRequest, ManualPurchaseResponse
from app.modules.admin.service import (
    export_emails_csv,
    export_event_attendees_csv,
    export_registrations_csv,
    get_dashboard,
    get_loyalty_report,
    record_manual_purchase,
)

# EVERY endpoint under /admin is admin-only (admin role from ADMIN_EMAILS env,
# deny-by-default). This covers the loyalty report (discount codes) and all
# PII exports, not just the new manual-purchase route.
router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/dashboard")
def dashboard(user: dict = Depends(get_current_user)):
    return get_dashboard()


@router.get("/loyalty")
def loyalty_report_endpoint(user: dict = Depends(get_current_user)):
    """Entitlements, uses left, holders, redemption history and total discount
    given — reporting data only, no admin UI change."""
    return get_loyalty_report()


@router.get("/export/csv", response_class=PlainTextResponse)
def export_csv(user: dict = Depends(get_current_user), event: str | None = None):
    csv_data = export_registrations_csv(event)
    return PlainTextResponse(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=registrations.csv"},
    )


@router.get("/export/emails.csv", response_class=PlainTextResponse)
def export_emails_csv_endpoint(user: dict = Depends(get_current_user)):
    csv_data = export_emails_csv()
    return PlainTextResponse(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=emails.csv"},
    )


@router.get("/export/event-attendees.csv", response_class=PlainTextResponse)
def export_event_attendees_csv_endpoint(user: dict = Depends(get_current_user), event: str | None = None):
    csv_data = export_event_attendees_csv(event)
    return PlainTextResponse(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=event_attendees.csv"},
    )


@router.post("/manual-purchases", response_model=ManualPurchaseResponse)
def manual_purchase_endpoint(body: ManualPurchaseRequest, user: dict = Depends(get_current_user)):
    """Record an offline (UPI/QR/bank) payment already received: server-side
    price, reserve seats, create the registration and grant loyalty through
    the same engine as the Razorpay flow. Idempotent on payment_reference."""
    return record_manual_purchase(
        user_id=body.user_id,
        event_slug=body.event_slug,
        payment_reference=body.payment_reference,
        quantity=body.quantity,
        ticket_type_id=body.ticket_type_id,
        meet_request=body.meet_request,
    )
