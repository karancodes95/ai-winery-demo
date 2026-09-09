"""Full-feature integration test for the alcohol vertical.

Covers the complete public surface a buyer-facing demo touches:

  1. /health           - service is up
  2. /session          - RLS-scoped session created with vertical+seed
  3. /schema           - returns 4 expected tables + sample prompts
  4. /alcohol/club_members  - list endpoint shape + session scoping
  5. /alcohol/products      - list endpoint shape
  6. /alcohol/orders        - list endpoint shape (post-extension fields)
  7. /alcohol/shipments     - list endpoint shape
  8. /leads            - lead capture
  9. /chat × 12        - curated reliable questions with strict SQL+answer
                         assertions (real Gemini, retry on throttle)

Strict by design: every assertion is a hard bar - no soft-asserts, no fuzzy
"contains anything reasonable". LLM endpoints retry on 503 and skip on
quota exhaustion (so CI doesn't flap), but on success the answer MUST
contain the seeded ground-truth tokens.

Run:
    pytest tests/alcohol/test_full_feature.py -v -s
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from app.config import settings

_LLM_RETRIES = 6
_LLM_BACKOFF_BASE = 3.0


# ============================================================
# Curated 12 questions - picked for high reliability (clear ground
# truth in the seed, unambiguous phrasing, single-table or simple-join
# SQL, low chance of LLM creativity drift).
# ============================================================

CURATED_QUESTIONS: list[dict] = [
    {
        "id": "ff-01",
        "question": "How many active club members do I have?",
        "sql_contains": ["club_members", "active"],
        "answer_contains": ["12"],
    },
    {
        "id": "ff-02",
        "question": "How many members have cancelled their membership in total?",
        "sql_contains": ["club_members", "cancelled"],
        "answer_contains": ["5"],
    },
    {
        "id": "ff-03",
        "question": "How many members currently have paused status?",
        "sql_contains": ["club_members", "paused"],
        "answer_contains": [["3", "three"]],
    },
    {
        "id": "ff-04",
        "question": "How many members are on the founder tier?",
        "sql_contains": ["club_members", "founder"],
        "answer_contains": [["2", "two"]],
    },
    {
        "id": "ff-05",
        "question": "Who is the only member in Arizona?",
        "sql_contains": ["club_members", "AZ"],
        "answer_contains": ["Isabel"],
    },
    {
        "id": "ff-06",
        "question": "How many wine products do we sell?",
        "sql_contains": ["products", "wine"],
        "answer_contains": [["4", "four"]],
    },
    {
        "id": "ff-07",
        "question": "How many beer products do we sell?",
        "sql_contains": ["products", "beer"],
        "answer_contains": [["3", "three"]],
    },
    {
        "id": "ff-08",
        "question": "What is the name of the stout beer in our catalogue?",
        "sql_contains": ["products", "stout"],
        "answer_contains": ["Oak Hollow Stout"],
    },
    {
        "id": "ff-09",
        "question": "Which product brings in the most revenue overall?",
        "sql_contains": ["orders", "products"],
        "answer_contains": ["Cabernet"],
    },
    {
        "id": "ff-10",
        "question": "Which member's Spring 2026 shipment failed to deliver?",
        "sql_contains": ["shipments", "failed", "Spring 2026"],
        "answer_contains": ["Dana"],
    },
    {
        "id": "ff-11",
        "question": "How many shipments were successfully sent in the Spring 2026 Release?",
        "sql_contains": ["shipments", "sent", "Spring 2026"],
        "answer_contains": [["12", "twelve"]],
    },
    {
        "id": "ff-12",
        "question": "What is the total revenue from Emily Chen's orders?",
        "sql_contains": ["orders", "Emily"],
        "answer_contains": ["942"],
    },
]


# ============================================================
# SSE helpers (copy of test_questions.py utilities - kept local so
# this file is self-contained and can be deleted without affecting
# the existing harness).
# ============================================================

def _normalize_sql(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


async def _chat_once(
    client: httpx.AsyncClient, session_id: str, question: str
) -> tuple[str, str, dict | None]:
    sql = ""
    answer: list[str] = []
    err: dict | None = None
    async with client.stream(
        "POST",
        "/chat",
        json={"question": question},
        headers={
            "x-api-key": settings.api_key,
            "x-session-id": session_id,
        },
        timeout=60.0,
    ) as res:
        assert res.status_code == 200, await res.aread()
        current_event: str | None = None
        buffer: list[str] = []
        async for line in res.aiter_lines():
            if line == "":
                data = "\n".join(buffer) if buffer else ""
                if current_event == "sql":
                    sql = data
                elif current_event == "token":
                    answer.append(data)
                elif current_event == "error":
                    try:
                        err = json.loads(data)
                    except Exception:
                        err = {"raw": data}
                current_event = None
                buffer = []
                continue
            if line.startswith("event:"):
                current_event = line[len("event:"):].strip()
            elif line.startswith("data:"):
                buffer.append(line[len("data:"):].lstrip())
    return sql, "".join(answer), err


async def _chat_with_retry(
    client: httpx.AsyncClient, session_id: str, question: str
) -> tuple[str, str]:
    last_err: dict | None = None
    for attempt in range(_LLM_RETRIES):
        sql, answer, err = await _chat_once(client, session_id, question)
        if err is None:
            return sql, answer
        msg = str(err.get("message", ""))
        low = msg.lower()
        if "429" in msg or "resource_exhausted" in low or "spending cap" in low or "quota" in low:
            pytest.skip(f"LLM quota exhausted: {msg[:200]}")
        if "503" in msg or "unavailable" in low or "throttl" in low:
            last_err = err
            await asyncio.sleep(_LLM_BACKOFF_BASE * (2 ** attempt))
            continue
        raise AssertionError(f"chat error: stage={err.get('stage')} message={msg[:300]}")
    pytest.skip(f"LLM throttled after {_LLM_RETRIES} retries: {last_err}")


# ============================================================
# Per-module session - shared across all tests in this file.
# ============================================================

@pytest_asyncio.fixture(scope="module")
async def feature_session(client) -> str:
    res = await client.post(
        "/session",
        params={"vertical": "alcohol", "referrer_tag": "test:full_feature"},
        headers={"x-api-key": settings.api_key},
    )
    assert res.status_code == 200, res.text
    sid = res.json()["session_id"]
    print(f"\n=== test_full_feature session_id: {sid} ===")
    return sid


# ============================================================
# 1. Health
# ============================================================

async def test_health_endpoint(client):
    res = await client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


# ============================================================
# 2. Session create
# ============================================================

async def test_session_create_returns_uuid_and_vertical(client):
    res = await client.post(
        "/session",
        params={"vertical": "alcohol"},
        headers={"x-api-key": settings.api_key},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["vertical"] == "alcohol"
    # Must be a valid UUID - backend uses UUIDs as the tenant key.
    uuid.UUID(body["session_id"])


async def test_session_create_rejects_unknown_vertical(client):
    res = await client.post(
        "/session",
        params={"vertical": "not_a_vertical"},
        headers={"x-api-key": settings.api_key},
    )
    assert res.status_code == 400


async def test_session_create_rejects_missing_api_key(client):
    res = await client.post("/session", params={"vertical": "alcohol"})
    assert res.status_code == 401


# ============================================================
# 3. Schema - 4 tables + sample prompts
# ============================================================

async def test_schema_returns_four_alcohol_tables(client, feature_session):
    res = await client.get(
        "/schema",
        headers={
            "x-api-key": settings.api_key,
            "x-session-id": feature_session,
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["vertical"] == "alcohol"
    table_names = {t["name"] for t in body["tables"]}
    assert table_names == {"club_members", "products", "orders", "shipments"}, (
        f"unexpected tables: {table_names}"
    )
    # Each table must have columns + a positive row count (seed populated).
    for t in body["tables"]:
        assert t["row_count"] > 0, f"{t['name']} has 0 rows - seed broken"
        assert len(t["columns"]) > 0, f"{t['name']} has no columns"
    # Sample prompts feed the chip strip in the UI - must be non-empty.
    assert len(body["sample_prompts"]) >= 3


# ============================================================
# 4–7. Per-table list endpoints
# ============================================================

async def test_list_club_members_shape(client, feature_session):
    res = await client.get(
        "/alcohol/club_members",
        headers={
            "x-api-key": settings.api_key,
            "x-session-id": feature_session,
        },
    )
    assert res.status_code == 200, res.text
    rows = res.json()
    assert isinstance(rows, list) and len(rows) > 0
    required = {
        "id", "first_name", "last_name", "email", "phone",
        "tier", "status", "joined_at", "shipping_state",
    }
    missing = required - set(rows[0].keys())
    assert not missing, f"club_members row missing fields: {missing}"
    # Tiers must be from the enum.
    valid_tiers = {"standard", "reserve", "founder"}
    assert all(r["tier"] in valid_tiers for r in rows)


async def test_list_products_shape(client, feature_session):
    res = await client.get(
        "/alcohol/products",
        headers={
            "x-api-key": settings.api_key,
            "x-session-id": feature_session,
        },
    )
    assert res.status_code == 200, res.text
    rows = res.json()
    assert isinstance(rows, list) and len(rows) > 0
    required = {"id", "sku", "name", "type", "price", "stock_units"}
    missing = required - set(rows[0].keys())
    assert not missing, f"products row missing fields: {missing}"
    valid_types = {"wine", "beer", "spirit"}
    assert all(r["type"] in valid_types for r in rows)
    # Price is a number after JSON round-trip.
    assert all(isinstance(r["price"], (int, float)) for r in rows)


async def test_list_orders_shape_with_extended_fields(client, feature_session):
    res = await client.get(
        "/alcohol/orders",
        headers={
            "x-api-key": settings.api_key,
            "x-session-id": feature_session,
        },
    )
    assert res.status_code == 200, res.text
    rows = res.json()
    assert isinstance(rows, list) and len(rows) > 0
    # The extended payload (added today) must include subtotal/shipping/tax.
    required = {
        "id", "order_date", "channel", "subtotal", "shipping",
        "tax", "total", "items", "status",
    }
    missing = required - set(rows[0].keys())
    assert not missing, f"orders row missing fields: {missing}"
    valid_channels = {"onsite", "dtc_web", "club_shipment", "phone"}
    assert all(r["channel"] in valid_channels for r in rows)
    valid_statuses = {"paid", "refunded", "cancelled"}
    assert all(r["status"] in valid_statuses for r in rows)
    # Items is a list of {sku,qty,unit_price} entries.
    assert all(isinstance(r["items"], list) for r in rows)
    for r in rows:
        for it in r["items"]:
            assert "sku" in it and "qty" in it and "unit_price" in it


async def test_list_shipments_shape(client, feature_session):
    res = await client.get(
        "/alcohol/shipments",
        headers={
            "x-api-key": settings.api_key,
            "x-session-id": feature_session,
        },
    )
    assert res.status_code == 200, res.text
    rows = res.json()
    assert isinstance(rows, list) and len(rows) > 0
    required = {
        "id", "release_name", "scheduled_date", "status",
        "total", "items", "member_name",
    }
    missing = required - set(rows[0].keys())
    assert not missing, f"shipments row missing fields: {missing}"
    valid_statuses = {"scheduled", "sent", "skipped", "failed"}
    assert all(r["status"] in valid_statuses for r in rows)


# ============================================================
# 8. Tenant fence - a different session must NOT see this session's rows.
# ============================================================

async def test_session_isolation(client, feature_session):
    """Critical: the RLS / app.session_id fence must block cross-session reads."""
    other = await client.post(
        "/session",
        params={"vertical": "alcohol"},
        headers={"x-api-key": settings.api_key},
    )
    assert other.status_code == 200
    other_sid = other.json()["session_id"]

    a = await client.get(
        "/alcohol/club_members",
        headers={
            "x-api-key": settings.api_key,
            "x-session-id": feature_session,
        },
    )
    b = await client.get(
        "/alcohol/club_members",
        headers={
            "x-api-key": settings.api_key,
            "x-session-id": other_sid,
        },
    )
    assert a.status_code == 200 and b.status_code == 200
    a_ids = {r["id"] for r in a.json()}
    b_ids = {r["id"] for r in b.json()}
    # Each session was seeded with its own rows. Zero overlap is the contract.
    assert a_ids.isdisjoint(b_ids), "RLS LEAK: sessions share rows"


# ============================================================
# 9. Lead capture
# ============================================================

async def test_lead_capture_persists(client):
    payload = {
        "email": f"strict-test-{uuid.uuid4().hex[:8]}@example.com",
        "source": "test:full_feature",
        "notes": "automated integration test",
    }
    res = await client.post(
        "/leads",
        json=payload,
        headers={"x-api-key": settings.api_key},
    )
    assert res.status_code == 200, res.text
    assert res.json() == {"status": "captured"}


async def test_lead_capture_rejects_invalid_email(client):
    res = await client.post(
        "/leads",
        json={"email": "not-an-email"},
        headers={"x-api-key": settings.api_key},
    )
    assert res.status_code == 422


# ============================================================
# 10. /chat × 12 - strict SQL + answer assertions on curated questions
# ============================================================

@pytest.mark.parametrize(
    "q",
    CURATED_QUESTIONS,
    ids=[q["id"] for q in CURATED_QUESTIONS],
)
async def test_curated_chat_question(client, feature_session, q):
    sql, answer = await _chat_with_retry(client, feature_session, q["question"])
    assert sql, f"[{q['id']}] empty SQL"
    assert answer, f"[{q['id']}] empty answer"

    norm_sql = _normalize_sql(sql)
    for tok in q["sql_contains"]:
        assert tok.lower() in norm_sql, (
            f"[{q['id']}] SQL missing {tok!r}\nQ: {q['question']}\nSQL: {sql}"
        )

    low_answer = answer.lower()
    for tok in q["answer_contains"]:
        if isinstance(tok, list):
            assert any(alt.lower() in low_answer for alt in tok), (
                f"[{q['id']}] answer missing any of {tok}\nA: {answer}"
            )
        else:
            assert tok.lower() in low_answer, (
                f"[{q['id']}] answer missing {tok!r}\nA: {answer}"
            )
