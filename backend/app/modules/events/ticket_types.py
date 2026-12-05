"""Ticket tiers, slug aliases and schema capability probing.

Everything here reads the database and nothing writes to it. The database is
the single source of truth for which events exist, what they cost and how many
seats are left — the frontend keeps no independent copy.

Schema-capability probing exists so the SAME code runs before and after
migrations 027-034 are applied. PostgREST answers 400 (unknown column) or 404
(unknown table) while the schema is still the old one; we cache the probe for
the life of the process so we pay for it at most once per capability. That is
what makes a rollback (dropping the new columns) a code-compatible event.
"""

from __future__ import annotations

from app.database.supabase import client

# None = not probed yet, True/False = cached answer.
_CAPABILITIES: dict[str, bool | None] = {
    "lifecycle": None,  # events.lifecycle / starts_at / venue / ...
    "ticket_types": None,  # event_ticket_types table
    "slug_aliases": None,  # event_slug_aliases table
    "ticket_type_links": None,  # registrations.ticket_type_id
}


def reset_capabilities() -> None:
    """Test hook: forget cached probes so a changed schema is re-detected."""
    for key in _CAPABILITIES:
        _CAPABILITIES[key] = None


def capabilities() -> dict[str, bool]:
    answers: dict[str, bool] = {}
    for key in list(_CAPABILITIES):
        answers[key] = _capability(key)
    return answers


def _capability(key: str) -> bool:
    cached = _CAPABILITIES[key]
    if cached is not None:
        return cached

    probes = {
        "lifecycle": ("GET", "/events", {"select": "lifecycle", "limit": "1"}),
        "ticket_types": ("GET", "/event_ticket_types", {"select": "id", "limit": "1"}),
        "slug_aliases": ("GET", "/event_slug_aliases", {"select": "slug", "limit": "1"}),
        "ticket_type_links": ("GET", "/registrations", {"select": "ticket_type_id", "limit": "1"}),
    }
    method, url, params = probes[key]
    try:
        resp = client.request(method, url, params=params)
        ok = resp.status_code < 400
    except Exception:
        ok = False
    _CAPABILITIES[key] = ok
    return ok


# ─────────────────────────────────────────────────────────────────────────────
# Slug aliases: /events/bandra and /events/bandra-private both resolve to the
# canonical Bandra event without renaming a single historical row.
# ─────────────────────────────────────────────────────────────────────────────

def find_alias(slug: str) -> dict | None:
    if not _capability("slug_aliases"):
        return None
    resp = client.request(
        "GET", "/event_slug_aliases",
        params={"slug": f"eq.{slug}", "select": "*", "limit": "1"},
    )
    if resp.status_code >= 400 or not resp.json():
        return None
    return resp.json()[0]


# ─────────────────────────────────────────────────────────────────────────────
# Ticket tiers
# ─────────────────────────────────────────────────────────────────────────────

def list_tiers(event_id: str) -> list[dict]:
    """Active tiers for an event, ordered. Empty before migration 028 runs."""
    if not _capability("ticket_types") or not event_id:
        return []
    resp = client.request(
        "GET", "/event_ticket_types",
        params={"event_id": f"eq.{event_id}", "select": "*", "order": "sort_order.asc"},
    )
    if resp.status_code >= 400:
        return []
    return [row for row in resp.json() if row.get("status", "active") == "active"]


def get_tier(tier_id: str) -> dict | None:
    if not _capability("ticket_types") or not tier_id:
        return None
    resp = client.request(
        "GET", "/event_ticket_types",
        params={"id": f"eq.{tier_id}", "select": "*", "limit": "1"},
    )
    if resp.status_code >= 400 or not resp.json():
        return None
    return resp.json()[0]


def _fetch_registrations(event_ids: list[str]) -> list[dict]:
    """Registrations for the given events — the business fact behind stock.

    One request per event id (counts here are tens of rows, never thousands).
    """
    rows: list[dict] = []
    select = "event_id,ticket_type_id" if _capability("ticket_type_links") else "event_id"
    for event_id in event_ids:
        if not event_id:
            continue
        resp = client.request(
            "GET", "/registrations",
            params={"event_id": f"eq.{event_id}", "select": select},
        )
        if resp.status_code < 400:
            rows.extend(resp.json())
    return rows


def _attributed_sales(tier_rows: list[dict], regs: list[dict]) -> dict[str, int]:
    """Distribute registrations across tiers without rewriting any row.

    Rules (documented, because this is where the seat-count bugs came from):
      * a registration tagged with ticket_type_id counts for that tier
      * an untagged registration on the event counts for the event's DEFAULT
        tier (all purchases made before ticket types existed)
      * an untagged registration on a tier's legacy_event_id counts for that
        tier (historical bandra-private buyers, whose rows stay untouched)
    """
    by_id = {row["id"]: row for row in tier_rows}
    default_id = next((row["id"] for row in tier_rows if row.get("is_default")), None)
    legacy_to_tier = {
        row["legacy_event_id"]: row["id"]
        for row in tier_rows
        if row.get("legacy_event_id")
    }
    sales = {row["id"]: 0 for row in tier_rows}

    for reg in regs:
        reg_event = reg.get("event_id")
        tagged = reg.get("ticket_type_id")
        if tagged and tagged in by_id:
            sales[tagged] += 1
            continue
        if reg_event in legacy_to_tier:
            sales[legacy_to_tier[reg_event]] += 1
            continue
        if not tagged and default_id:
            # Untagged row on this event itself → default tier.
            # (Skipped when it already landed above via a legacy event match.)
            tier_event = by_id[default_id].get("event_id")
            if reg_event == tier_event:
                sales[default_id] += 1
    return sales


