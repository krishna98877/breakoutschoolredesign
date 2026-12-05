-- 005: Mumbai networking event — restore real ticket price ₹1,000 after the ₹1 live-payment test (004).
-- DB was confirmed at 1000 on 19 Jul 2026 (004 was never run there), so this is
-- only needed if 004 gets applied later. Safe to run any time.

update public.events
set price_inr = 1000
where slug = 'mumbai-networking';
