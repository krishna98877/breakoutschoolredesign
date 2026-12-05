-- 045: update the November 14 event pricing and Private Group benefits.
-- Run after 044_create_nov14_event.sql.

begin;

update public.events
set price_inr = 999
where slug = 'nov-14-networking';

update public.event_ticket_types
set price_inr = case slug
                  when 'unlisted' then 999
                  when 'private-group' then 1999
                end,
    description = case slug
                   when 'unlisted' then 'Standard pass — curated room, open networking.'
                   when 'private-group' then 'Private circle access, Founders Feature on the Breakout School website, plus 15% off your next 3 events for 45 days.'
                 end
where event_id = (select id from public.events where slug = 'nov-14-networking')
  and slug in ('unlisted', 'private-group');

commit;
