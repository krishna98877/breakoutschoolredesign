-- ============================================================================
-- Cleanup: drop leftover tables no code uses — Breakout School
--
-- HOW TO RUN: Supabase Dashboard → SQL Editor → paste this file → Run.
--
-- These three tables have ZERO rows and are referenced nowhere in the backend
-- or frontend code (verified 2026-07-18). They are leftovers from an earlier
-- scaffold:
--   profiles        — empty, unused (users table is the real accounts table)
--   seat_inventory  — empty, unused (seats table is the real inventory)
--   waitlist        — empty, unused (registration is selection-based, no waitlist)
--
-- Every other table is load-bearing — do NOT drop:
--   users, events, seats, registrations, payments, event_attendees, login_events
-- ============================================================================

-- registrations/payments had foreign keys pointing at the empty profiles
-- table (they rejected every insert — the reason payments never saved).
-- 001 also drops these; repeated here so this file works on its own.
alter table public.registrations drop constraint if exists registrations_user_id_fkey;
alter table public.payments drop constraint if exists payments_user_id_fkey;

drop table if exists public.profiles;
drop table if exists public.seat_inventory;
drop table if exists public.waitlist;
