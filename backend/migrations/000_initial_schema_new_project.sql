-- ============================================================================
-- Initial schema — for a brand-new, empty Supabase project only
--
-- HOW TO RUN: Supabase Dashboard (new project) → SQL Editor → paste this
-- file → Run. Safe to run more than once (every statement is idempotent).
--
-- Every table here is read/written by backend/app/modules/**/service.py —
-- cross-checked directly against the code, not guessed. On purpose this does
-- NOT add any foreign key to `profiles` (the Supabase auth-scaffold table):
-- that exact FK pattern on registrations.user_id / payments.user_id is what
-- silently rejected every insert on the old project until
-- 001_multi_event_schema.sql dropped it (see that file's header comment).
-- `events(id)` FKs are kept — the app always resolves the event row first,
-- so those never hit the same failure mode.
--
-- The app auto-creates its own event/seat rows on first request from the
-- seed defaults in app/modules/events/service.py (_ensure_event_row /
-- get_seat_summary) — no manual data seeding needed here, just the tables.
-- ============================================================================

create extension if not exists pgcrypto;

-- events — event catalog; source of truth for city/price/capacity/status
create table if not exists public.events (
  id uuid primary key default gen_random_uuid(),
  slug text not null,
  name text not null default '',
  city text,
  price_inr integer,
  capacity integer,
  status text not null default 'active',
  attendee_count integer not null default 0,
  created_at timestamptz not null default now()
);
create unique index if not exists events_slug_key on public.events (slug);

-- seats — one inventory row per event, matched by slug (not event_id)
create table if not exists public.seats (
  id uuid primary key default gen_random_uuid(),
  event_slug text,
  total integer not null default 0,
  reserved integer not null default 0
);
create unique index if not exists seats_event_slug_key on public.seats (event_slug);

-- users — app-side profile row; id matches the Supabase Auth user id, but is
-- NOT a foreign key to auth.users (signup writes this row right after the
-- admin-created auth user, and must never be blocked by ordering/timing)
create table if not exists public.users (
  id uuid primary key,
  email text,
  full_name text,
  phone text,
  created_at timestamptz not null default now()
);

-- login_events — one row per successful login (admin dashboard email export)
create table if not exists public.login_events (
  id uuid primary key default gen_random_uuid(),
  user_id uuid,
  email text,
  created_at timestamptz not null default now()
);

-- registrations — one row per confirmed seat
create table if not exists public.registrations (
  id uuid primary key default gen_random_uuid(),
  user_id uuid,
  event_id uuid references public.events(id),
  payment_id text,
  order_id text,
  seat_number integer,
  status text not null default 'confirmed',
  email text,
  full_name text,
  phone text,
  created_at timestamptz not null default now()
);

-- payments — one row per Razorpay payment verification (amount in paise)
create table if not exists public.payments (
  id uuid primary key default gen_random_uuid(),
  user_id uuid,
  event_id uuid references public.events(id),
  order_id text,
  payment_id text,
  amount integer,
  status text,
  created_at timestamptz not null default now()
);

-- event_attendees — denormalized attendee record: admin CSV export +
-- confirmation-email idempotency (checked by payment_id before sending)
create table if not exists public.event_attendees (
  id uuid primary key default gen_random_uuid(),
  event_id uuid references public.events(id),
  user_id uuid,
  email text,
  full_name text,
  phone text,
  seat_number integer,
  payment_id text,
  order_id text,
  created_at timestamptz not null default now()
);

-- Lock down direct table access for anon/authenticated roles — the backend
-- only ever talks to Supabase with the service_role key, which bypasses RLS
-- regardless, so this has zero effect on the app. It just means the anon key
-- alone (public-ish by nature) can't read or write these tables directly.
alter table public.events enable row level security;
alter table public.seats enable row level security;
alter table public.users enable row level security;
alter table public.login_events enable row level security;
alter table public.registrations enable row level security;
alter table public.payments enable row level security;
alter table public.event_attendees enable row level security;
