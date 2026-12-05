-- 041: move the October networking event to October 31, 2026 and cap it at 10 seats.
-- The existing slug is retained so historical purchases and links remain valid.

begin;

update public.events
set starts_at = timestamptz '2026-10-31 16:00+05:30',
    ends_at = timestamptz '2026-10-31 18:00+05:30',
    capacity = 10
where slug = 'oct-21-networking';

update public.event_ticket_types
set capacity = 5
where event_id = (select id from public.events where slug = 'oct-21-networking')
  and slug in ('unlisted', 'private-group');

commit;
