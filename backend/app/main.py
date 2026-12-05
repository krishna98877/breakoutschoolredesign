from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.core.config import settings
from app.modules.admin.router import router as admin_router
from app.modules.auth.router import router as auth_router
from app.modules.events.router import router as events_router
from app.modules.events.service import seed_missing_events
from app.modules.loyalty.router import router as loyalty_router
from app.modules.payments.router import router as payments_router
from app.modules.registrations.router import router as registrations_router
from app.modules.seats.router import router as seats_router

app = FastAPI(title=settings.app_name, version="1.0.0")

# OPT-IN (SEED_EVENTS_ON_STARTUP=1). Off by default on purpose: request
# handlers never create event rows, and a deploy must never cause an
# unrequested production write. If a seeded slug is missing from the database
# this logs it instead of silently re-inserting it.
if settings.seed_events_on_startup:
    try:
        created = seed_missing_events()
        if created:
            print(f"[startup] seeded missing event rows: {created}")
    except Exception as exc:  # pragma: no cover - startup only
        print(f"[startup] event seed skipped: {exc}")

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(GZipMiddleware, minimum_size=500)
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(events_router)
app.include_router(payments_router)
app.include_router(loyalty_router)
app.include_router(seats_router)
app.include_router(registrations_router)
app.include_router(admin_router)


@app.get("/")
def root():
    return {"app": settings.app_name, "version": "1.0.0", "status": "running"}


@app.get("/health")
def health():
    return {"status": "ok"}
