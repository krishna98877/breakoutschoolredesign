-- ROLLBACK 027: remove the lifecycle/date columns.
--
-- DESTROYS ONLY: the values 029 wrote into these columns (lifecycle, dates,
-- venue, description, faq, sort_order) plus the column definitions themselves.
-- It does NOT touch name, price_inr, capacity, status, attendee_count,
-- created_at, nor any row in payments / registrations / event_attendees /
-- users. Run LAST (reverse order) and only after rollback/029 and /030.
--
-- NOTE: dropping a column is not reversible from this script alone if 029's
-- values mattered — that is what rollback/029 is for. Run 029 first.

drop index if exists public.idx_events_lifecycle;
drop index if exists public.idx_events_public_upcoming;

alter table public.events drop constraint if exists events_lifecycle_check;

alter table public.events
  drop column if exists lifecycle,
  drop column if exists starts_at,
  drop column if exists ends_at,
  drop column if exists timezone,
  drop column if exists venue,
  drop column if exists description,
  drop column if exists cover_image_url,
  drop column if exists registration_opens_at,
  drop column if exists registration_closes_at,
  drop column if exists sort_order,
  drop column if exists faq,
  drop column if exists legacy_slug;
