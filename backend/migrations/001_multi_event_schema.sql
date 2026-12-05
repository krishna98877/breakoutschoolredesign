-- ============================================================================
-- Multi-event schema migration — Breakout School
--
-- HOW TO RUN: Supabase Dashboard → SQL Editor → paste this file → Run.
-- Safe to run more than once (every statement is idempotent).
--
-- What this does:
--   1. Repairs schema drift: the live `registrations` table is missing
--      payment_id/order_id/status and `payments` is missing order_id/payment_id,
--      so those inserts have been silently failing. This fixes that.
--   2. Drops the broken foreign keys on registrations.user_id / payments.user_id
--      that point at the EMPTY leftover `profiles` table — these have been
--      rejecting every registration and payment insert since launch. This is
--      why the payments table stayed empty even for successful payments.
--   3. Turns `events` into a real catalog (city, price_inr, capacity, status)
--      so new cities (Bangalore, Pune, ...) are just new rows.
--   4. Links every registration and payment to an event via event_id, and
--      rebuilds the registrations that were lost to the FK bug from the
--      attendee records that did save.
--   5. Makes seat inventory per-event (one `seats` row per event), removing a
--      stray duplicate seats row first.
--   6. Seeds the Mumbai networking event: ₹1,000 · 10 seats · 6 PM · selection
--      required. Existing Delhi (after-hours) data is backfilled, not changed.
--   7. Adds a phone column to users/registrations/event_attendees so attendee
--      phone numbers are saved from signup onwards.
-- ============================================================================

-- 1. events → event catalog
alter table public.events add column if not exists city text;
alter table public.events add column if not exists price_inr integer;
alter table public.events add column if not exists capacity integer;
alter table public.events add column if not exists status text not null default 'active';
create unique index if not exists events_slug_key on public.events (slug);

-- Backfill the existing Delhi event (only fills blanks, never overwrites)
update public.events
set city     = coalesce(city, 'Delhi'),
    price_inr = coalesce(price_inr, 1999),
    capacity = coalesce(capacity, 150),
    status   = coalesce(status, 'active')
where slug = 'after-hours';

-- Seed the new Mumbai networking event (10 seats · 6:00 PM · ₹1,000)
insert into public.events (slug, name, city, price_inr, capacity, status, attendee_count, created_at)
select 'mumbai-networking', 'Networking Event — Mumbai', 'Mumbai', 1000, 10, 'active', 0, now()
where not exists (select 1 from public.events where slug = 'mumbai-networking');

-- If the backend already auto-created the Mumbai row before this migration ran,
-- fill its blanks and retire the old auto-created name
update public.events
set name     = case when name = 'Breakout Networking Night — Mumbai' then 'Networking Event — Mumbai' else name end,
    city     = coalesce(city, 'Mumbai'),
    price_inr = coalesce(price_inr, 1000),
    capacity = coalesce(capacity, 10),
    status   = coalesce(status, 'active')
where slug = 'mumbai-networking';

-- 2. registrations → remove the scaffold-era blockers, fix drift, link to events
-- TWO things rejected every registration insert since launch:
--   (a) the user_id FK pointing at the empty leftover `profiles` table
--   (b) NOT NULL on scaffold columns the app never writes
--      (razorpay_order_id, razorpay_payment_id, amount, payment_status)
-- A registration for a paid seat must never be blocked by either.
alter table public.registrations drop constraint if exists registrations_user_id_fkey;
alter table public.registrations alter column razorpay_order_id drop not null;
alter table public.registrations alter column razorpay_payment_id drop not null;
alter table public.registrations alter column amount drop not null;
alter table public.registrations alter column payment_status drop not null;

-- The scaffold also left CHECK constraints on legacy columns (e.g.
-- registrations_payment_status_check rejects the values the app writes).
-- Drop ALL check constraints on registrations and payments — the app enforces
-- its own values and no code relies on these checks.
do $$
declare c record;
begin
  for c in
    select conname, conrelid::regclass::text as tbl
    from pg_constraint
    where contype = 'c'
      and conrelid in ('public.registrations'::regclass, 'public.payments'::regclass)
  loop
    execute format('alter table %s drop constraint %I', c.tbl, c.conname);
  end loop;
end $$;

-- The scaffold also left CHECK constraints on legacy columns (e.g.
-- registrations_payment_status_check rejects the values the app writes).
-- Drop ALL check constraints on registrations and payments — the app enforces
-- its own values and no code relies on these checks.
do $$
declare c record;
begin
  for c in
    select conname, conrelid::regclass::text as tbl
    from pg_constraint
    where contype = 'c'
      and conrelid in ('public.registrations'::regclass, 'public.payments'::regclass)
  loop
    execute format('alter table %s drop constraint %I', c.tbl, c.conname);
  end loop;
end $$;

alter table public.registrations add column if not exists payment_id text;
alter table public.registrations add column if not exists order_id text;
alter table public.registrations add column if not exists status text not null default 'confirmed';
alter table public.registrations add column if not exists event_id uuid references public.events(id);
alter table public.registrations add column if not exists email text;
alter table public.registrations add column if not exists full_name text;
alter table public.registrations add column if not exists phone text;

-- Any pre-existing registrations belong to the Delhi event
update public.registrations
set event_id = (select id from public.events where slug = 'after-hours')
where event_id is null;

-- Rebuild the registrations lost to the profiles FK bug from the attendee
-- records that did save (e.g. the existing paid Delhi attendee). The legacy
-- razorpay_*/amount/payment_status columns are filled too so the row is complete.
insert into public.registrations
  (user_id, event_id, seat_number, payment_id, order_id, razorpay_order_id, razorpay_payment_id,
   amount, payment_status, status, email, full_name, event_name, created_at)
select a.user_id, a.event_id, a.seat_number, a.payment_id, a.order_id, a.order_id, a.payment_id,
       coalesce(e.price_inr, 1999), 'completed', 'confirmed', a.email, a.full_name,
       coalesce(e.name, 'Breakout School'), a.created_at
from public.event_attendees a
left join public.events e on e.id = a.event_id
where a.payment_id is not null
  and not exists (select 1 from public.registrations r where r.payment_id = a.payment_id);

-- 3. payments → drop the broken profiles FK, fix drift, link to events
alter table public.payments drop constraint if exists payments_user_id_fkey;

alter table public.payments add column if not exists order_id text;
alter table public.payments add column if not exists payment_id text;
alter table public.payments add column if not exists event_id uuid references public.events(id);

update public.payments
set event_id = (select id from public.events where slug = 'after-hours')
where event_id is null;

-- 4. seats → one inventory row per event
alter table public.seats add column if not exists event_slug text;
update public.seats set event_slug = 'after-hours' where event_slug is null;

-- A get-or-create race left a stray duplicate seats row; keep the row with the
-- highest reserved count per event (the real one) and delete the rest
delete from public.seats a
using public.seats b
where coalesce(a.event_slug, '') = coalesce(b.event_slug, '')
  and (a.reserved < b.reserved
       or (a.reserved = b.reserved and a.id > b.id));

create unique index if not exists seats_event_slug_key on public.seats (event_slug);

insert into public.seats (event_slug, total, reserved)
select 'mumbai-networking', 10, 0
where not exists (select 1 from public.seats where event_slug = 'mumbai-networking');

-- 5. phone numbers — collected at signup, copied onto every registration
alter table public.users add column if not exists phone text;
alter table public.event_attendees add column if not exists phone text;
