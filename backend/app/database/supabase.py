import httpx

from app.core.config import settings

headers = {
    "apikey": settings.supabase_service_role_key,
    "Authorization": f"Bearer {settings.supabase_service_role_key}",
    "Content-Type": "application/json",
    "Prefer": "return=representation",
}

client = httpx.Client(base_url=f"{settings.supabase_url}/rest/v1", headers=headers, timeout=30)


def db_execute(method: str, table: str, params: dict | None = None, body: dict | None = None) -> dict:
    url = f"/{table}"
    response = client.request(method, url, params=params, json=body)
    if response.status_code >= 400:
        raise Exception(f"Supabase {method} {table} failed: {response.status_code} {response.text}")
    return response.json()


def insert_with_fallback(table: str, rows: list[dict], legacy_keys: list[str]):
    """Insert rows, retrying with only `legacy_keys` if the table predates the
    multi-event migration (PostgREST rejects the whole insert on unknown columns)."""
    resp = client.request("POST", f"/{table}", json=rows)
    if resp.status_code < 400:
        return resp
    reduced = [{k: row[k] for k in legacy_keys if k in row} for row in rows]
    return client.request("POST", f"/{table}", json=reduced)


def insert_with_optional(
    table: str,
    rows: list[dict],
    legacy_keys: list[str],
    optional_keys: tuple[str, ...] = (),
):
    """Insert, degrading in the SMALLEST possible step.

    insert_with_fallback's first fallback strips a row down to legacy_keys,
    which would silently throw away order_id/payment_id/event_id if the only
    problem were one brand-new column (e.g. ticket_type_id before migration
    034 has run). Order: full row -> row without optional_keys -> legacy only.
    """
    resp = client.request("POST", f"/{table}", json=rows)
    if resp.status_code < 400:
        return resp

    if optional_keys:
        trimmed = [{k: v for k, v in row.items() if k not in optional_keys} for row in rows]
        resp = client.request("POST", f"/{table}", json=trimmed)
        if resp.status_code < 400:
            return resp
        rows = trimmed

    reduced = [{k: row[k] for k in legacy_keys if k in row} for row in rows]
    return client.request("POST", f"/{table}", json=reduced)
