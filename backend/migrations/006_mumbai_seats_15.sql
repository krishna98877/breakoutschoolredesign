-- 006: Mumbai networking event — lower seat inventory from 18 to 15.
--
-- The events/seats rows in Supabase are the source of truth and override the
-- code defaults, so this must be run manually in the Supabase SQL editor
-- (same as 001-005) or the live site keeps serving the old total of 18.
--
-- reserved is reset to 0 because the only Mumbai reservations so far came from
-- the Rs.1 live-payment test (migrations 004/005); the counter starts at
-- exactly 15. Ticket price stays Rs.1000 — this migration does not touch it.

update public.events
set capacity = 15
where slug = 'mumbai-networking';

update public.seats
set total = 15,
    reserved = 0
where event_slug = 'mumbai-networking';
