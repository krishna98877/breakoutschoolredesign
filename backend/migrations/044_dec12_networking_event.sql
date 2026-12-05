-- 044: December 12, 2026 Mumbai networking event at Rs750.
--
-- HOW TO RUN: Supabase Dashboard -> SQL Editor -> paste -> Run after 043.
-- STATUS: STAGED ONLY. NOT EXECUTED ON PRODUCTION. Requires explicit approval.
--
-- The event is published immediately when this migration is run:
-- Saturday, December 12, 2026, 4:30 PM - 6:30 PM IST.
-- The event uses the same Mumbai venue wording and 30-seat capacity as the
-- current networking launch. The exact venue is shared with confirmed attendees.
--
-- Idempotency: the event and tier are inserted only when their slug is absent.
-- Existing rows are never updated or repriced by this migration.

begin;

insert into public.events
  (slug, name, city, price_inr, capacity, status, lifecycle,
   starts_at, ends_at, timezone, venue, description, cover_image_url,
   registration_opens_at, registration_closes_at, sort_order, attendee_count)
select
  'dec-12-networking',
  'December Networking - Mumbai',
  'Mumbai',
  750,
  30,
  'active',
  'published',
  timestamptz '2026-12-12 16:30+05:30',
  timestamptz '2026-12-12 18:30+05:30',
  'Asia/Kolkata',
  'Mumbai - exact venue shared with confirmed attendees',
  'A focused evening for founders, operators and investors in Mumbai. Curated introductions and open networking.',
  '',
  null::timestamptz,
  null::timestamptz,
  2,
  0
where not exists (
  select 1 from public.events where slug = 'dec-12-networking'
);

insert into public.event_ticket_types
  (event_id, slug, name, description, price_inr, capacity, status,
   is_default, sort_order, legacy_event_id)
select
  e.id,
  'unlisted',
  'The Unlisted',
  'Standard pass - curated room and open networking.',
  750,
  30,
  'active',
  true,
  1,
  null::uuid
from public.events e
where e.slug = 'dec-12-networking'
  and not exists (
    select 1
    from public.event_ticket_types tt
    where tt.event_id = e.id
      and tt.slug = 'unlisted'
  );

commit;
