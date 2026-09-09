"""Multi-turn conversation: the second question references the first.

Without conversation history wired into the prompt, the second question is
unanswerable (no prior context). With history, the LLM should resolve
references like 'them', 'the second one', etc.
"""

from __future__ import annotations

import pytest_asyncio

from tests.alcohol.test_questions import _chat_with_retry


@pytest_asyncio.fixture
async def fresh_alcohol_session(client) -> str:
    """A fresh session per test - multi-turn semantics depend on a clean
    history, so we don't share with the module-scoped fixture."""
    from app.config import settings
    res = await client.post(
        "/session",
        params={"vertical": "alcohol"},
        headers={"x-api-key": settings.api_key},
    )
    assert res.status_code == 200, res.text
    return res.json()["session_id"]


async def test_reference_to_prior_answer(client, fresh_alcohol_session, token_totals):
    """Q1 ranks top 2 by lifetime spend. Q2 asks the state of 'the second one'.
    Only resolvable via conversation history - David Park is in CA."""
    sid = fresh_alcohol_session

    # Turn 1: establish ranking context.
    sql1, ans1, u1 = await _chat_with_retry(
        client, sid, "Who are my top 2 club members by total lifetime spend?"
    )
    assert "emily" in ans1.lower(), f"Q1 should name Emily.\nAnswer: {ans1}"
    assert "david" in ans1.lower(), f"Q1 should name David.\nAnswer: {ans1}"

    # Turn 2: reference depends on Q1.
    sql2, ans2, u2 = await _chat_with_retry(
        client, sid, "What state does the second one live in?"
    )
    # Either the SQL uses OFFSET/LIMIT/ranking (resolved 'second one' to a
    # specific member) or it directly looks up David. Both are acceptable.
    low_sql = sql2.lower()
    assert "shipping_state" in low_sql or "state" in low_sql, (
        f"Q2 SQL should fetch a state column.\nSQL: {sql2}"
    )
    # The answer must mention CA / California (David Park's state).
    low_ans = ans2.lower()
    assert "ca" in low_ans or "california" in low_ans, (
        f"Q2 should answer CA/California.\nAnswer: {ans2}\nSQL: {sql2}"
    )

    # Token accounting (so the run summary still totals).
    for u in (u1, u2):
        for k in ("prompt", "completion", "total"):
            token_totals[k] = token_totals.get(k, 0) + int(u.get(k, 0) or 0)
    token_totals["rows"].append({"id": "multiturn-Q1", **u1})
    token_totals["rows"].append({"id": "multiturn-Q2", **u2})
