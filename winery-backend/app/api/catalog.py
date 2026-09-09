"""Session lifecycle + session-scoped data views (club members, products,
orders, shipments) + the schema pane. Every read runs inside a read-only
transaction with the app.session_id GUC set, so row-level security filters
to the caller's session."""

from __future__ import annotations

import json
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request

from app import db
from app.api.deps import require_api_key
from app.api.schemas import (
    ClubMemberRow,
    OrderRow,
    ProductRow,
    SessionResponse,
    ShipmentRow,
)
from app.config import settings
from app.core import rate_limit, sessions
from app.vertical.alcohol import prompt as alcohol_prompt

router = APIRouter(tags=["catalog"])


def _session_payload(session_id: str, vertical: str) -> dict[str, str | int]:
    """Shape matches SessionResponse; the caps are piggybacked so the client
    never needs a separate /limits round trip."""
    return {
        "session_id": session_id,
        "vertical": vertical,
        "max_input_chars": settings.max_input_chars,
        "max_output_tokens": settings.max_output_tokens,
    }


def _prompt_module(vertical: str):
    return alcohol_prompt


def _jsonable(v):
    from decimal import Decimal
    if v is None:
        return None
    if hasattr(v, "isoformat"):
        return v.isoformat()
    if isinstance(v, UUID):
        return str(v)
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (dict, list)):
        return v
    if isinstance(v, str):
        # asyncpg may return JSONB as str; leave it, the client parses.
        return v
    return v


@router.post(
    "/session",
    dependencies=[Depends(require_api_key)],
    response_model=SessionResponse,
)
async def create_session(
    request: Request,
    # Bound free-form metadata so an attacker can't store unbounded strings.
    vertical: str | None = Query(default=None, max_length=32),
    referrer_tag: str | None = Query(default=None, max_length=100),
    country: str | None = Query(default=None, max_length=8),
) -> dict[str, str]:
    v = vertical or settings.vertical
    if v != "alcohol":
        raise HTTPException(status_code=400, detail=f"unknown vertical: {v}")
    ip = rate_limit.client_ip(request)
    # Reuse an existing non-expired session for this (ip, vertical) so the chat
    # survives across tabs / devices on the same network. Privacy trade-off:
    # anyone on the same IP shares the thread.
    existing = await sessions.get_active_for_ip(ip=ip, vertical=v)
    if existing is not None:
        await sessions.touch_session(existing)
        return _session_payload(str(existing), v)
    session_id = await sessions.create_session(
        vertical=v,
        referrer_tag=referrer_tag,
        country=country,
        ip=ip,
    )
    return _session_payload(str(session_id), v)


@router.get(
    "/alcohol/club_members",
    dependencies=[Depends(require_api_key)],
    response_model=list[ClubMemberRow],
)
async def list_alcohol_club_members(
    x_session_id: UUID = Header(),
    limit: int = Query(default=200, ge=1, le=1000),
) -> list[dict]:
    await sessions.touch_session(x_session_id)
    async with db.pool().acquire() as conn:
        async with conn.transaction(readonly=True):
            await conn.execute(
                "SELECT set_config('app.session_id', $1, true)",
                str(x_session_id),
            )
            rows = await conn.fetch(
                """
                SELECT
                    id, first_name, last_name, email, phone,
                    tier, status, joined_at, cancelled_at, paused_until,
                    shipping_state, shipping_city, notes
                FROM club_members
                ORDER BY joined_at DESC
                LIMIT $1
                """,
                limit,
            )
    return [
        {
            "id": str(r["id"]),
            "first_name": r["first_name"],
            "last_name": r["last_name"],
            "email": r["email"],
            "phone": r["phone"],
            "tier": r["tier"],
            "status": r["status"],
            "joined_at": r["joined_at"].isoformat(),
            "cancelled_at": r["cancelled_at"].isoformat() if r["cancelled_at"] else None,
            "paused_until": r["paused_until"].isoformat() if r["paused_until"] else None,
            "shipping_state": r["shipping_state"],
            "shipping_city": r["shipping_city"],
            "notes": r["notes"],
        }
        for r in rows
    ]


@router.get(
    "/alcohol/products",
    dependencies=[Depends(require_api_key)],
    response_model=list[ProductRow],
)
async def list_alcohol_products(
    x_session_id: UUID = Header(),
    limit: int = Query(default=200, ge=1, le=1000),
) -> list[dict]:
    await sessions.touch_session(x_session_id)
    async with db.pool().acquire() as conn:
        async with conn.transaction(readonly=True):
            await conn.execute(
                "SELECT set_config('app.session_id', $1, true)",
                str(x_session_id),
            )
            rows = await conn.fetch(
                """
                SELECT
                    id, sku, name, type, category, subtype,
                    vintage, abv, volume_ml, unit, price, stock_units,
                    released_at
                FROM products
                ORDER BY name
                LIMIT $1
                """,
                limit,
            )
    return [
        {
            "id": str(r["id"]),
            "sku": r["sku"],
            "name": r["name"],
            "type": r["type"],
            "category": r["category"],
            "subtype": r["subtype"],
            "vintage": r["vintage"],
            "abv": float(r["abv"]) if r["abv"] is not None else None,
            "volume_ml": r["volume_ml"],
            "unit": r["unit"],
            "price": float(r["price"]),
            "stock_units": r["stock_units"],
            "released_at": r["released_at"].isoformat() if r["released_at"] else None,
        }
        for r in rows
    ]


