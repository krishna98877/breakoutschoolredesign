-- 004: Mumbai networking event — set ticket price to ₹1 for testing.
-- Run this in the Supabase SQL editor.

update public.events
set price_inr = 1
where slug = 'mumbai-networking';
