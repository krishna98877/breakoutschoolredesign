-- 032: Backfill the 5 existing Rs999 Private Group buyers with their loyalty
--       benefit (5% off their next 3 eligible events).
--
-- HOW TO RUN: Supabase Dashboard -> SQL Editor -> paste -> Run (after 031).
-- STATUS: STAGED ONLY. NOT EXECUTED ON PRODUCTION. Requires explicit approval.
-- THIS IS A DATA MIGRATION and must be reviewed separately from 027-031.
--
-- What it writes:
--   INSERT into discount_entitlements only. It does NOT update, delete or
--   rewrite anything in payments, registrations or event_attendees.
--
-- Idempotent by construction:
--   * unique index on source_payment_id
--   * on conflict (source_payment_id) do nothing
--   * a NOT EXISTS guard as a second belt
-- Running it twice grants nothing extra.
--
-- Selection criteria (all must hold):
--   * payment status = 'completed'
--   * payment amount  = 99900 paise (Rs999 — the Private Group price)
--   * payment belongs to the legacy bandra-private event row
--   * no entitlement already exists for that payment
--
-- valid_until is left NULL: the promise to customers is "next 3 events",
-- not an expiry date. If the business later wants an expiry, set it in a
-- separate reviewed migration.
--
-- Reversible by: rollback/032_loyalty_backfill_bandra_999.sql
-- (deletes ONLY the entitlement rows this script created, identified by
--  source_payment_id of qualifying payments — never touches source data).

insert into public.discount_entitlements
  (user_id, source_payment_id, source_registration_id, discount_type, discount_value,
   total_uses, remaining_uses, valid_from, valid_until, status, created_at)
select distinct on (p.payment_id)
       p.user_id,
       p.payment_id,
       r.id,
       'percentage',
       5,
       3,
       3,
       now(),
       null::timestamptz,
       'active',
       now()
from public.payments p
join public.events e
  on e.id = p.event_id
join public.registrations r
  on r.payment_id = p.payment_id
 and coalesce(r.event_id, p.event_id) = p.event_id
where p.status = 'completed'
  and p.amount = 99900
  and e.slug = 'bandra-private'
  and not exists (
        select 1 from public.discount_entitlements d
        where d.source_payment_id = p.payment_id
      )
order by p.payment_id, r.created_at
on conflict (source_payment_id) do nothing;

-- Expected result on a clean production run: exactly 5 rows inserted
-- (audit: 5 completed Rs999 bandra-private purchases, 0 duplicates).
-- Verify with:
--   select count(*) from public.discount_entitlements;
--   select count(*) from public.payments where status = 'completed' and amount = 99900;