def _build_tier_dtos(tiers: list[dict], regs: list[dict]) -> list[dict]:
    sales = _attributed_sales(tiers, regs)

    out = []
    for tier in tiers:
        capacity = int(tier.get("capacity") or 0)
        sold = int(sales.get(tier["id"], 0))
        # Never report negative stock, and never claim more sold than capacity
        # unless registrations genuinely exceed it (then remaining is 0).
        remaining = max(0, capacity - sold)
        out.append({
            "id": tier["id"],
            "slug": tier["slug"],
            "name": tier["name"],
            "description": tier.get("description") or "",
            "price_inr": int(tier.get("price_inr") or 0),
            "capacity": capacity,
            "sold": sold,
            "remaining": remaining,
            "status": tier.get("status", "active"),
            "is_default": bool(tier.get("is_default")),
            "sort_order": int(tier.get("sort_order") or 0),
        })
    return out


def tiers_with_stock(event_id: str) -> list[dict]:
    """Tiers enriched with `sold` / `remaining`, derived from registrations.

    seats.reserved is deliberately NOT consulted: the audit found it drifted
    (bandra-private reserved=20 against capacity=6). registrations are the
    business fact, exactly as required by the inventory plan.
    """
    tiers = list_tiers(event_id)
    if not tiers:
        return []

    legacy_ids = [row["legacy_event_id"] for row in tiers if row.get("legacy_event_id")]
    regs = _fetch_registrations(list(dict.fromkeys([event_id, *legacy_ids])))
    return _build_tier_dtos(tiers, regs)


def tiers_with_stock_bulk(event_ids: list[str]) -> dict[str, list[dict]]:
    """Batch-load tiers + registration stock across multiple events in O(1)
    Supabase round-trips instead of N*2 sequential calls in list_public_events.
    """
    clean_ids = [eid for eid in dict.fromkeys(event_ids) if eid]
    if not clean_ids:
        return {}
    if len(clean_ids) == 1:
        return {clean_ids[0]: tiers_with_stock(clean_ids[0])}
    if not _capability("ticket_types"):
        return {}

    tiers_resp = client.request(
        "GET",
        "/event_ticket_types",
        params={"select": "*", "order": "sort_order.asc"},
    )
    if tiers_resp.status_code >= 400:
        return {}

    id_set = set(clean_ids)
    tiers_by_event: dict[str, list[dict]] = {eid: [] for eid in clean_ids}
    relevant_event_ids: set[str] = set(clean_ids)
    for row in tiers_resp.json():
        eid = row.get("event_id")
        if eid in id_set and row.get("status", "active") == "active":
            tiers_by_event[eid].append(row)
            if row.get("legacy_event_id"):
                relevant_event_ids.add(row["legacy_event_id"])

    if not any(tiers_by_event.values()):
        return {eid: [] for eid in clean_ids}

    select = "event_id,ticket_type_id" if _capability("ticket_type_links") else "event_id"
    regs_resp = client.request("GET", "/registrations", params={"select": select})
    regs_by_event: dict[str, list[dict]] = {}
    if regs_resp.status_code < 400:
        for reg in regs_resp.json():
            reid = reg.get("event_id")
            if reid in relevant_event_ids:
                regs_by_event.setdefault(reid, []).append(reg)

    out: dict[str, list[dict]] = {}
    for eid in clean_ids:
        event_tiers = tiers_by_event[eid]
        if not event_tiers:
            out[eid] = []
            continue
        needed_ids = [eid, *(row["legacy_event_id"] for row in event_tiers if row.get("legacy_event_id"))]
        event_regs: list[dict] = []
        for nid in dict.fromkeys(needed_ids):
            event_regs.extend(regs_by_event.get(nid, ()))
        out[eid] = _build_tier_dtos(event_tiers, event_regs)
    return out


def synthetic_tier(event: dict, seats: dict | None = None) -> dict:
    """Pre-migration fallback: the event row itself is the single tier.

    Keeps the API shape identical before migration 028 exists, so the frontend
    never needs a special "no tiers yet" code path.
    """
    seats = seats or {}
    capacity = int(event.get("capacity") or seats.get("total") or 0)
    remaining = int(seats.get("remaining") if seats.get("remaining") is not None else capacity)
    return {
        "id": None,
        "slug": "standard",
        "name": "Standard",
        "description": "",
        "price_inr": int(event.get("price_inr") or 0),
        "capacity": capacity,
        "sold": max(0, capacity - remaining),
        "remaining": max(0, remaining),
        "status": "active",
        "is_default": True,
        "sort_order": 1,
    }


def resolve_tier(event: dict, tiers: list[dict], *, tier_id: str | None = None,
                 tier_slug: str | None = None) -> dict | None:
    """Pick the tier a request is for.

    Order: explicit id > explicit slug > alias hint > default tier.
    Returns None when the event has no tiers at all (caller uses the event row).
    """
    if not tiers:
        return None
    if tier_id:
        for tier in tiers:
            if tier["id"] == tier_id:
                return tier
        return None
    if tier_slug:
        for tier in tiers:
            if tier["slug"] == tier_slug:
                return tier
        return None
    for tier in tiers:
        if tier["is_default"]:
            return tier
    return tiers[0]
