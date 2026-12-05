-- 027: Event lifecycle states + real dates — ADDITIVE ONLY, NO ROW UPDATES.
--
-- HOW TO RUN: Supabase Dashboard -> SQL Editor -> paste -> Run.
-- STATUS: STAGED ONLY. NOT EXECUTED ON PRODUCTION. Requires explicit approval.
--
-- What this does:
--   1. Adds the columns the public listing/detail pages need so no event date,
--      venue or seat count ever has to live in frontend JSX again.
--   2. Adds the 5-state lifecycle: draft | published | completed | cancelled |
--      archived. Existing rows land as 'draft' (invisible, unbookable) until
--      029_seed_event_dates_lifecycle_and_tiers.sql classifies them. That is
--      deliberate: between 027 and 029 nothing can be published by accident.
--   3. Leaves `status` ('active'/'inactive') completely untouched so code that
--      still filters on status keeps working during the rollout.
--
-- What this does NOT do:
--   - no UPDATE of existing rows
--   - no DELETE
--   - no change to price_inr / capacity / attendee_count / status
--
-- Reversible by: rollback/027_event_lifecycle_and_dates.sql

alter table public.events
  add column if not exists starts_at timestamptz,
  add column if not exists ends_at timestamptz,
  add column if not exists timezone text not null default 'Asia/Kolkata',
  add column if not exists venue text,
  add column if not exists description text,
  add column if not exists cover_image_url text,
  add column if not exists lifecycle text not null default 'draft',
  add column if not exists registration_opens_at timestamptz,
  add column if not exists registration_closes_at timestamptz,
  add column if not exists sort_order integer not null default 0,
  add column if not exists faq jsonb,
  add column if not exists legacy_slug text;

-- CHECK constraint (added only if absent, so a re-run is a no-op).
do $$
begin
  if not exists (
    select 1 from pg_constraint where conname = 'events_lifecycle_check'
  ) then
    alter table public.events
      add constraint events_lifecycle_check
      check (lifecycle in ('draft', 'published', 'completed', 'cancelled', 'archived'));
  end if;
end $$;

-- Drives "upcoming" ordering for the public list.
create index if not exists idx_events_public_upcoming
  on public.events (starts_at desc nulls last)
  where lifecycle = 'published';

create index if not exists idx_events_lifecycle on public.events (lifecycle);

comment on column public.events.lifecycle is
  'draft|published|completed|cancelled|archived. Public list only ever shows published.';
comment on column public.events.starts_at is
  'Event start in UTC. Rendered client-side with events.timezone.';
