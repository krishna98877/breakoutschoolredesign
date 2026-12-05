-- 039: Backfill the 10% benefit for completed-₹750 buyers never granted one.
--
-- HOW TO RUN: Supabase Dashboard -> SQL Editor -> paste -> Run (after 031;
-- recommended after 032/035/037 so earlier grants and upgrades have settled,
-- but safe on either side of 037: 037 only touches discount_value=5 rows and
-- this file only inserts discount_value=10 rows).
-- STATUS: STAGED ONLY. NOT EXECUTED ON PRODUCTION. Requires explicit approval.
--
-- Who gets the benefit (ALL must hold — mirrors the engine's grant rule):
--   * payment status = 'completed' (verified only; pending/failed never grant)
--   * payment amount  = 75000 paise exactly
--   * private-group evidence from ANY surviving link (legacy NULL columns do
--     NOT disqualify): the payment's event is 'bandra-private', OR the
--     payment's ticket_type_id resolves to tier slug 'private-group', OR a
--     registration matched by payment_id carries such a tier
--   * exactly ONE matching registration row (zero or several = ambiguous,
--     left for manual review — see the verification queries below)
--   * no entitlement already exists for this payment (unique index +
--     NOT EXISTS + ON CONFLICT DO NOTHING: re-running is a no-op)
--   * the buyer holds NO live benefit (active + uses left + unexpired):
--     no stacking, no second active benefit, exactly like grant_for_purchase
--
-- What each granted row carries: percentage 10, 3 of 3 uses, valid_from =
-- run time, valid_until = run time + 45 days (activation-anchored, so nobody
-- receives an already-expired benefit), coupon_code NULL (the backend
-- generates it lazily on first benefit read; PG unique indexes admit any
-- number of NULLs, so this can never collide).
--
-- Self-scoping audit: the same atomic statement writes one
-- discount_entitlement_history row per granted entitlement with
-- reason='039-backfill-v1' (NULL olds = "this row did not exist before").
-- rollback/039 deletes EXACTLY the marked rows — engine grants, 032 rows
-- and 037-upgraded rows carry no such marker and can never match.
-- Rollbacks must run in reverse order: 039-rollback BEFORE 037-rollback.
--
-- Pre-flight (read-only, run first): count candidates with
--   select count(*) from (...same WHERE as candidate below...);
-- then reconcile against existing entitlements and the ambiguous buckets
-- (null-event / zero-reg / multi-reg 75000 payments) before approving.
--
-- Reversible by: rollback/039_loyalty_backfill_10pct_ungranted.sql

-- Marker columns allow NULL olds ("row did not exist"). Additive and safe:
-- DROP NOT NULL never fails and rewrites nothing.
alter table public.discount_entitlement_history
  alter column old_discount_value drop not null;

with candidate as (
  select distinct on (p.payment_id)
    p.user_id,
    p.payment_id,
    r.id as reg_id
  from public.payments p
  left join public.events e
    on e.id = p.event_id
  left join public.event_ticket_types t
    on t.id = p.ticket_type_id
  left join public.registrations r
    on r.payment_id = p.payment_id
   and coalesce(r.event_id, p.event_id) = p.event_id
  left join public.event_ticket_types rt
    on rt.id = r.ticket_type_id
  where p.status = 'completed'
    and p.amount = 75000
    and (e.slug = 'bandra-private'
         or t.slug = 'private-group'
         or rt.slug = 'private-group')
    and r.id is not null
    and (select count(*) from public.registrations r2
         where r2.payment_id = p.payment_id
           and coalesce(r2.event_id, p.event_id) = p.event_id) = 1
    and not exists (
      select 1 from public.discount_entitlements d
      where d.source_payment_id = p.payment_id
    )
    and not exists (
      select 1 from public.discount_entitlements d2
      where d2.user_id = p.user_id
        and d2.status = 'active'
        and d2.remaining_uses > 0
        and (d2.valid_until is null or d2.valid_until > now())
    )
  order by p.payment_id, r.created_at
),
granted as (
  insert into public.discount_entitlements
    (user_id, source_payment_id, source_registration_id, discount_type,
     discount_value, total_uses, remaining_uses, valid_from, valid_until,
     status, created_at)
  select
    user_id, payment_id, reg_id, 'percentage',
    10, 3, 3,
    now(), now() + interval '45 days',
    'active', now()
  from candidate
  on conflict (source_payment_id) do nothing
  -- RETURNING yields ONLY rows this run actually inserted: concurrent
  -- engine grants for the same payment are skipped by the conflict clause
  -- and therefore never marked, never rolled back.
  returning id, valid_until
)
insert into public.discount_entitlement_history
  (entitlement_id, old_discount_value, new_discount_value,
   old_valid_until, new_valid_until, reason)
select id, null, 10, null, valid_until, '039-backfill-v1'
from granted;

comment on column public.discount_entitlement_history.old_discount_value is
  'NULL means "row did not exist before" (039-backfill markers). Non-NULL means a 037-style upgrade from a prior value.';
