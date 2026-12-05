-- 043: reconcile the legacy seat row after reducing the October event to 10 seats.
-- Keep reserved seats intact; only the stale inventory ceiling is corrected.

update public.seats
set total = 10
where event_slug = 'oct-21-networking';
