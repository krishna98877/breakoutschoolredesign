-- 017: Pitch Night — Mumbai — correct seats.total to 50 (was 150).
--
-- Root cause (fixed alongside this in events/router.py): the seats row for
-- a brand-new event used to get created concurrently with the event lookup,
-- before its real capacity (50) was known, so it silently fell back to the
-- global default (settings.total_seats = 150) instead. Only affects an
-- event's very first request ever — once the row exists it's the source of
-- truth from then on, which is why this needs a one-time manual correction.
--
-- Guarded by `and total = 150` so this never overwrites a row that was
-- already corrected, or one whose 150 is coincidentally the real total for
-- some other reason. `reserved` is left untouched — it reflects real
-- Razorpay payments.
--
-- The events/seats rows in Supabase are the source of truth and override
-- the code default, so this must be run manually in the Supabase SQL editor
-- (same as 001-016) — this file alone doesn't touch the live database.

update public.seats
set total = 50
where event_slug = 'mumbai-pitch'
  and total = 150;
