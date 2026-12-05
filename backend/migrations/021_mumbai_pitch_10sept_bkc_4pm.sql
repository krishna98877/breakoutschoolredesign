-- 021: Move mumbai-pitch Networking Event to 10 September 2026 · 4 PM · Bandra BKC
-- and ensure seats = 8 (scanner payment, no Razorpay).
--
-- Source of truth is Supabase rows — code defaults alone don't fix existing rows.
-- Run manually in Supabase SQL editor like 001-020.

update public.events
set
  name = 'Networking Event — Mumbai',
  capacity = 8
where slug = 'mumbai-pitch';

update public.seats
set total = 8
where event_slug = 'mumbai-pitch';

do $$
begin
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
  if exists (select 1 from information_schema.columns where table_schema='public' and table_name='events' and column_name='email_date') then
    update public.events
    set email_date = 'Wednesday, 10 September 2026 · 4:00 PM'
    where slug = 'mumbai-pitch';
  end if;
  if exists (select 1 from information_schema.columns where table_schema='public' and table_name='events' and column_name='city') then
    update public.events set city = 'Mumbai' where slug = 'mumbai-pitch';
  end if;
end $$;