@router.get(
    "/alcohol/shipments",
    dependencies=[Depends(require_api_key)],
    response_model=list[ShipmentRow],
)
async def list_alcohol_shipments(
    x_session_id: UUID = Header(),
    limit: int = Query(default=200, ge=1, le=1000),
) -> list[dict]:
    await sessions.touch_session(x_session_id)
    async with db.pool().acquire() as conn:
        async with conn.transaction(readonly=True):
            await conn.execute(
                "SELECT set_config('app.session_id', $1, true)",
                str(x_session_id),
            )
            rows = await conn.fetch(
                """
                SELECT
                    s.id,
                    s.release_name,
                    s.scheduled_date,
                    s.status,
                    s.total,
                    s.items,
                    s.sent_at,
                    s.skip_reason,
                    cm.first_name,
                    cm.last_name
                FROM shipments s
                LEFT JOIN club_members cm ON cm.id = s.member_id
                ORDER BY s.scheduled_date DESC
                LIMIT $1
                """,
                limit,
            )
    return [
        {
            "id": str(r["id"]),
            "release_name": r["release_name"],
            "scheduled_date": r["scheduled_date"].isoformat(),
            "status": r["status"],
            "total": float(r["total"]),
            "items": json.loads(r["items"]) if isinstance(r["items"], str) else r["items"],
            "sent_at": r["sent_at"].isoformat() if r["sent_at"] else None,
            "skip_reason": r["skip_reason"],
            "member_name": (
                f"{r['first_name']} {r['last_name']}" if r["first_name"] else None
            ),
        }
        for r in rows
    ]


@router.get(
    "/alcohol/orders",
    dependencies=[Depends(require_api_key)],
    response_model=list[OrderRow],
)
async def list_alcohol_orders(
    x_session_id: UUID = Header(),
    limit: int = Query(default=50, ge=1, le=500),
) -> list[dict]:
    await sessions.touch_session(x_session_id)
    async with db.pool().acquire() as conn:
        async with conn.transaction(readonly=True):
            await conn.execute(
                "SELECT set_config('app.session_id', $1, true)",
                str(x_session_id),
            )
            rows = await conn.fetch(
                """
                SELECT
                    o.id,
                    o.order_date,
                    o.channel,
                    o.subtotal,
                    o.shipping,
                    o.tax,
                    o.total,
                    o.items,
                    o.status,
                    o.shipping_state,
                    cm.first_name,
                    cm.last_name
                FROM orders o
                LEFT JOIN club_members cm ON cm.id = o.member_id
                ORDER BY o.order_date DESC
                LIMIT $1
                """,
                limit,
            )
    return [
        {
            "id": str(r["id"]),
            "order_date": r["order_date"].isoformat(),
            "channel": r["channel"],
            "subtotal": float(r["subtotal"]),
            "shipping": float(r["shipping"]),
            "tax": float(r["tax"]),
            "total": float(r["total"]),
            "items": json.loads(r["items"]) if isinstance(r["items"], str) else r["items"],
            "status": r["status"],
            "shipping_state": r["shipping_state"],
            "member_name": (
                f"{r['first_name']} {r['last_name']}"
                if r["first_name"] else None
            ),
        }
        for r in rows
    ]


@router.get("/schema", dependencies=[Depends(require_api_key)])
async def get_schema(x_session_id: UUID = Header()) -> dict:
    """Schema view for the UI: per-table columns + session-scoped row counts +
    3 sample rows + sample prompts. Single source of truth shared by the LLM
    (via prompt) and the UI (via this endpoint)."""
    vertical = await sessions.get_vertical(x_session_id) or settings.vertical
    vp = _prompt_module(vertical)
    tables = list(getattr(vp, "TABLES", []))
    sample_prompts = list(getattr(vp, "SAMPLE_PROMPTS", []))

    out_tables: list[dict] = []
    async with db.pool().acquire() as conn:
        async with conn.transaction(readonly=True):
            await conn.execute(
                "SELECT set_config('app.session_id', $1, true)",
                str(x_session_id),
            )
            for t in tables:
                cols = await conn.fetch(
                    """
                    SELECT column_name, data_type
                    FROM information_schema.columns
                    WHERE table_schema = 'public' AND table_name = $1
                    ORDER BY ordinal_position
                    """,
                    t,
                )
                # Skip the tenant column from the user-facing column list.
                columns = [
                    {"name": c["column_name"], "type": c["data_type"]}
                    for c in cols
                    if c["column_name"] != "session_id"
                ]
                count_row = await conn.fetchrow(f"SELECT COUNT(*) AS c FROM {t}")
                row_count = int(count_row["c"])
                sample_rows_raw = await conn.fetch(f"SELECT * FROM {t} LIMIT 3")
                sample_rows = [
                    {
                        k: _jsonable(v)
                        for k, v in dict(r).items()
                        if k != "session_id"
                    }
                    for r in sample_rows_raw
                ]
                out_tables.append({
                    "name": t,
                    "columns": columns,
                    "row_count": row_count,
                    "sample_rows": sample_rows,
                })

    return {
        "vertical": vertical,
        "tables": out_tables,
        "sample_prompts": sample_prompts,
    }
