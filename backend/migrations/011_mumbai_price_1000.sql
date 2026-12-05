-- 011: Mumbai networking event — drop early bird, flat price ₹1,000 (was ₹750).
--
-- The events row in Supabase is the source of truth and overrides the code
-- default, so this must be run manually in the Supabase SQL editor (same as
-- 001-010) or the live site keeps charging ₹750.

update public.events
set price_inr = 1000
where slug = 'mumbai-networking';
