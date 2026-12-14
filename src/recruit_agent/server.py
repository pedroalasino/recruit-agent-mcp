"""MCP server: exposes the recruiting tools to any MCP client
(this repo's agent, the web demo, Claude Desktop, Claude Code, Cursor...).

Run:  python -m recruit_agent.server
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from .log import logged
from .models import InterviewDraft
from .scorer import check_must_haves, default_scorer
from .store import Calendar, CandidateStore, Outbox

mcp = FastMCP("recruit-agent", log_level="WARNING")
candidates = CandidateStore()
calendar = Calendar()
outbox = Outbox()
scorer = default_scorer()


@mcp.tool()
def list_candidates() -> list[dict]:
    """List all candidates with id, name, country and years of experience."""
    with logged("list_candidates", {}) as rec:
        out = [
            {"id": c.id, "name": c.name, "country": c.country, "years": c.years_experience}
            for c in candidates.all()
        ]
        rec["result_count"] = len(out)
        return out


@mcp.tool()
def screen_candidate(candidate_id: str) -> dict:
    """Screen one candidate against the job. Returns decision, score and reasons."""
    with logged("screen_candidate", {"candidate_id": candidate_id}) as rec:
        result = scorer.screen(candidates.get(candidate_id))
        rec["decision"] = result.decision
        rec["score"] = result.score
        rec["scorer"] = type(scorer).__name__
        return result.model_dump()


@mcp.tool()
def list_free_slots() -> list[str]:
    """List interview slots that are still free (local time, America/Argentina/Buenos_Aires)."""
    with logged("list_free_slots", {}) as rec:
        slots = calendar.free_slots()
        rec["result_count"] = len(slots)
        return slots


@mcp.tool()
def schedule_interview(candidate_id: str, slot: str) -> dict:
    """Book a free slot for a candidate who passed screening and draft the invite email.

    The email is saved as a draft for a human to approve. It is never sent automatically.
    """
    with logged("schedule_interview", {"candidate_id": candidate_id, "slot": slot}):
        c = candidates.get(candidate_id)
        # Server-side gate: never trust the caller. Deterministic and free to re-check.
        _, missing = check_must_haves(c)
        if missing:
            raise ValueError(f"{candidate_id} misses must-haves ({', '.join(missing)}); not scheduling")
        calendar.book(slot, candidate_id)
        first = c.name.split()[0]
        draft = InterviewDraft(
            candidate_id=c.id,
            slot=slot,
            subject="Interview: AI Engineer",
            body=(
                f"Hi {first},\n\nThanks for applying to the AI Engineer role. "
                f"We'd like to meet you on {slot.replace('T', ' at ')} (Buenos Aires time) "
                "for a 45-minute video call. Does that work for you?\n\nBest,\nThe Hiring Team"
            ),
        )
        outbox.add(draft)
        return {"booked": slot, "draft": draft.model_dump(), "to": c.email}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
