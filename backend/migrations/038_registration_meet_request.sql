-- 038: "Who would you like to meet?" answer on registrations (ADDITIVE).
--
-- HOW TO RUN: Supabase Dashboard -> SQL Editor -> paste -> Run (any time;
-- independent of 036/037).
-- STATUS: STAGED ONLY. NOT EXECUTED ON PRODUCTION. Requires explicit approval.
--
-- What it changes:
--   * adds registrations.meet_request (nullable text) — the attendee's free
--     text answer, written ONLY by create_registration (verified-payment and
--     admin manual-purchase paths). No backfill: historical rows stay NULL.
--
-- Privacy contract (enforced in code, not just policy):
--   * GET /registrations/my STRIPS the field before responding;
--   * it is never written to event_attendees or Razorpay order notes;
--   * it is returned ONLY through admin-gated surfaces
--     (admin dashboard payload + registrations CSV export).
--
-- Reversible by: rollback/038_registration_meet_request.sql (drops the
-- column and its answers — acceptable only pre-launch / while no answers
-- exist; after launch, archive instead of dropping).

alter table public.registrations
  add column if not exists meet_request text;

comment on column public.registrations.meet_request is
  'Free-text answer to "Who would you like to meet?". Admin-visible only; stripped from /registrations/my, never sent to Razorpay.';
