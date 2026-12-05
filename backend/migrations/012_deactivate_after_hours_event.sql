-- 012: Retire the After Hours (Delhi) event — mark it inactive rather than
-- deleting it, so historical registrations/payments/attendees that reference
-- this event's row (event_id) stay correctly attributed. create_order()
-- already rejects orders for any event whose status isn't 'active', and the
-- public /events list only returns active events (see events/router.py), so
-- this alone is enough to make the event unbookable and invisible everywhere
-- without touching a single historical record.
--
-- The events row in Supabase is the source of truth and overrides the code
-- default, so this must be run manually in the Supabase SQL editor (same as
-- 001-011) or the live site still accepts After Hours orders.

update public.events
set status = 'inactive'
where slug = 'after-hours';
