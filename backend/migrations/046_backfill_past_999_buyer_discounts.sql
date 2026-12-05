-- 046: ensure past completed ₹999 Private Group buyers receive their
-- existing 10% benefit on their next 3 eligible events.
-- Run after 031, 032, 035, 037, and 039 where those migrations are present.
--
-- This migration does not expose buyer data and does not create auth users.
-- It is idempotent: existing entitlements and users with a live entitlement
-- are left unchanged.

begin;

with candidate as (
  select distinct on (p.payment_id)
    p.user_id,
    p.payment_id,
    r.id as registration_id
  from public.payments p
  join public.events e
    on e.id = p.event_id
  join public.registrations r
    on r.payment_id = p.payment_id
   and coalesce(r.event_id, p.event_id) = p.event_id
  left join public.event_ticket_types t
    on t.id = p.ticket_type_id
  left join public.event_ticket_types rt
    on rt.id = r.ticket_type_id
  where p.status = 'completed'
    and p.amount = 99900
    and (e.slug = 'bandra-private'
         or t.slug = 'private-group'
         or rt.slug = 'private-group')
    and not exists (
      select 1
      from public.discount_entitlements existing
      where existing.source_payment_id = p.payment_id
    )
    and not exists (
      select 1
      from public.discount_entitlements live
      where live.user_id = p.user_id
        and live.status = 'active'
        and live.remaining_uses > 0
        and (live.valid_until is null or live.valid_until > now())
    )
  order by p.payment_id, r.created_at
)
insert into public.discount_entitlements
  (user_id, source_payment_id, source_registration_id, discount_type,
   discount_value, total_uses, remaining_uses, valid_from, valid_until,
   status, created_at)
select
  user_id,
  payment_id,
  registration_id,
  'percentage',
  10,
  3,
  3,
  now(),
  now() + interval '45 days',
  'active',
  now()
from candidate
on conflict (source_payment_id) do nothing;

commit;
