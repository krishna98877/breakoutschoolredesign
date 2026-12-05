-- 040: make the October 21 pass prices/capacities authoritative.
-- Run after 028 (ticket types) and 036 (October event seed).
-- This intentionally updates an already-created October row; 036 is insert-only.

begin;

-- Migration 028 was not applied in this database, so create the tier table
-- here before seeding the two October passes.
create table if not exists public.event_ticket_types (
  id uuid primary key default gen_random_uuid(),
  event_id uuid not null references public.events(id) on delete restrict,
  slug text not null,
  name text not null,
  description text,
  price_inr integer not null check (price_inr >= 0),
  capacity integer not null check (capacity > 0),
  quantity_sold integer not null default 0,
  status text not null default 'active' check (status in ('active', 'inactive')),
  is_default boolean not null default false,
  sort_order integer not null default 0,
  legacy_event_id uuid references public.events(id) on delete restrict,
  created_at timestamptz not null default now(),
  unique (event_id, slug)
);

create index if not exists idx_event_ticket_types_event
  on public.event_ticket_types (event_id, sort_order);

update public.events
set price_inr = 750,
    capacity = 20
where slug = 'oct-21-networking';

insert into public.event_ticket_types
  (event_id, slug, name, description, price_inr, capacity, status, is_default, sort_order)
select e.id, v.slug, v.name, v.description, v.price_inr, v.capacity,
       'active', v.is_default, v.sort_order
from public.events e
cross join (values
  ('unlisted', 'The Unlisted', 'Standard pass — curated room, open networking.', 750, 10, true, 1),
  ('private-group', 'Private Network Group', 'Small-group pass for the same evening — closed circle.', 999, 10, false, 2)
) as v(slug, name, description, price_inr, capacity, is_default, sort_order)
where e.slug = 'oct-21-networking'
on conflict (event_id, slug) do update
set name = excluded.name,
    description = excluded.description,
    price_inr = excluded.price_inr,
    capacity = excluded.capacity,
    status = excluded.status,
    is_default = excluded.is_default,
    sort_order = excluded.sort_order;

commit;
