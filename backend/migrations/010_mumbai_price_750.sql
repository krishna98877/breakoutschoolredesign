-- 010: Mumbai networking event — early bird price ₹750 (was ₹1,000).
--
-- The events row in Supabase is the source of truth and overrides the code
-- default, so this must be run manually in the Supabase SQL editor (same as
-- 001-009) or the live site keeps charging ₹1,000.

update public.events
set price_inr = 750
where slug = 'mumbai-networking';
