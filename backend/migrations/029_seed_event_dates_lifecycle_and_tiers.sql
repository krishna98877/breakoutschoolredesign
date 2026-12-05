-- 029: Classify existing events (lifecycle + dates) and seed ticket tiers.
--
-- HOW TO RUN: Supabase Dashboard -> SQL Editor -> paste -> Run (after 027+028).
-- STATUS: STAGED ONLY. NOT EXECUTED ON PRODUCTION. Requires explicit approval.
--
-- This is the FIRST script in the series that writes to existing rows, and it
-- only writes into columns added by 027 (lifecycle, starts_at, ends_at,
-- venue, description, faq, sort_order). It never touches:
--   name, price_inr, capacity, status, attendee_count, created_at,
--   nor ANY row in payments / registrations / event_attendees / users.
--
-- Idempotency rule: every UPDATE is guarded by `lifecycle = 'draft' and
-- starts_at is null`, i.e. it only fills columns this script has never filled.
-- Re-running is a no-op and can never clobber a later operator edit.
--
-- iit-delhi is deliberately skipped here: 030_remove_iit_delhi.sql deletes it.
--
-- Reversible by: rollback/029_seed_event_dates_lifecycle_and_tiers.sql
-- (restores the guarded columns to NULL/'draft', drops seeded tiers+aliases;
--  it does NOT need to touch any historical table because none were written.)

-- ─── 1. Historical events → completed (past, keep forever) ──────────────────
update public.events set
  lifecycle = 'completed',
  starts_at = timestamptz '2026-08-16 17:00+05:30',
  ends_at   = timestamptz '2026-08-16 20:00+05:30',
  venue     = 'IIT Delhi · Hauz Khas, New Delhi 110016',
  description = 'After Hours — IIT Delhi. Archived event; registration closed.',
  sort_order  = 40
where slug = 'after-hours' and lifecycle = 'draft' and starts_at is null;

update public.events set
  lifecycle = 'completed',
  starts_at = timestamptz '2026-08-15 17:00+05:30',
  ends_at   = timestamptz '2026-08-15 20:00+05:30',
  venue     = 'Bangalore',
  description = 'Networking Event — Bangalore. Archived event; registration closed.',
  sort_order  = 30
where slug = 'bangalore-networking' and lifecycle = 'draft' and starts_at is null;

update public.events set
  lifecycle = 'completed',
  starts_at = timestamptz '2026-08-29 17:00+05:30',
  ends_at   = timestamptz '2026-08-29 20:00+05:30',
  venue     = 'Aromas Café & Bistro, Linking Rd, Bandra West, Mumbai',
  description = 'Networking Event — Mumbai. Archived event; registration closed.',
  sort_order  = 20
where slug = 'mumbai-networking' and lifecycle = 'draft' and starts_at is null;

update public.events set
  lifecycle = 'completed',
  starts_at = timestamptz '2026-09-10 16:00+05:30',
  ends_at   = timestamptz '2026-09-10 19:00+05:30',
  venue     = 'Bandra BKC, Mumbai — exact venue shared with confirmed attendees',
  description = 'Curated networking evening for Mumbai''s builders — founders, operators and '
                || 'investors in one room. Paid entry, selection required.',
  sort_order  = 10
where slug = 'mumbai-pitch' and lifecycle = 'draft' and starts_at is null;

-- ─── 2. Upcoming events → published ─────────────────────────────────────────
update public.events set
  lifecycle = 'published',
  starts_at = timestamptz '2026-10-11 17:00+05:30',
  ends_at   = timestamptz '2026-10-11 19:00+05:30',
  venue     = 'Bandra, Mumbai — exact venue shared with confirmed attendees',
  description = 'Two hours in one Bandra room — founders, operators and investors. '
                || 'No panels, no fluff. Two passes: The Unlisted and Private Group.',
  faq = '[
    {"q": "What is included?", "a": "Two hours in one Bandra room with founders, operators and investors, curated introductions, and no panels."},
    {"q": "What is the difference between the two passes?", "a": "The Unlisted (Rs750) is the standard pass. Private Group (Rs999) is the small-group pass for the same evening."},
    {"q": "When and where?", "a": "Sunday, 11 October 2026, 5:00 PM – 7:00 PM, Bandra, Mumbai. The exact venue is shared with confirmed attendees."},
    {"q": "Refunds?", "a": "No refunds once payment is completed. See the refund policy."}
  ]'::jsonb,
  sort_order  = 1
