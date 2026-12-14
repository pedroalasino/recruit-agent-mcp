"""End to end: start the real MCP server over stdio and run the offline plan through it."""

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from recruit_agent.agent import run_offline

ROOT = Path(__file__).resolve().parents[1]
STATE = ("calendar.state.json", "outbox.jsonl", "uploads.csv")


def test_offline_plan_over_mcp():
    for f in STATE:
        (ROOT / "data" / f).unlink(missing_ok=True)
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    env["PYTHONPATH"] = str(ROOT / "src")
    params = StdioServerParameters(command=sys.executable, args=["-m", "recruit_agent.server"], env=env)

    async def go():
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = {t.name for t in (await s.list_tools()).tools}
                assert names == {"list_candidates", "screen_candidate", "list_free_slots", "schedule_interview"}
                rows = await run_offline(s)
                bad = await s.call_tool("schedule_interview", {"candidate_id": "c06", "slot": "2026-12-18T10:00"})
                assert bad.isError  # server refuses a rejected candidate
                return rows

    try:
        rows = asyncio.run(go())
        drafts = [json.loads(l) for l in (ROOT / "data" / "outbox.jsonl").read_text(encoding="utf-8").splitlines()]
    finally:
        for f in STATE:
            (ROOT / "data" / f).unlink(missing_ok=True)
    booked = {r["id"]: r["slot"] for r in rows if r["slot"]}
    assert set(booked) == {"c01", "c04", "c05"}
    assert len(set(booked.values())) == 3
    assert len(drafts) == 3
    assert all(d["status"] == "draft_pending_human_approval" for d in drafts)
