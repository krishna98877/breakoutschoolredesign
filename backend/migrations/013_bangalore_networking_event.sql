-- 013: Seed the Bangalore networking event — ₹1,000 · 15 seats · Saturday,
-- 15 August 2026 · 5:00 PM. Venue is intentionally left unset (TBD, not yet
-- confirmed) — nothing here writes over it once it's decided since this only
-- fires when the row doesn't already exist.
--
-- The backend auto-creates this row on first request too (see
-- _ensure_event_row in app/modules/events/service.py), but the events/seats
-- rows in Supabase are the source of truth once they exist, so run this
-- manually in the Supabase SQL editor (same as 001-012) to have it ready
-- ahead of the first visit instead of relying on the lazy auto-create.

insert into public.events (slug, name, city, price_inr, capacity, status, attendee_count, created_at)
select 'bangalore-networking', 'Networking Event — Bangalore', 'Bangalore', 1000, 15, 'active', 0, now()
where not exists (select 1 from public.events where slug = 'bangalore-networking');

insert into public.seats (event_slug, total, reserved)
select 'bangalore-networking', 15, 0
where not exists (select 1 from public.seats where event_slug = 'bangalore-networking');
