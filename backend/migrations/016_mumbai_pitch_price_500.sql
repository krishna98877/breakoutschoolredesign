-- 016: Pitch Night — Mumbai — set ticket price to ₹500 (was ₹750).
--
-- The events row in Supabase is the source of truth and overrides the code
-- default, so this must be run manually in the Supabase SQL editor (same as
-- 001-015) or the live site keeps charging ₹750.

update public.events
set price_inr = 500
where slug = 'mumbai-pitch';
