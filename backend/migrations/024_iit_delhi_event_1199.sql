-- 024: IIT Delhi — Networking + Investors Pitch — ₹1199
-- Source of truth is the events row, so seed it here. Run in Supabase SQL Editor.

insert into public.events (slug, name, city, price_inr, capacity, status, attendee_count, created_at)
select 'iit-delhi', 'IIT Delhi — Networking + Investors Pitch', 'Delhi', 1199, 50, 'active', 0, now()
where not exists (select 1 from public.events where slug = 'iit-delhi');

update public.events
set price_inr = 1199,
    capacity = 50,
    status = 'active',
    city = 'Delhi',
    name = 'IIT Delhi — Networking + Investors Pitch'
where slug = 'iit-delhi';

insert into public.seats (event_slug, total, reserved)
select 'iit-delhi', 50, 0
where not exists (select 1 from public.seats where event_slug = 'iit-delhi');

update public.seats set total = 50 where event_slug = 'iit-delhi';
