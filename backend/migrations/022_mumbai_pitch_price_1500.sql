-- 022: Networking Event — Mumbai — set ticket price to ₹1499 (was ₹500/1500).
--
-- The events row in Supabase is the source of truth and overrides the code
-- default, so this must be run manually in the Supabase SQL editor (same as
-- 001-021) or the live site keeps charging old price.

update public.events
set price_inr = 1499
where slug = 'mumbai-pitch';
