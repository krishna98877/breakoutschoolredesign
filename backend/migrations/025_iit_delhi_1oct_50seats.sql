-- 025: IIT Delhi — move to 1 October 2026, 50 seats
update public.events set capacity = 50 where slug = 'iit-delhi';
update public.seats set total = 50 where event_slug = 'iit-delhi';
-- price stays 1199, status active
