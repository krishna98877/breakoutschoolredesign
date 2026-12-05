-- 026: IIT Delhi — move to 22 October 2026 and expand capacity to 100 seats.
-- Event copy/date is kept in the application because the events table has no
-- date column; these statements update the live inventory source of truth.
update public.events
set capacity = 100
where slug = 'iit-delhi';

update public.seats
set total = 100
where event_slug = 'iit-delhi';
