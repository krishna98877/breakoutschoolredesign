-- 034: ticket_type_id on the purchase rows (NULLable, no backfill).
--
-- HOW TO RUN: Supabase Dashboard -> SQL Editor -> paste -> Run (after 028).
-- STATUS: STAGED ONLY. NOT EXECUTED ON PRODUCTION. Requires explicit approval.
--
-- Requirement: registration and payment must record which ticket tier they
-- bought. Historical rows stay NULL forever — nothing is backfilled, nothing
-- is rewritten, and NULL rows are exempt from every constraint below.
--
-- Reversible by: rollback/034_ticket_type_id_on_purchase_rows.sql

alter table public.registrations
  add column if not exists ticket_type_id uuid references public.event_ticket_types(id) on delete set null;

alter table public.payments
  add column if not exists ticket_type_id uuid references public.event_ticket_types(id) on delete set null;

alter table public.event_attendees
  add column if not exists ticket_type_id uuid references public.event_ticket_types(id) on delete set null;

create index if not exists idx_registrations_ticket_type
  on public.registrations (ticket_type_id) where ticket_type_id is not null;

comment on column public.registrations.ticket_type_id is
  'Ticket tier purchased. NULL for all historical registrations.';
