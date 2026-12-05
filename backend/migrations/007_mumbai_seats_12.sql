    -- 007: Mumbai networking event — lower seat inventory from 15 to 12.
    --
    -- The events/seats rows in Supabase are the source of truth and override the
    -- code defaults, so this must be run manually in the Supabase SQL editor
    -- (same as 001-006) or the live site keeps serving the old total of 15.
    --
    -- 3 seats were booked separately, outside the site's payment flow, so they're
    -- pulled out of inventory entirely rather than reserved against it. `reserved`
    -- is left untouched (unlike 006) — it already reflects real Razorpay payments,
    -- and the remaining seats should keep filling normally as people pay.

    update public.events
    set capacity = 11
    where slug = 'mumbai-networking';

    update public.seats
    set total = 11
    where event_slug = 'mumbai-networking';
