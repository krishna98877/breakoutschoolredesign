-- 046: Permanently remove the November 14 event after checking dependencies.
--
-- This migration is intentionally guarded: paid or registered attendees must
-- never be deleted accidentally. Run only after confirming the event is empty.

create table if not exists public.events_backup_nov14_networking as
  select * from public.events where slug = 'nov-14-networking';

create table if not exists public.seats_backup_nov14_networking as
  select * from public.seats where event_slug = 'nov-14-networking';

do $$
declare
  v_id uuid;
  v_regs integer;
  v_pays integer;
  v_att integer;
  v_tiers integer;
begin
  select id into v_id from public.events where slug = 'nov-14-networking';

  if v_id is null then
    raise notice 'nov-14-networking: no events row — nothing to delete';
    return;
  end if;

  select count(*) into v_regs from public.registrations where event_id = v_id;
  select count(*) into v_pays from public.payments where event_id = v_id;
  select count(*) into v_att from public.event_attendees where event_id = v_id;
  select count(*) into v_tiers from public.event_ticket_types where event_id = v_id;

  if v_regs > 0 or v_pays > 0 or v_att > 0 then
    raise exception
      'ABORT: nov-14-networking NOT deleted — dependencies exist (registrations=%, payments=%, attendees=%)',
      v_regs, v_pays, v_att;
  end if;

  delete from public.event_slug_aliases where event_id = v_id;
  delete from public.event_ticket_types where event_id = v_id;
  delete from public.events where id = v_id;
  delete from public.seats where event_slug = 'nov-14-networking';

  if exists (select 1 from public.events where slug = 'nov-14-networking') then
    raise exception 'ABORT: nov-14-networking row still present after DELETE';
  end if;

  raise notice 'nov-14-networking deleted: 0 registrations, 0 payments, 0 attendees, % ticket types', v_tiers;
end $$;
