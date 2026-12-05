-- 020: Convert mumbai-pitch from "Pitch to Investors" (50 seats, online) to
-- "Networking Event — Mumbai" with 8 seats (in-person).
--
-- The events/seats rows in Supabase are the source of truth and override the
-- code defaults in app/core/config.py and app/modules/events/service.py, so
-- updating the code alone does NOT fix rows that already exist — this event
-- has been live since 016/017/019, so its row already exists and needs this
-- manual correction.
--
-- Must be run manually in the Supabase SQL editor like 001-019 — this file
-- alone doesn't touch the live database.

-- Rename the event and fix email copy
update public.events
set
  name = 'Networking Event — Mumbai',
  capacity = 8
where slug = 'mumbai-pitch';

-- Fix the inventory row — only 8 seats total
-- reserved is left untouched (real payments), but if someone manually set
-- total to 50/150, this corrects it.
update public.seats
set total = 8
where event_slug = 'mumbai-pitch';

-- Optional: if email_* columns exist, keep them in sync (safe DO block)
do $$
begin
  if exists (select 1 from information_schema.columns where table_schema='public' and table_name='events' and column_name='name') then
    -- name already updated above, nothing extra
    null;
  end if;
  -- If the events table stores email copy as columns (added after initial schema),
  -- update them too. Safe even if columns don't exist.
  if exists (select 1 from information_schema.columns where table_schema='public' and table_name='events' and column_name='email_venue') then
    update public.events
    set email_venue = 'Bandra BKC, Mumbai — exact venue shared with confirmed attendees over email'
    where slug = 'mumbai-pitch';
  end if;
  if exists (select 1 from information_schema.columns where table_schema='public' and table_name='events' and column_name='email_location') then
    update public.events
    set email_location = 'Bandra BKC, Mumbai'
    where slug = 'mumbai-pitch';
  end if;
  if exists (select 1 from information_schema.columns where table_schema='public' and table_name='events' and column_name='email_short_name') then
    update public.events
    set email_short_name = 'Networking Event'
    where slug = 'mumbai-pitch';
  end if;
  if exists (select 1 from information_schema.columns where table_schema='public' and table_name='events' and column_name='email_date') then
    update public.events
    set email_date = 'Wednesday, 10 September 2026 · 4:00 PM'
    where slug = 'mumbai-pitch';
  end if;
end $$;
