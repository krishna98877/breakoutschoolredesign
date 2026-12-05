-- 009: Mumbai networking event — confirm seat inventory is 15.
--
-- The events/seats rows in Supabase are the source of truth and override the
-- code defaults, so this must be run manually in the Supabase SQL editor
-- (same as 001-008) or the live site keeps serving whatever total is
-- currently live. Safe to run even if 008 already set this to 15 — it's a
-- no-op in that case.
--
-- `reserved` is left untouched — it reflects real Razorpay payments and must
-- keep counting down from the total, not reset.

update public.events
set capacity = 15
where slug = 'mumbai-networking';

update public.seats
set total = 15
where event_slug = 'mumbai-networking';
