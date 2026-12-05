-- 033: payments.registration_id — harden the payment <-> registration link.
--
-- HOW TO RUN: Supabase Dashboard -> SQL Editor -> paste -> Run.
-- STATUS: STAGED ONLY. NOT EXECUTED ON PRODUCTION. Requires explicit approval.
--
-- Today payment -> registration is a soft link on free-text payment_id, which
-- is what made reconciliation ambiguous. This adds a real, NULLable foreign key:
--   * new payments get it (backend writes it after create_registration)
--   * historical payments stay NULL forever — nothing is backfilled, nothing
--     is rewritten, and NULL rows are exempt from the uniqueness rule.
--
-- Reversible by: rollback/033_payments_registration_link.sql

alter table public.payments
  add column if not exists registration_id uuid;

-- One payment may only ever be linked to one registration...
create unique index if not exists payments_registration_id_key
  on public.payments (registration_id)
  where registration_id is not null;

-- ...and only to a registration that exists.
do $$
begin
  if not exists (
    select 1 from pg_constraint where conname = 'payments_registration_id_fkey'
  ) then
    alter table public.payments
      add constraint payments_registration_id_fkey
      foreign key (registration_id) references public.registrations(id)
      on delete set null;
  end if;
end $$;

comment on column public.payments.registration_id is
  'Hard link to the registration this payment created. NULL for historical rows.';
