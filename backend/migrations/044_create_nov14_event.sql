-- 044: create a separate Mumbai networking event for November 14, 2026.
-- The existing October event slug is retained for historical integrity.

begin;

insert into public.events
  (slug, name, city, price_inr, capacity, status, lifecycle,
   starts_at, ends_at, timezone, venue, description, cover_image_url,
   registration_opens_at, registration_closes_at, sort_order, attendee_count)
select
  'nov-14-networking',
  'November Networking — Mumbai',
  'Mumbai',
  999,
  10,
  'active',
  'published',
  timestamptz '2026-11-14 17:00+05:30',
  timestamptz '2026-11-14 19:00+05:30',
  'Asia/Kolkata',
  'Mumbai — exact venue shared with confirmed attendees',
  'A focused evening for founders, operators and investors in Mumbai. Curated introductions, open networking and a private group circle.',
  '',
  null::timestamptz,
  null::timestamptz,
  2,
  0
where not exists (select 1 from public.events where slug = 'nov-14-networking');

insert into public.event_ticket_types
  (event_id, slug, name, description, price_inr, capacity, status, is_default, sort_order)
select e.id, t.slug, t.name, t.description, t.price_inr, t.capacity,
       'active', t.is_default, t.sort_order
from public.events e
join (values
  ('unlisted', 'The Unlisted', 'Standard pass — curated room, open networking.', 999, 8, true, 1),
  ('private-group', 'Private Network Group', 'Private circle access, Founders Feature on the Breakout School website, plus 15% off your next 3 events for 45 days.', 1999, 2, false, 2)
) as t(slug, name, description, price_inr, capacity, is_default, sort_order) on true
left join public.event_ticket_types tt
  on tt.event_id = e.id and tt.slug = t.slug
where e.slug = 'nov-14-networking'
  and tt.id is null;

insert into public.seats (event_slug, total, reserved)
select 'nov-14-networking', 10, 0
where not exists (
  select 1 from public.seats where event_slug = 'nov-14-networking'
);

commit;
