-- 023: Networking Event — Mumbai — set ticket price to ₹999 (was ₹1499).
--
-- The events row in Supabase is the source of truth and overrides the code
-- default, so this must be run manually in the Supabase SQL editor (same as
-- 001-022) or the live site keeps charging old price.

update public.events
set price_inr = 999
where slug = 'mumbai-pitch';
