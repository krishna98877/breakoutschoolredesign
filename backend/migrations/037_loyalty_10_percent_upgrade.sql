-- 037: Loyalty upgrade 5% -> 10% with a 45-day expiry (AUDITED, idempotent).
--
-- HOW TO RUN: Supabase Dashboard -> SQL Editor -> paste -> Run (after 031/032,
-- before or after 035 — order with 035 does not matter).
-- STATUS: STAGED ONLY. NOT EXECUTED ON PRODUCTION. Requires explicit approval.
--
-- DECISION (documented, review before running): existing ACTIVE 5%
-- entitlements are upgraded IN PLACE to 10% — the entitlement row (and its
-- id, source payment link, coupon code and redemption history) is preserved,
-- and the pre-upgrade values are captured into the new
-- discount_entitlement_history table, so no historical record is lost.
-- Alternatives rejected: (a) leaving 5% rows to coexist with 10% rows would
-- fork the promise by purchase date and complicate every message; (b) void +
-- re-grant would break source_payment idempotency and orphan redemptions.
--
-- What it changes:
--   * creates discount_entitlement_history (append-only audit of the upgrade);
--   * every discount_value=5 entitlement WITHOUT a history row for this
--     upgrade gets one history row, discount_value 10;
--   * valid_until is set to valid_from + 45 days ONLY where it is currently
--     NULL and the row is live (active + remaining_uses > 0). Rows that
--     already carry an explicit valid_until, or are expired/exhausted/revoked,
--     keep their values — the engine already enforces all of these.
--
-- New grants after this deploy get valid_until = grant time + 45 days from
-- the backend (LOYALTY_VALIDITY_DAYS), so the "45 days or 3 redemptions,
-- whichever first" rule holds for old and new benefits alike.
--
-- Idempotent: the history-table NOT EXISTS guard makes re-running a no-op.
--
-- Reversible by: rollback/037_loyalty_10_percent_upgrade.sql (restores
-- discount_value/valid_until from the history rows, then drops the table).

create table if not exists public.discount_entitlement_history (
  id                 uuid primary key default gen_random_uuid(),
  entitlement_id     uuid not null
    references public.discount_entitlements(id) on delete cascade,
  changed_at         timestamptz not null default now(),
  old_discount_value integer not null,
  new_discount_value integer not null,
  old_valid_until    timestamptz,
  new_valid_until    timestamptz,
  reason             text not null
);

-- One audit row per 5% entitlement, once ever.
insert into public.discount_entitlement_history
  (entitlement_id, old_discount_value, new_discount_value,
   old_valid_until, new_valid_until, reason)
select
  d.id,
  d.discount_value,
  10,
  d.valid_until,
  case
    when d.valid_until is null
     and d.status = 'active'
     and d.remaining_uses > 0
    then d.valid_from + interval '45 days'
    else d.valid_until
  end,
  '10pct-upgrade-v1'
from public.discount_entitlements d
where d.discount_value = 5
  and not exists (
    select 1 from public.discount_entitlement_history h
    where h.entitlement_id = d.id
      and h.reason = '10pct-upgrade-v1'
  );

-- Apply the upgrade the history rows describe.
update public.discount_entitlements d
set discount_value = h.new_discount_value,
    valid_until = h.new_valid_until
from public.discount_entitlement_history h
where h.entitlement_id = d.id
  and h.reason = '10pct-upgrade-v1'
  and (d.discount_value <> h.new_discount_value
    or coalesce(d.valid_until, 'epoch'::timestamptz)
       <> coalesce(h.new_valid_until, 'epoch'::timestamptz));

comment on table public.discount_entitlement_history is
  'Append-only audit of entitlement upgrades. 10pct-upgrade-v1 moved live 5% benefits to 10% with a 45-day expiry; the rows let any upgrade be reversed exactly.';
