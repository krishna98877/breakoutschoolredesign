-- 008: Mumbai networking event — raise seat inventory back from 12 to 15.
--
-- The events/seats rows in Supabase are the source of truth and override the
-- code defaults, so this must be run manually in the Supabase SQL editor
-- (same as 001-007) or the live site keeps serving the old total of 12.
--
-- `reserved` is left untouched — it reflects real Razorpay payments (5 seats
-- booked so far) and must keep counting down from the new total, not reset.

update public.events
set capacity = 15
where slug = 'mumbai-networking';

update public.seats
set total = 15
where event_slug = 'mumbai-networking';
