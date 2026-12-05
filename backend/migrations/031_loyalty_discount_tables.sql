-- 031: Loyalty benefit tables (5% off next 3 eligible events).
--
-- HOW TO RUN: Supabase Dashboard -> SQL Editor -> paste -> Run.
-- STATUS: STAGED ONLY. NOT EXECUTED ON PRODUCTION. Requires explicit approval.
-- SEQUENCING: run ONLY after the event/ticket architecture (027-030) is stable
--             and reviewed. This creates empty tables; it grants nothing by
--             itself. The customer backfill lives in 032 (separately reviewed).
--
-- This is a LOYALTY BENEFIT, not a membership or a pass.
--
-- Business rules encoded here:
--   * one entitlement per qualifying payment        (unique source_payment_id)
--   * one redemption per registration               (unique registration_id)
--   * no stacking                                   (one entitlement_id per redemption)
--   * expired / exhausted entitlements cannot be reused (status + remaining_uses)
--   * discount is computed by the backend at order time, never by the client
--
-- Reversible by: rollback/031_loyalty_discount_tables.sql (tables are empty
-- until 032 runs; dropping them destroys nothing historical).

create table if not exists public.discount_entitlements (
  id                      uuid primary key default gen_random_uuid(),
  user_id                 uuid not null,
  source_payment_id       text not null,
  source_registration_id  uuid,
  discount_type           text not null default 'percentage'
                            check (discount_type in ('percentage', 'flat')),
  discount_value          integer not null check (discount_value > 0),
  total_uses              integer not null default 3 check (total_uses > 0),
  remaining_uses          integer not null default 3 check (remaining_uses >= 0),
  valid_from              timestamptz not null default now(),
  valid_until             timestamptz,
  status                  text not null default 'active'
                            check (status in ('active', 'exhausted', 'expired', 'revoked')),
  created_at              timestamptz not null default now(),
  check (remaining_uses <= total_uses)
);

-- No duplicate benefit for the same payment (also makes 032 re-runnable).
create unique index if not exists discount_entitlements_source_payment_key
  on public.discount_entitlements (source_payment_id);

create index if not exists idx_discount_entitlements_user
  on public.discount_entitlements (user_id, status);

create table if not exists public.discount_redemptions (
  id                   uuid primary key default gen_random_uuid(),
  entitlement_id       uuid not null references public.discount_entitlements(id) on delete restrict,
  user_id              uuid not null,
  event_id             uuid references public.events(id) on delete restrict,
  registration_id      uuid references public.registrations(id) on delete restrict,
  discount_amount_paise integer not null check (discount_amount_paise >= 0),
  redeemed_at          timestamptz not null default now()
);

-- One redemption per registration -> no double-spend, no stacking.
create unique index if not exists discount_redemptions_registration_key
  on public.discount_redemptions (registration_id);

create index if not exists idx_discount_redemptions_entitlement
  on public.discount_redemptions (entitlement_id);

comment on table public.discount_entitlements is
  'Loyalty benefit earned by a qualifying purchase (5% off next 3 eligible events).';
comment on column public.discount_entitlements.valid_until is
  'NULL = no expiry. Filled only if the business later sets one.';
