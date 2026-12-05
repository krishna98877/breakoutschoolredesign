from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    supabase_url: str = "https://zasmwfmopuirefcatpmw.supabase.co"
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""

    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""

    resend_api_key: str = ""
    # thebreakoutschool.com is verified on Resend — mails send from there;
    # replies go to the official Breakout School inbox.
    email_from: str = "Breakout School <hello@thebreakoutschool.com>"
    email_reply_to: str = "thebreakoutschool@gmail.com"

    # Real value must come from the JWT_SECRET env var — never hardcode it here
    jwt_secret: str = "set-JWT_SECRET-env-var"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 1440

    # Comma-separated emails allowed to use /admin/* (require_admin).
    # SECURE BY DEFAULT: empty = every /admin endpoint returns 403, so an
    # unconfigured deploy never exposes loyalty codes or customer exports to
    # ordinary signed-in users. Set ADMIN_EMAILS in the production env.
    admin_emails: str = ""

    app_name: str = "Breakout School API"
    total_seats: int = 150
    ticket_amount_inr: int = 1
    # mumbai-networking is deactivated (see migrations/015) but _seed_events()
    # still builds its dict entry unconditionally on every call, so these two
    # fields must exist regardless — their absence was crashing every
    # /events and /events/{slug} request with AttributeError.
    mumbai_total_seats: int = 15
    mumbai_ticket_amount_inr: int = 1000
    bangalore_total_seats: int = 15
    bangalore_ticket_amount_inr: int = 1000
    mumbai_pitch_total_seats: int = 8
    mumbai_pitch_ticket_amount_inr: int = 999
    # iit-delhi was permanently removed (migration 030). Its settings and its
    # seed entry are gone on purpose — nothing may recreate that event.
    # 11 Oct Bandra evening runs one room across two passes — 14 networking +
    # 6 private group = 20 seats total.
    bandra_networking_total_seats: int = 14
    bandra_networking_ticket_amount_inr: int = 750
    bandra_private_total_seats: int = 6
    bandra_private_ticket_amount_inr: int = 999
    # Startup seeding is OPT-IN: a GET must never create an event row, and
    # production must never receive an unrequested write from a deploy.
    seed_events_on_startup: bool = False
    cors_origins: str = "http://localhost:5173,http://localhost:8080"

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "case_sensitive": False, "extra": "ignore"}


settings = Settings()
