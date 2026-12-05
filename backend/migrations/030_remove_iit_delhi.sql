-- 030: PERMANENTLY REMOVE iit-delhi — THE ONLY DESTRUCTIVE MIGRATION.
--
-- HOW TO RUN: Supabase Dashboard -> SQL Editor -> paste -> Run (after 029).
-- STATUS: STAGED ONLY. NOT EXECUTED ON PRODUCTION. Requires explicit approval.
--
-- Preconditions enforced by the script itself:
--   * registrations(event_id)    must be 0
--   * payments(event_id)         must be 0
--   * event_attendees(event_id)  must be 0
--   * event_ticket_types(event_id) must be 0
-- If ANY count is non-zero the script RAISES EXCEPTION and deletes NOTHING.
-- (The FKs on registrations/payments/event_attendees would block the DELETE
-- anyway — this is belt and braces plus a human-readable abort message.)
--
-- Also required BEFORE this runs (code, not SQL):
--   * iit-delhi removed from _seed_events() in
--     backend/app/modules/events/service.py  — otherwise the first
--     GET /events/iit-delhi re-creates the row (see _ensure_event_row).
--   * frontend route src/routes/events.iit-delhi.tsx deleted.
--
-- What it deletes (only if counts are 0):
--   events row, its seats row, its ticket types, its slug aliases,
--   plus a snapshot is kept in events_backup_iit_delhi / seats_backup_iit_delhi
--   so rollback/030 can restore it exactly.
--
-- Reversible by: rollback/030_remove_iit_delhi.sql

-- 1. Snapshot first (DROP-safe: rollback restores from here).
create table if not exists public.events_backup_iit_delhi as
  select * from public.events where slug = 'iit-delhi';

create table if not exists public.seats_backup_iit_delhi as
  select * from public.seats where event_slug = 'iit-delhi';

-- 2. Guarded delete.
do $$
declare
  v_id uuid;
  v_regs integer;
  v_pays integer;
  v_att integer;
  v_tiers integer;
begin
  select id into v_id from public.events where slug = 'iit-delhi';

  if v_id is null then
    raise notice 'iit-delhi: no events row — nothing to delete';
    return;
  end if;

  select count(*) into v_regs from public.registrations  where event_id = v_id;
  select count(*) into v_pays  from public.payments       where event_id = v_id;
  select count(*) into v_att   from public.event_attendees where event_id = v_id;
  select count(*) into v_tiers from public.event_ticket_types where event_id = v_id;

  if v_regs > 0 or v_pays > 0 or v_att > 0 or v_tiers > 0 then
    raise exception
      'ABORT: iit-delhi NOT deleted — dependencies exist '
      '(registrations=%, payments=%, attendees=%, ticket_types=%)',
      v_regs, v_pays, v_att, v_tiers;
  end if;

  delete from public.event_slug_aliases  where event_id = v_id;
  delete from public.event_ticket_types  where event_id = v_id;
  delete from public.events              where id = v_id;
  delete from public.seats               where event_slug = 'iit-delhi';

  if exists (select 1 from public.events where slug = 'iit-delhi') then
    raise exception 'ABORT: iit-delhi row still present after DELETE';
  end if;

  raise notice 'iit-delhi deleted: 0 registrations, 0 payments, 0 attendees, 0 tiers';
end $$;
