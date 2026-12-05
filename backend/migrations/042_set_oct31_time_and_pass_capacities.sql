-- 042: set the October 31 event to 5–7 PM and its confirmed pass split.
-- The existing slug is retained so historical purchases and links remain valid.

begin;

update public.events
set starts_at = timestamptz '2026-10-31 17:00+05:30',
    ends_at = timestamptz '2026-10-31 19:00+05:30',
    capacity = 10
where slug = 'oct-21-networking';

update public.event_ticket_types
set capacity = case slug
                 when 'unlisted' then 8
                 when 'private-group' then 2
               end
where event_id = (select id from public.events where slug = 'oct-21-networking')
  and slug in ('unlisted', 'private-group');

commit;
