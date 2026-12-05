-- 048: December 19, 2026 — The Niles, Jogeshwari.
--
-- HOW TO RUN: Supabase Dashboard -> SQL Editor -> paste -> Run after 047.
-- STATUS: STAGED ONLY. Applying it publishes the event and opens checkout.
--
-- Reuses the previous page's 4–6:30 PM schedule and room copy. All 20
-- passes use The Niles price of Rs750; no higher-priced tier is offered.
-- Venue: Persia Darbar, Jogeshwari, Mumbai.

begin;

alter table public.events
  add column if not exists is_featured boolean not null default false;

insert into public.events
  (slug, name, city, price_inr, capacity, status, lifecycle, starts_at, ends_at,
   timezone, venue, description, cover_image_url, registration_opens_at,
   registration_closes_at, sort_order, attendee_count, is_featured)
select
  'dec-18-the-unlisted',
  'The Niles — Jogeshwari',
  'Mumbai',
  750,
  20,
  'active',
  'published',
  timestamptz '2026-12-19 16:00+05:30',
  timestamptz '2026-12-19 18:30+05:30',
  'Asia/Kolkata',
  'Persia Darbar',
  'A curated two-hour Jogeshwari room for founders, operators and investors.',
  '',
  null::timestamptz,
  null::timestamptz,
  1,
  0,
  true
where not exists (
  select 1 from public.events where slug = 'dec-18-the-unlisted'
);

update public.events
set is_featured = true,
    name = 'The Niles — Jogeshwari',
    venue = 'Persia Darbar',
    description = 'A curated two-hour Jogeshwari room for founders, operators and investors.',
    starts_at = timestamptz '2026-12-19 16:00+05:30',
    ends_at = timestamptz '2026-12-19 18:30+05:30'
where slug = 'dec-18-the-unlisted';

insert into public.event_ticket_types
  (event_id, slug, name, description, price_inr, capacity, status, is_default,
   sort_order, legacy_event_id)
select
  e.id,
  tier.slug,
  tier.name,
  tier.description,
  tier.price_inr,
  tier.capacity,
  'active',
  tier.is_default,
  tier.sort_order,
  null::uuid
from public.events e
cross join (values
  ('unlisted', 'The Niles', 'Full entry to the curated Persia Darbar, Jogeshwari networking room.', 750, 20, true, 1)
) as tier(slug, name, description, price_inr, capacity, is_default, sort_order)
where e.slug = 'dec-18-the-unlisted'
  and not exists (
    select 1
    from public.event_ticket_types existing
    where existing.event_id = e.id and existing.slug = tier.slug
  );

commit;
