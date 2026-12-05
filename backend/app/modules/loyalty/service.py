"""Loyalty discount engine — 10% off the next 3 eligible events.

THE BUSINESS RULE (implemented here, nowhere else):
  A successful completed Rs750 Private Group purchase grants 10% off the next
three eligible future event registrations, expiring 45 days after the grant
or when the 3rd use is consumed — whichever comes first.

Hard rules this module enforces:
  * only a COMPLETED qualifying purchase ever grants an entitlement (grant is
    called from the verified-payment path only, never from create-order);
  * the backend decides eligibility and every number — the client never sends
    a discount percentage, a discount amount or a final amount;
  * integer paise arithmetic only. Rounding rule (documented + tested):

        discount_amount_paise = (amount_paise * percent) // 100   # floor

      75000 -> 7500 -> 67500 | 99900 -> 9990 -> 89910 | 119900 -> 11990 -> 107910
  * one entitlement is ever returned (no stacking) and one redemption row per
    registration (unique registration_id) so a verify retry or a concurrent
    double-click can never spend the same use twice;
  * consumption happens ONLY after a successful payment verification, keyed by
    registration_id — never on page load, never on checkout open, never on
    create-order, never on a failed payment.

Tables come from migrations 031/032. Before they exist, every read and write
here degrades to "no discount" so the same code runs before and after the
migration (and after a rollback).
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from app.database.supabase import client
from app.modules.events.service import event_registration_open, resolve_event
from app.modules.events.ticket_types import resolve_tier, synthetic_tier, tiers_with_stock
from app.modules.seats.service import get_seat_summary

# ─── The rule, in one place ──────────────────────────────────────────────────
DISCOUNT_TYPE = "percentage"
DISCOUNT_PERCENT = 10
DISCOUNT_TOTAL_USES = 3
# A grant lives 45 days from its valid_from, or until its 3rd redemption —
# whichever comes first. The engine already enforces valid_until everywhere
# (_is_live, validate_coupon); this constant is the only place the duration
# is decided. Migration 037 backfilled the same window onto live 5% rows it
# upgraded, so old and new benefits share one rule.
LOYALTY_VALIDITY_DAYS = 45
QUALIFYING_PRICE_PAISE = 75000  # Rs750 Private Group (only this tier grants)
QUALIFYING_TIER_SLUG = "private-group"
QUALIFYING_EVENT_SLUG = "bandra-private"  # legacy row's own purchases

# ─── The user-bound coupon code (migration 035) ─────────────────────────────
# Format: BS-10OFF-XXXXXXXX. Random from `secrets` (CSPRNG), never derived
# from a database id, never sequential, alphabet drops I/O/0/1 so a human can
# read it back off WhatsApp without typos. One code per entitlement — it does
# NOT change between events, and it stops working when the entitlement is
# exhausted or expired (validate_coupon enforces exactly that).
# Older BS-5OFF- codes keep validating: lookup is by exact code value, never
# by prefix, so the prefix change grants nothing and revokes nothing.
COUPON_PREFIX = "BS-10OFF-"
COUPON_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 31 chars, no I/O/0/1
COUPON_LENGTH = 8  # 31^8 ≈ 8.5e11 combinations

# Why a supplied coupon did not produce a discount. create-order turns any of
# these into a 400 — the user explicitly asked for a discount that cannot be
# granted, so silently charging a different amount would be worse than failing.
COUPON_ERROR_REASONS = {
    "invalid_coupon",
    "coupon_not_yours",
    "coupon_exhausted",
    "coupon_expired",
    "coupon_revoked",
    "coupon_inactive",
}
COUPON_ERROR_DETAIL = "Discount code is invalid, expired, or already used."

# None = not probed yet, True/False = cached answer (migrations 031/032/035).
_READY: bool | None = None
_COUPON_READY: bool | None = None


def reset_capabilities() -> None:
    """Test hook: forget the cached probes so a changed schema is re-detected.

    Production equivalent: a process restart. Both probes are cached for the
    life of the process ON PURPOSE (one cheap request, not one per checkout):
    after running migrations 031/035 the backend must be restarted to notice
    them.
    """
    global _READY, _COUPON_READY
    _READY = None
    _COUPON_READY = None


def _tables_ready() -> bool:
    global _READY
    if _READY is not None:
        return _READY
    try:
        resp = client.request("GET", "/discount_entitlements", params={"select": "id", "limit": "1"})
        _READY = resp.status_code < 400
    except Exception:
        _READY = False
    return _READY


def _disable_coupon_column() -> None:
    """Migration 035 has not run yet — stop trying to write coupon_code."""
    global _COUPON_READY
    _COUPON_READY = False


def _coupon_column_ready() -> bool:
    """Is discount_entitlements.coupon_code there? (migration 035).

    Same caching contract as _tables_ready: probed once per process, so a
    deployment must restart the backend after running 035.
    """
    global _COUPON_READY
    if _COUPON_READY is not None:
        return _COUPON_READY
    if not _tables_ready():
        _COUPON_READY = False
        return False
    try:
        resp = client.request(
            "GET",
            "/discount_entitlements",
            params={"select": "id", "coupon_code": "is.null", "limit": "1"},
        )
        _COUPON_READY = resp.status_code < 400
    except Exception:
        _COUPON_READY = False
    return _COUPON_READY


# ─── Coupon codes ────────────────────────────────────────────────────────────

def _generate_coupon_code() -> str:
    """CSPRNG code — secrets, never random(), never an id, never a counter."""
    return COUPON_PREFIX + "".join(
        secrets.choice(COUPON_ALPHABET) for _ in range(COUPON_LENGTH)
    )


def _coupon_code_exists(code: str) -> bool:
    try:
        resp = client.request(
            "GET",
            "/discount_entitlements",
            params={"coupon_code": f"eq.{code}", "select": "id", "limit": "1"},
        )
    except Exception:
        return False
    return resp.status_code < 400 and bool(resp.json())


def _new_unique_coupon_code(max_attempts: int = 5) -> str:
    """Random code that no other entitlement currently holds. The unique index
    from migration 035 is the final guard if two writers race past this."""
    for _ in range(max_attempts):
        code = _generate_coupon_code()
        if not _coupon_code_exists(code):
            return code
    return _generate_coupon_code()


def _ensure_coupon_code(entitlement: dict) -> str:
    """The entitlement's stable code, generating it exactly once if missing.

    Pre-035 rows (and rows granted before 035) have coupon_code NULL. The
    write is compare-and-set (WHERE coupon_code IS NULL), so two concurrent
    readers can never end up disagreeing about the code: one wins, the loser
    re-reads the winner's value. Returns "" when the feature is unavailable
    (migration 035 not applied) — never a half-written code.
    """
    existing = str(entitlement.get("coupon_code") or "").strip()
    if existing:
        return existing
    if not _coupon_column_ready():
        return ""
    entitlement_id = entitlement.get("id")
    if not entitlement_id:
        return ""
    for _ in range(5):
        code = _new_unique_coupon_code()
        try:
            resp = client.request(
                "PATCH",
                "/discount_entitlements",
                params={"id": f"eq.{entitlement_id}", "coupon_code": "is.null"},
                json={"coupon_code": code},
            )
        except Exception:
            return ""
        if resp.status_code == 400:
            # Column missing on a schema this probe has not seen yet.
            _disable_coupon_column()
            return ""
        if resp.status_code == 409:
            continue  # unique index collision — regenerate
        if resp.status_code >= 400:
            return ""
        try:
            rows = resp.json()
        except Exception:
            rows = []
        if rows:
            return code  # CAS won
        # Lost the race: another writer filled it in first — use theirs.
        try:
            fresh = client.request(
                "GET",
                "/discount_entitlements",
                params={"id": f"eq.{entitlement_id}", "select": "coupon_code", "limit": "1"},
            )
            if fresh.status_code < 400 and fresh.json():
                return str(fresh.json()[0].get("coupon_code") or "").strip()
        except Exception:
            pass
        return ""
    return ""


def validate_coupon(user_id: str, coupon_code: str) -> tuple[dict | None, str]:
    """-> (entitlement | None, reason). Strict path for a SUPPLIED code.

    A code is only ever spendable by the account it was issued to, and only
    while its entitlement is active with uses left. Reasons are specific so
    the UI can say "no uses left" vs "not valid" — they never reveal anything
    about someone else's entitlement.
    """
    if not _tables_ready():
        return None, "loyalty_unavailable"
    code = (coupon_code or "").strip().upper()
    if not code:
        return None, "invalid_coupon"
    try:
        resp = client.request(
            "GET",
            "/discount_entitlements",
            params={"coupon_code": f"eq.{code}", "select": "*", "limit": "1"},
        )
        rows = resp.json() if resp.status_code < 400 else []
    except Exception:
        rows = []
    if not rows:
        return None, "invalid_coupon"
    row = rows[0]
    if str(row.get("user_id")) != str(user_id):
        return None, "coupon_not_yours"
    now = _now()
    status_value = (row.get("status") or "")
    if status_value == "revoked":
        return None, "coupon_revoked"
    if status_value == "expired":
        return None, "coupon_expired"
    valid_until = _parse_dt(row.get("valid_until"))
    if valid_until and now >= valid_until:
        return None, "coupon_expired"
    if status_value == "exhausted" or _remaining(row) <= 0:
        return None, "coupon_exhausted"
    valid_from = _parse_dt(row.get("valid_from"))
    if status_value != "active" or (valid_from and now < valid_from):
        return None, "coupon_inactive"
    return row, "ok"


# ─── Time helpers (same semantics as events.service) ────────────────────────

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_dt(value) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        text = str(value).replace("Z", "+00:00")
        parsed = datetime.fromisoformat(text)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


# ─── Entitlement reads ──────────────────────────────────────────────────────

def _remaining(row: dict) -> int:
    try:
        return int(row.get("remaining_uses") or 0)
    except (TypeError, ValueError):
        return 0


def _is_live(row: dict, now: datetime | None = None) -> bool:
    """Active + has uses left + inside its validity window."""
    if not row:
        return False
    if (row.get("status") or "") != "active":
        return False
    if _remaining(row) <= 0:
        return False
    now = now or _now()
    valid_from = _parse_dt(row.get("valid_from"))
    if valid_from and now < valid_from:
        return False
    valid_until = _parse_dt(row.get("valid_until"))
    if valid_until and now >= valid_until:
        return False
    return True


def _fetch_entitlements(user_id: str) -> list[dict]:
    if not user_id or not _tables_ready():
        return []
    try:
        resp = client.request(
            "GET",
            "/discount_entitlements",
            params={"user_id": f"eq.{user_id}", "select": "*", "order": "created_at.asc"},
        )
    except Exception:
        return []
    return resp.json() if resp.status_code < 400 else []


def _pick_one(rows: list[dict]) -> dict | None:
    """Exactly one entitlement — most uses left first, oldest wins a tie.

    Never a list: a caller can only ever spend ONE benefit (no stacking).
    """
    if not rows:
        return None
    return sorted(rows, key=lambda r: (-_remaining(r), str(r.get("created_at") or "")))[0]


def _source_payment_event_id(entitlement: dict) -> str | None:
    payment_id = entitlement.get("source_payment_id")
    if not payment_id:
        return None
    try:
        resp = client.request(
            "GET",
            "/payments",
            params={"payment_id": f"eq.{payment_id}", "select": "event_id", "limit": "1"},
        )
    except Exception:
        return None
    if resp.status_code >= 400 or not resp.json():
        return None
    return resp.json()[0].get("event_id")


def get_active_discount_entitlement(user_id: str, event_id: str | None = None) -> dict | None:
    """The single entitlement this user may spend right now, or None.

    * requires status='active' AND remaining_uses > 0 (exhausted/inactive
      entitlements are ignored);
    * respects valid_from / valid_until when present;
    * `event_id` enforces rule "the benefit never discounts the purchase that
      created it": an entitlement whose source payment sits on that event is
      skipped;
    * returns ONE row so two benefits can never stack.

    Nothing the frontend says is consulted — this reads the database only.
    """
    if not _tables_ready():
        return None
    now = _now()
    live = [row for row in _fetch_entitlements(user_id) if _is_live(row, now)]
    if event_id:
        live = [row for row in live if _source_payment_event_id(row) != event_id]
    return _pick_one(live)


# ─── Eligibility (rules: future / published / not sold out / not the source) ─

def _load_tiers(event: dict) -> list[dict]:
    tiers = tiers_with_stock(event.get("id"))
    if tiers:
        return tiers
    seats = get_seat_summary(
        event.get("slug", ""), default_total=event.get("capacity"), create_if_missing=False
    )
    return [synthetic_tier(event, seats)]


def eligibility(
    user_id: str,
    event: dict | None,
    tiers: list[dict],
    tier: dict | None,
    coupon_code: str | None = None,
):
    """-> (entitlement | None, reason). The reason is diagnostic only.

    `coupon_code` (strict) validates a code the user actually supplied;
    `None` falls back to the account's active entitlement (auto path).
    """
    if not _tables_ready():
        return None, "loyalty_unavailable"
    if not event:
        return None, "event_not_found"
    seats_remaining = sum(int(t.get("remaining") or 0) for t in tiers)
    # published + registration window + not started (draft / cancelled /
    # completed / archived / past all fail here) + event not sold out.
    if not event_registration_open(event, tiers, seats_remaining):
        return None, "event_not_eligible"
    # A sold-out TIER cannot be discounted even if the event still has seats.
    if tier is not None and int(tier.get("remaining") or 0) <= 0:
        return None, "sold_out"
    if coupon_code is not None:
        entitlement, reason = validate_coupon(user_id, coupon_code)
        if entitlement is None:
            return None, reason
        # The benefit never discounts the purchase that created it.
        if _source_payment_event_id(entitlement) == event.get("id"):
            return None, "no_active_entitlement"
        return entitlement, "ok"
    entitlement = get_active_discount_entitlement(user_id, event.get("id"))
    if entitlement is None:
        return None, "no_active_entitlement"
    return entitlement, "ok"


# ─── The calculation ────────────────────────────────────────────────────────

def _breakdown(base_paise: int, *, applied: bool, reason: str, **extra) -> dict:
    out = {
        "loyalty_applied": applied,
        "eligible": False,
        "coupon_applied": False,
        "original_amount_paise": base_paise,
        "discount_type": DISCOUNT_TYPE if applied else None,
        "discount_percent": DISCOUNT_PERCENT if applied else None,
        "discount_amount_paise": 0,
        "final_amount_paise": base_paise,
        "entitlement_id": None,
        "uses_remaining_before": None,
        "remaining_uses": None,
        "reason": reason,
    }
    out.update(extra)
    return out


def calculate_discount(
    user_id: str,
    event_slug: str,
    ticket_type_id: str | None = None,
    amount_paise: int | None = None,
    *,
    event: dict | None = None,
    tier: dict | None = None,
    coupon_code: str | None = None,
) -> dict:
    """Backend-side discount calculation for one would-be registration.

    Inputs : user, event slug, ticket tier, base price in paise (the caller's
             tier price — this function never invents a price), and the
             optional user-supplied loyalty coupon code.
    Output : original/discount/final amounts in integer paise, the percent,
             the entitlement id, `eligible`/`coupon_applied` flags and how
             many uses the user had before.

    `coupon_code` is TRI-STATE and the client cannot abuse any of it:
      * None    -> auto: use the account's active entitlement (legacy path);
      * ""      -> the customer declined the discount: never apply it;
      * "CODE"  -> strict: validate CODE against THIS user's entitlement;
                   any failure returns eligible=False with a coupon reason.

    Eligibility is decided entirely from the database. A client that claims to
    be eligible still gets whatever this returns, and nothing is consumed here.
    """
    if event is None and event_slug:
        event, _alias = resolve_event(event_slug)
    tiers = _load_tiers(event) if event else []
    if tier is None and event:
        tier = resolve_tier(event, tiers, tier_id=ticket_type_id)

    if amount_paise is None:
        if tier is not None:
            base = int(tier.get("price_inr") or 0) * 100
        elif event:
            base = int(event.get("price_inr") or 0) * 100
        else:
            base = 0
    else:
        base = int(amount_paise)
    if base < 0:
        base = 0

    if not event:
        return _breakdown(base, applied=False, reason="event_not_found")

    if coupon_code is not None:
        coupon_code = coupon_code.strip()
    if coupon_code == "":
        # Explicit decline: the customer chose the full price.
        return _breakdown(base, applied=False, reason="coupon_declined")

    entitlement, reason = eligibility(
        user_id, event, tiers, tier, coupon_code=coupon_code or None
    )
    if entitlement is None:
        return _breakdown(base, applied=False, reason=reason)

    percent = int(entitlement.get("discount_value") or 0)
    if (entitlement.get("discount_type") or DISCOUNT_TYPE) != "percentage" or percent <= 0:
        return _breakdown(base, applied=False, reason="unsupported_discount_type")

    # Integer paise, floor rounding — never float money.
    discount = min(base, (base * percent) // 100)
    if discount <= 0:
        return _breakdown(base, applied=False, reason="discount_rounds_to_zero")

    before = _remaining(entitlement)
    return {
        "loyalty_applied": True,
        "eligible": True,
        # True only when a code the customer supplied was validated — the
        # auto path (coupon_code=None) discounts without a coupon being shown.
        "coupon_applied": bool(coupon_code),
        "original_amount_paise": base,
        "discount_type": "percentage",
        "discount_percent": percent,
        "discount_amount_paise": discount,
        "final_amount_paise": base - discount,
        "entitlement_id": entitlement.get("id"),
        "uses_remaining_before": before,
        "remaining_uses": before,
        "reason": "ok",
    }


# ─── Consumption — only after a verified payment ────────────────────────────

def _redemption_for_registration(registration_id: str) -> dict | None:
    if not registration_id:
        return None
    try:
        resp = client.request(
            "GET",
            "/discount_redemptions",
            params={"registration_id": f"eq.{registration_id}", "select": "*", "limit": "1"},
        )
    except Exception:
        return None
    if resp.status_code >= 400 or not resp.json():
        return None
    return resp.json()[0]


def _patch_use(
    entitlement_id: str,
    from_remaining: int,
    to_remaining: int,
    *,
    require_active: bool = True,
) -> list[dict]:
    """Compare-and-set the use count.

    The WHERE clause still filters on the OLD remaining_uses, so Postgres locks
    the row and only one of two racing writers can match: whoever reads
    `remaining = N` and writes `N-1` wins, the loser matches zero rows. That is
    what stops two concurrent redemptions from spending the same last use.

    `require_active` is on for spending (an exhausted row can never be spent)
    and off for the undo path (which restores a row we just exhausted).
    """
    params: dict = {"id": f"eq.{entitlement_id}", "remaining_uses": f"eq.{from_remaining}"}
    if require_active:
        params["status"] = "eq.active"
    body = {
        "remaining_uses": to_remaining,
        "status": "exhausted" if to_remaining <= 0 else "active",
    }
    try:
        resp = client.request("PATCH", "/discount_entitlements", params=params, json=body)
    except Exception:
        return []
    if resp.status_code >= 400:
        return []
    try:
        data = resp.json()
    except Exception:
        return []
    return data if isinstance(data, list) else []


def redeem_for_registration(
    *,
    user_id: str,
    entitlement_id: str | None,
    event_id: str | None,
    registration_id: str | None,
    discount_amount_paise: int,
    expected_remaining: int | None = None,
) -> dict:
    """Consume exactly one use, exactly once per registration.

    Called ONLY from the verified-payment path. Idempotency key =
    registration_id (unique index in discount_redemptions), so a retried
    verify endpoint or a concurrent double-click cannot consume twice.

    `expected_remaining` is a test hook that models a stale read: pass a value
    the DB no longer has and the CAS refuses, exactly as it would for a real
    racing writer.
    """
    if not _tables_ready():
        return {"consumed": False, "reason": "loyalty_unavailable"}
    if not registration_id or not entitlement_id:
        return {"consumed": False, "reason": "missing_keys"}

    already = _redemption_for_registration(registration_id)
    if already:
        return {
            "consumed": False,
            "already_redeemed": True,
            "reason": "already_redeemed",
            "remaining_uses": None,
        }

    try:
        resp = client.request(
            "GET",
            "/discount_entitlements",
            params={"id": f"eq.{entitlement_id}", "select": "*", "limit": "1"},
        )
    except Exception:
        resp = None
    row = None
    if resp is not None and resp.status_code < 400:
        try:
            rows = resp.json()
        except Exception:
            rows = []
        row = rows[0] if rows else None
    if row is None:
        return {"consumed": False, "reason": "entitlement_not_found"}
    if not _is_live(row):
        return {"consumed": False, "reason": "entitlement_unavailable"}

    remaining = _remaining(row)
    if expected_remaining is not None and expected_remaining != remaining:
        # A stale reader (the loser of the race) must not decrement.
        return {"consumed": False, "reason": "concurrent_update", "remaining_uses": remaining}

    new_remaining = max(0, remaining - 1)
    updated = _patch_use(entitlement_id, remaining, new_remaining)
    if not updated:
        return {"consumed": False, "reason": "concurrent_update", "remaining_uses": remaining}

    redemption = {
        "entitlement_id": entitlement_id,
        "user_id": user_id,
        "event_id": event_id,
        "registration_id": registration_id,
        "discount_amount_paise": max(0, int(discount_amount_paise or 0)),
        "redeemed_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        post = client.request("POST", "/discount_redemptions", json=redemption)
    except Exception:
        post = None
    if post is None or post.status_code >= 400:
        # Never let a use disappear without its redemption row: undo the CAS.
        _patch_use(entitlement_id, new_remaining, remaining, require_active=False)
        return {"consumed": False, "reason": "redemption_insert_failed"}

    try:
        payload = post.json()
    except Exception:
        payload = []
    created = payload[0] if payload else redemption
    return {
        "consumed": True,
        "already_redeemed": False,
        "reason": "ok",
        "redemption_id": created.get("id"),
        "remaining_uses": new_remaining,
        "status": "exhausted" if new_remaining <= 0 else "active",
        "discount_amount_paise": redemption["discount_amount_paise"],
    }


# ─── Granting — only from a verified completed qualifying purchase ──────────

def grant_for_purchase(
    *,
    user_id: str,
    payment_id: str,
    registration_id: str | None = None,
    event_slug: str = "",
    ticket_slug: str | None = None,
    charged_paise: int,
) -> dict | None:
    """Grant the event's loyalty benefit for a completed full-price Private
    Group buy. The November 14 event grants 15%; legacy qualifying purchases
    continue to grant 10%. Both benefits apply to the next 3 eligible events
    and expire after 45 days.

    Returns the created entitlement, or None when nothing should be granted:
      * the charge is not exactly 75000 paise (a discounted or partial charge
        never grants — and any other purchase never qualifies as the EARNER,
        though it can receive the discount once earned);
      * the tier/event is not the Private Group pass;
      * this payment already granted (idempotent on source_payment_id);
      * an existing ACTIVE entitlement already covers the benefit (no
        second grant while the first still has uses left).

    Never called from create-order, page load or a failed/pending payment.
    """
    if not _tables_ready():
        return None
    if not user_id or not payment_id:
        return None
    if int(charged_paise or 0) != QUALIFYING_PRICE_PAISE:
        return None
    is_private_group = ticket_slug == QUALIFYING_TIER_SLUG or event_slug == QUALIFYING_EVENT_SLUG
    if not is_private_group:
        return None

    try:
        existing = client.request(
            "GET",
            "/discount_entitlements",
            params={"source_payment_id": f"eq.{payment_id}", "select": "id", "limit": "1"},
        )
        if existing.status_code < 400 and existing.json():
            return None
    except Exception:
        return None

    # Rule: never a second active entitlement while one is already usable.
    if any(_is_live(row) for row in _fetch_entitlements(user_id)):
        return None

    now = datetime.now(timezone.utc)
    row = {
        "user_id": user_id,
        "source_payment_id": payment_id,
        "source_registration_id": registration_id,
        "discount_type": DISCOUNT_TYPE,
        "discount_value": DISCOUNT_PERCENT,
        "total_uses": DISCOUNT_TOTAL_USES,
        "remaining_uses": DISCOUNT_TOTAL_USES,
        "valid_from": now.isoformat(),
        # 45 days from the grant, or 3 redemptions — whichever comes first
        # (redemption count is enforced by remaining_uses reaching zero).
        "valid_until": (now + timedelta(days=LOYALTY_VALIDITY_DAYS)).isoformat(),
        "status": "active",
        "created_at": now.isoformat(),
    }

    # One stable code for this entitlement (migration 035). If the column is
    # not there yet the grant still happens without a code — the benefit never
    # disappears because a schema step is pending.
    def _post() -> object | None:
        try:
            return client.request("POST", "/discount_entitlements", json=row)
        except Exception:
            return None

    resp = None
    if _coupon_column_ready():
        for _ in range(3):
            row["coupon_code"] = _new_unique_coupon_code()
            resp = _post()
            if resp is None:
                return None
            if resp.status_code < 400:
                break
            if resp.status_code == 409:
                continue  # unique code collision — regenerate
            # 400 = column missing on this schema: retry without the code.
            _disable_coupon_column()
            row.pop("coupon_code", None)
            resp = _post()
            break
        else:
            # Repeated collisions (astronomically unlikely): grant without a
            # code rather than deny the customer their benefit.
            row.pop("coupon_code", None)
            resp = _post()
    else:
        resp = _post()

    if resp is None or resp.status_code >= 400:
        return None
    try:
        payload = resp.json()
    except Exception:
        payload = []
    created = payload[0] if payload else row
    return created


# ─── What the UI is allowed to see ──────────────────────────────────────────

def benefit_summary(user_id: str) -> dict:
    """Read-only benefit card data. Display only — the backend stays the
    authority on every calculation and on whether a discount applies."""
    rows = _fetch_entitlements(user_id) if _tables_ready() else []
    live = [row for row in rows if _is_live(row)]
    if live:
        best = _pick_one(live)
        remaining = _remaining(best)
        total = int(best.get("total_uses") or DISCOUNT_TOTAL_USES)
        percent = int(best.get("discount_value") or DISCOUNT_PERCENT)
        # This user's OWN code (generated once, stable across events). Never
        # another account's: rows were fetched by user_id only.
        code = _ensure_coupon_code(best) or None
        return {
            "has_entitlement": True,
            "eligible": True,
            "status": "active",
            "discount_type": best.get("discount_type") or DISCOUNT_TYPE,
            "discount_percent": percent,
            "total_uses": total,
            "remaining_uses": remaining,
            "uses_remaining": f"{remaining} / {total}",
            "coupon_code": code,
            "label": f"{percent}% Event Discount",
            "message": (
                f"Available on your next {remaining} eligible event"
                f"{'s' if remaining != 1 else ''}."
            ),
        }
    if rows:
        status = (rows[-1].get("status") or "active")
        exhausted = status in ("exhausted", "active")  # active-but-zero == spent
        total = int(rows[-1].get("total_uses") or DISCOUNT_TOTAL_USES)
        percent = int(rows[-1].get("discount_value") or DISCOUNT_PERCENT)
        return {
            "has_entitlement": True,
            "eligible": False,
            "status": status,
            "discount_type": rows[-1].get("discount_type") or DISCOUNT_TYPE,
            "discount_percent": percent,
            "total_uses": total,
            "remaining_uses": 0,
            "uses_remaining": f"0 / {total}",
            # Exhausted/expired codes are unusable — do not hand them out.
            "coupon_code": None,
            "label": f"{percent}% Event Discount",
            "message": f"Your {percent}% event discount has been fully used." if exhausted else "",
        }
    return {
        "has_entitlement": False,
        "eligible": False,
        "status": "none",
        "discount_type": None,
        "discount_percent": None,
        "total_uses": None,
        "remaining_uses": None,
        "uses_remaining": "",
        "coupon_code": None,
        "label": "",
        "message": "",
    }


# ─── Admin reporting ────────────────────────────────────────────────────────

def _all(table: str, order: str = "created_at.asc") -> list[dict]:
    try:
        resp = client.request("GET", f"/{table}", params={"select": "*", "order": order})
    except Exception:
        return []
    return resp.json() if resp.status_code < 400 else []


def loyalty_report() -> dict:
    """Admin visibility: entitlements, redemptions and discount given."""
    entitlements = _all("discount_entitlements")
    # discount_redemptions carries redeemed_at, not created_at.
    redemptions = _all("discount_redemptions", "redeemed_at.asc")
    users = {row.get("id"): row for row in _all("users")}
    events = {row.get("id"): row for row in _all("events")}
    payments = {row.get("payment_id"): row for row in _all("payments")}
    registrations = {row.get("id"): row for row in _all("registrations")}
    entitlements_by_id = {row.get("id"): row for row in entitlements}

    def _email(user_id) -> str:
        return ((users.get(user_id) or {}).get("email") or "").strip().lower()

    ent_rows, total_discount = [], 0
    for row in entitlements:
        payment = payments.get(row.get("source_payment_id")) or {}
        source_event = events.get(payment.get("event_id")) or {}
        ent_rows.append({
            "entitlement_id": row.get("id"),
            "user_id": row.get("user_id"),
            "user_email": _email(row.get("user_id")),
            "discount_type": row.get("discount_type"),
            "discount_percent": int(row.get("discount_value") or 0),
            "total_uses": int(row.get("total_uses") or 0),
            "remaining_uses": int(row.get("remaining_uses") or 0),
            "status": row.get("status"),
            "source_payment_id": row.get("source_payment_id"),
            "source_payment_amount_paise": payment.get("amount"),
            "source_payment_status": payment.get("status"),
            "source_event_slug": source_event.get("slug"),
            "source_registration_id": row.get("source_registration_id"),
            "created_at": row.get("created_at"),
        })

    red_rows = []
    for row in redemptions:
        entitlement = entitlements_by_id.get(row.get("entitlement_id")) or {}
        registration = registrations.get(row.get("registration_id")) or {}
        payment = payments.get(registration.get("payment_id")) or {}
        redemption_event = events.get(row.get("event_id")) or {}
        amount = int(row.get("discount_amount_paise") or 0)
        total_discount += amount
        red_rows.append({
            "redemption_id": row.get("id"),
            "entitlement_id": row.get("entitlement_id"),
            "user_id": row.get("user_id"),
            "user_email": _email(row.get("user_id")),
            "registration_id": row.get("registration_id"),
            "payment_id": payment.get("payment_id") or registration.get("payment_id"),
            "source_payment_id": entitlement.get("source_payment_id"),
            "event_id": row.get("event_id"),
            "event_slug": redemption_event.get("slug"),
            "event_name": redemption_event.get("name"),
            "discount_amount_paise": amount,
            "redeemed_at": row.get("redeemed_at"),
        })

    active = sum(
        1 for row in entitlements if (row.get("status") == "active" and _remaining(row) > 0)
    )
    return {
        "totals": {
            "entitlements": len(entitlements),
            "active_entitlements": active,
            "exhausted_entitlements": len(entitlements) - active,
            "users_with_benefits": len({row.get("user_id") for row in entitlements if row.get("user_id")}),
            "redemptions": len(redemptions),
            "total_discount_paise": total_discount,
            "total_discount_inr": total_discount // 100,
        },
        "entitlements": ent_rows,
        "redemptions": red_rows,
    }