where slug = 'bandra-networking' and lifecycle = 'draft' and starts_at is null;

-- Legacy Bandra-private row: kept forever for historical integrity, but
-- archived so the public list shows exactly ONE Bandra event card.
update public.events set
  lifecycle = 'archived',
  starts_at = timestamptz '2026-10-11 17:00+05:30',
  ends_at   = timestamptz '2026-10-11 19:00+05:30',
  venue     = 'Bandra, Mumbai — exact venue shared with confirmed attendees',
  description = 'Legacy Private Group event row. Preserved for historical '
                || 'purchases; new sales go through the canonical Bandra event.',
  sort_order  = 90
where slug = 'bandra-private' and lifecycle = 'draft' and starts_at is null;

-- ─── 3. Ticket tiers (idempotent: never overwrites an existing tier) ────────
insert into public.event_ticket_types
  (event_id, slug, name, description, price_inr, capacity, is_default, sort_order, legacy_event_id)
select e.id, t.slug, t.name, t.description, t.price_inr, t.capacity, t.is_default, t.sort_order, t.legacy_event_id
from public.events e
join (values
  ('after-hours',          'standard',        'Standard',        'Archived ticket',              1,   150, true,  1, null::uuid),
  ('bangalore-networking', 'standard',        'Standard',        'Archived ticket',           1000,    15, true,  1, null::uuid),
  ('mumbai-networking',    'standard',        'Standard',        'Archived ticket',           1000,    15, true,  1, null::uuid),
  ('mumbai-pitch',         'standard',        'Standard',        'Archived ticket',            999,     8, true,  1, null::uuid),
  ('bandra-networking',    'the-unlisted',    'The Unlisted',    'Standard Bandra pass',        750,    14, true,  1, null::uuid),
  ('bandra-networking',    'private-group',   'Private Group',   'Small-group Bandra pass',     999,     6, false, 2, null::uuid),
  ('bandra-private',       'private-group',   'Private Group',   'Legacy row''s own tier',      999,     6, true,  1, null::uuid)
) as t(slug_event, slug, name, description, price_inr, capacity, is_default, sort_order, legacy_event_id)
  on (e.slug = t.slug_event)
left join public.event_ticket_types tt
  on tt.event_id = e.id and tt.slug = t.slug
where tt.id is null
  and e.slug <> 'iit-delhi';

-- Bandra Private Group tier counts the historical bandra-private purchases
-- (their rows have no ticket_type_id) so remaining stock stays honest.
update public.event_ticket_types tt
set legacy_event_id = lp.id
from public.events lp
where lp.slug = 'bandra-private'
  and tt.slug = 'private-group'
  and tt.event_id <> lp.id
  and tt.legacy_event_id is null;

-- ─── 4. Slug aliases (old URLs / old callers keep working) ──────────────────
insert into public.event_slug_aliases (slug, event_id, ticket_type_slug, note)
select 'bandra', e.id, null, 'Public alias -> canonical Bandra event (default tier)'
from public.events e where e.slug = 'bandra-networking'
on conflict (slug) do nothing;

insert into public.event_slug_aliases (slug, event_id, ticket_type_slug, note)
select 'bandra-private', e.id, 'private-group',
       'Legacy slug -> canonical Bandra event pinned to the Private Group tier'
from public.events e where e.slug = 'bandra-networking'
on conflict (slug) do nothing;
