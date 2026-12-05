-- 018: Rename "Pitch Night — Mumbai" to "Pitch to Investors — Mumbai".
--
-- The events row is the source of truth and overrides the seed default in
-- app/modules/events/service.py (see get_event()), so renaming the seed
-- alone does nothing for a row that already exists — this event has been
-- live since 016/017, so its row does already exist and needs this manual
-- correction.
--
-- Guarded by the old name so this never clobbers a row someone already
-- renamed by hand.
--
-- The events row in Supabase is the source of truth and overrides the code
-- default, so this must be run manually in the Supabase SQL editor (same as
-- 001-017) — this file alone doesn't touch the live database.

update public.events
set name = 'Pitch to Investors — Mumbai'
where slug = 'mumbai-pitch'
  and name = 'Pitch Night — Mumbai';
