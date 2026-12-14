"""Agent: connects to the MCP server over stdio and runs the screening workflow.

- With ANTHROPIC_API_KEY: Claude plans and calls the MCP tools itself (tool-use loop).
- Without it (--offline or no key): a fixed plan calls the same MCP tools, so the
  whole MCP round-trip can be demoed and tested for free.

Run:  python -m recruit_agent.agent            # Claude decides
      python -m recruit_agent.agent --offline  # deterministic plan
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .store import DATA_DIR

TASK = (
    "Screen every candidate for the AI Engineer role. Schedule an interview for each "
    "candidate whose decision is 'interview', best score first, one free slot each. "
    "Do not schedule anyone who was rejected. Finish with a short summary table: "
    "candidate, decision, score, slot."
)
MAX_STEPS = 30


def server_params() -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable, args=["-m", "recruit_agent.server"], env=dict(os.environ)
    )


async def call(session: ClientSession, name: str, args: dict | None = None):
    res = await session.call_tool(name, args or {})
    if res.isError:
        raise RuntimeError(res.content[0].text if res.content else f"{name} failed")
    if res.structuredContent is not None:
        data = res.structuredContent
        return data.get("result", data) if isinstance(data, dict) and set(data) == {"result"} else data
    return json.loads(res.content[0].text)


async def run_offline(session: ClientSession) -> list[dict]:
    rows = []
    for c in await call(session, "list_candidates"):
        s = await call(session, "screen_candidate", {"candidate_id": c["id"]})
        rows.append({"id": c["id"], "name": c["name"], **s, "slot": None})
    slots = await call(session, "list_free_slots")
    for row in sorted((r for r in rows if r["decision"] == "interview"), key=lambda r: -r["score"]):
        if not slots:
            row["slot"] = "no free slot"
            continue
        try:
            booked = await call(session, "schedule_interview", {"candidate_id": row["id"], "slot": slots[0]})
            row["slot"] = booked["booked"]
            slots.pop(0)
        except RuntimeError as e:  # e.g. already booked on a previous run: report, don't crash
            row["slot"] = "skipped: " + str(e).split(": ", 1)[-1]
    return rows


async def run_claude(session: ClientSession) -> str:
    import anthropic

    client = anthropic.Anthropic()
    model = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")
    tools = [
        {"name": t.name, "description": t.description or "", "input_schema": t.inputSchema}
        for t in (await session.list_tools()).tools
    ]
    messages = [{"role": "user", "content": TASK}]
    for _ in range(MAX_STEPS):
        resp = client.messages.create(model=model, max_tokens=2000, tools=tools, messages=messages)
        messages.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason != "tool_use":
            return "".join(b.text for b in resp.content if b.type == "text")
        results = []
        for block in (b for b in resp.content if b.type == "tool_use"):
            print(f"  -> Claude calls {block.name}({json.dumps(block.input, ensure_ascii=False)})")
            res = await session.call_tool(block.name, block.input)
            text = "\n".join(c.text for c in res.content if c.type == "text")
            results.append({"type": "tool_result", "tool_use_id": block.id,
                            "content": text, "is_error": bool(res.isError)})
        messages.append({"role": "user", "content": results})
    return "Stopped: reached MAX_STEPS without finishing."


def print_table(rows: list[dict]) -> None:
    print(f"{'candidate':<20} {'decision':<10} {'score':>5}  slot")
    for r in rows:
        print(f"{r['name']:<20} {r['decision']:<10} {r['score']:>5}  {r['slot'] or '-'}")


async def main_async(offline: bool) -> None:
    async with stdio_client(server_params()) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            if offline:
                print_table(await run_offline(session))
            else:
                print(await run_claude(session))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--offline", action="store_true", help="run the fixed plan, no API key needed")
    p.add_argument("--reset", action="store_true", help="clear booked slots and drafts before running")
    a = p.parse_args()
    if a.reset:
        for f in ("calendar.state.json", "outbox.jsonl"):
            (DATA_DIR / f).unlink(missing_ok=True)
    offline = a.offline or not os.getenv("ANTHROPIC_API_KEY")
    if offline and not a.offline:
        print("ANTHROPIC_API_KEY not set: running the offline plan.\n")
    asyncio.run(main_async(offline))


if __name__ == "__main__":
    main()
