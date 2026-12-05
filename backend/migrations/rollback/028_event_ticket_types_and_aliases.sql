-- ROLLBACK 028: drop the new tables (both are empty of production history —
-- no payment/registration/attendee row is ever stored in them).
-- Run AFTER rollback/029 (which deletes the rows), BEFORE rollback/027.

drop table if exists public.event_slug_aliases;
drop table if exists public.event_ticket_types;
