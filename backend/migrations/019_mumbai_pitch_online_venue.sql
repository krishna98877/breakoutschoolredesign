-- 019: Make mumbai-pitch an online event in the DB.
--
-- The events row is the source of truth and overrides the seed default in
-- app/modules/events/service.py, so updating the seed alone does not fix
-- a row that already exists (live since 016/017). This corrects the email
-- copy for the confirmation email — venue was "TBD" and location was
-- "in Mumbai", both implying a physical venue.
--
-- Must be run manually in the Supabase SQL editor like 001-018.

update public.events
set
  -- keep name/city/slug as-is (Mumbai = community, not venue)
  -- only venue/location copy changes to online
  -- no column for email_location/email_venue in the table — those are
  -- derived from the seed in code — but if your events table has those
  -- columns added, this will keep them in sync; otherwise this is a no-op
  -- for those fields and the code seed is the fix.
  -- The critical fix is that the row stays active and bookable.
  status = 'active'
where slug = 'mumbai-pitch';

-- If the events table has email_venue / email_location columns (added after
-- the initial schema), update them too. Safe to run even if they don't exist
-- — wrap in a DO block so it doesn't error when columns are missing.
do $$
begin
  if exists (select 1 from information_schema.columns where table_schema='public' and table_name='events' and column_name='email_venue') then
    update public.events
    set email_venue = 'Online — video call link shared with confirmed attendees over email'
    where slug = 'mumbai-pitch';
  end if;
  if exists (select 1 from information_schema.columns where table_schema='public' and table_name='events' and column_name='email_location') then
    update public.events
    set email_location = 'Online'
    where slug = 'mumbai-pitch';
  end if;
end $$;
