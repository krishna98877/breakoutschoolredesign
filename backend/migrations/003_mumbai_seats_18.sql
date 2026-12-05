-- 003: Mumbai networking event — raise seat inventory from 10 to 18.
--
-- The events/seats rows in Supabase are the source of truth and override the
-- code defaults, so this must be run manually in the Supabase SQL editor
-- (same as 001/002) or the live site keeps serving the old total of 10.

update public.events
set capacity = 18
where slug = 'mumbai-networking';

update public.seats
set total = 18
where event_slug = 'mumbai-networking';
