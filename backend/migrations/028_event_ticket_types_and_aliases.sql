-- 028: event_ticket_types + event_slug_aliases — NEW TABLES ONLY.
--
-- HOW TO RUN: Supabase Dashboard -> SQL Editor -> paste -> Run (after 027).
-- STATUS: STAGED ONLY. NOT EXECUTED ON PRODUCTION. Requires explicit approval.
--
-- What this does:
--   1. Creates the ticket-tier table so an event's passes are data, not JSX:
--      Bandra carries The Unlisted (Rs750) and Private Group (Rs999) as two
--      rows on ONE event. A future event may have 1 tier or 5 — nothing in the
--      code assumes Rs750/Rs999.
--   2. Creates the slug-alias table so old URLs and old callers keep working
--      without renaming or rewriting a single historical row:
--        /events/bandra            -> canonical Bandra event
--        /events/bandra-private    -> canonical Bandra event + private tier
--        /events/bandra-networking -> canonical Bandra event (its own slug)
--
-- What this does NOT do:
--   - touches no existing table
--   - rewrites no payment / registration / attendee row
--   - deletes nothing
--
-- tier remaining stock is DERIVED from `registrations` (business fact), never
-- from seats.reserved:  remaining = capacity - count(registrations).
-- `legacy_event_id` points a tier at the historical event row whose
-- registrations predate ticket types, so those customers keep counting
-- against the right tier WITHOUT their rows being rewritten.
--
-- Reversible by: rollback/028_event_ticket_types_and_aliases.sql

create table if not exists public.event_ticket_types (
  id              uuid primary key default gen_random_uuid(),
  event_id        uuid not null references public.events(id) on delete restrict,
  slug            text not null,
  name            text not null,
  description     text,
  price_inr       integer not null check (price_inr >= 0),
  capacity        integer not null check (capacity > 0),
  quantity_sold   integer not null default 0,
  status          text not null default 'active'
                    check (status in ('active', 'inactive')),
  is_default      boolean not null default false,
  sort_order      integer not null default 0,
  legacy_event_id uuid references public.events(id) on delete restrict,
  created_at      timestamptz not null default now(),
  unique (event_id, slug)
);

create index if not exists idx_event_ticket_types_event
  on public.event_ticket_types (event_id, sort_order);

create table if not exists public.event_slug_aliases (
  slug            text primary key,
  event_id        uuid not null references public.events(id) on delete restrict,
  ticket_type_slug text,
  note            text,
  created_at      timestamptz not null default now()
);

create index if not exists idx_event_slug_aliases_event
  on public.event_slug_aliases (event_id);

comment on table public.event_ticket_types is
  'Ticket tiers per event. Stock is derived from registrations, not seats.reserved.';
comment on column public.event_ticket_types.legacy_event_id is
  'Historical event row whose registrations belong to this tier (pre-ticket-type purchases).';
comment on table public.event_slug_aliases is
  'Old slugs/URLs that resolve to a canonical event, optionally pinning a tier.';
