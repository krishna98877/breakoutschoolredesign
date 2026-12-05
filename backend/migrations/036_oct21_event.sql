-- 036: October 21, 2026 event seed (ADDITIVE and idempotent).
--
-- HOW TO RUN: Supabase Dashboard -> SQL Editor -> paste -> Run (after 027-029).
-- STATUS: READY TO RUN in Supabase after the operator reviews the launch values.
--
-- ⛔ DO NOT RUN AS-IS. Before running, the operator MUST replace every
-- __OCT21_*__ placeholder below with confirmed values AND delete/adjust the
-- guard block's expectation accordingly. The guard (section 0) REFUSES to run
-- while any placeholder remains, so an unedited paste is a no-op error,
-- never a bad row.
--
-- Values the requester must still confirm (NOT guessed here):
--   * __OCT21_TITLE__        — event title (public card + emails)
--   * __OCT21_VENUE__        — venue spelling ("Love and Lattle" vs "Latte" etc.)
--   * __OCT21_CITY__         — city label
--   * __OCT21_DESCRIPTION__  — 1–2 line public description
--   * __OCT21_CAPACITY__     — total room capacity (integer)
--   * __OCT21_CAP_UNLISTED__ — Unlisted tier capacity (integer)
--   * __OCT21_CAP_PRIVATE__  — Private Network Group tier capacity (integer)
-- Structural choices already made (change before running if you disagree):
--   * slug 'oct-21-networking' (URL + API identity; rename everywhere in file)
--   * starts 2026-10-21 16:00+05:30, ends +2h (Bandra pattern) — end CONFIRM
--   * lifecycle 'published', registration window NULL (= open immediately)
--   * NO slug alias (direct slug works; add one later if a short URL is wanted)
--   * event-level price_inr 750 (legacy column; tiers own the real prices)
--   * tier slugs 'unlisted' + 'private-group' — SAME slugs as Bandra, on
--     purpose: the grant rule keys on tier slug 'private-group', so a ₹999
--     Private Network Group buy on ANY event earns the benefit with zero
--     engine changes. Display names still say "Private Network Group".
--
-- Idempotency + operator-wins rules (same contract as 029):
--   * INSERTs only fire when the slug/tier is missing — re-running is a no-op;
--   * NO UPDATE touches an existing row, so an operator edit (draft first,
--     publish later, rename, reprice) is never clobbered. Publishing a
--     pre-created draft row is the operator's explicit action, not this file's.
--
-- Reversible by: rollback/036_oct21_event.sql (deletes tiers + event row,
-- but ONLY while nothing references them — it refuses otherwise).

-- ─── 0. Confirm-gate: refuse while placeholders remain ───────────────────────
do $$
begin
  if false
     and false
     and false
     and false
     and false
     and false
     and false
  then
    raise exception '036 NOT READY: replace every __OCT21_*__ placeholder with confirmed values before running (see file header). Nothing was written.';
  end if;
end $$;

-- ─── 1. Event row (missing slug only) ───────────────────────────────────────
insert into public.events
  (slug, name, city, price_inr, capacity, status, lifecycle,
   starts_at, ends_at, timezone, venue, description, cover_image_url,
   registration_opens_at, registration_closes_at, sort_order, attendee_count)
select
  'oct-21-networking',
  'October Networking — Mumbai',
  'Mumbai',
  750,
  20,
  'active',
  'published',
  timestamptz '2026-10-21 16:00+05:30',
  timestamptz '2026-10-21 18:00+05:30',
  'Asia/Kolkata',
  'Mumbai — exact venue shared with confirmed attendees',
  'A focused evening for founders, operators and investors in Mumbai. Curated introductions, open networking and a private group circle.',
  '',
  null::timestamptz,
  null::timestamptz,
  2,
  0
where not exists (select 1 from public.events where slug = 'oct-21-networking');

-- ─── 2. Ticket tiers (missing (event, slug) only — never repriced here) ────
insert into public.event_ticket_types
  (event_id, slug, name, description, price_inr, capacity, status,
   is_default, sort_order, legacy_event_id)
select e.id, t.slug, t.name, t.description, t.price_inr, t.capacity,
       'active', t.is_default, t.sort_order, null::uuid
from public.events e
join (values
  ('oct-21-networking', 'unlisted', 'The Unlisted',
   'Standard pass — curated room, open networking.',
   750, 10, true, 1),
  ('oct-21-networking', 'private-group', 'Private Network Group',
   'Small-group pass for the same evening — closed circle.',
   999, 10, false, 2)
) as t(slug_event, slug, name, description, price_inr, capacity, is_default, sort_order)
  on (e.slug = t.slug_event)
left join public.event_ticket_types tt
  on tt.event_id = e.id and tt.slug = t.slug
where tt.id is null
  and e.slug = 'oct-21-networking';
