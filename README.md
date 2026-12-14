# recruit-agent-mcp

An AI recruiting agent for People Operations. It reads CVs, screens candidates against
a job, books interviews in free calendar slots and drafts the invite emails, all through
an **MCP server** that any MCP client can use (Claude Desktop, Claude Code, Cursor, the
agent in this repo, or the web dashboard).

Built to show the production side of agents, not just the demo: typed outputs,
guardrails the model can't talk its way around, a human approval step, an action log
and evals that gate CI.

```
$ python -m recruit_agent.agent --offline --reset
candidate            decision   score  slot
Lucía Fernández      interview     84  2026-12-16T15:00
Mateo Rojas          reject        25  -
Valentina Gómez      reject         6  -
Santiago Pérez       interview     82  2026-12-17T11:00
Camila Torres        interview     90  2026-12-16T10:00
Joaquín Silva        reject        25  -
Martina López        reject         0  -
Diego Herrera        reject        53  -
```

## Architecture

```mermaid
flowchart LR
    A[Agent<br/>Claude tool-use loop] -- MCP over stdio --> S[MCP server]
    D[Claude Desktop / Cursor] -- MCP --> S
    W[Web dashboard<br/>FastAPI] --> S
    CV[CV upload PDF] --> X[CV parser<br/>Claude or rules] --> W
    S --> T1[list_candidates]
    S --> T2[screen_candidate]
    S --> T3[list_free_slots]
    S --> T4[schedule_interview]
    T2 --> SC{Scorer}
    SC -->|API key| L[LLMScorer<br/>Claude + Pydantic schema]
    SC -->|no key| R[RuleScorer]
    L --> G[Guardrail:<br/>hard must-haves]
    T4 --> CAL[(Calendar)]
    T4 --> OUT[(Outbox: drafts only)]
    S -. every call .-> LOG[(actions.jsonl<br/>emails masked)]
```

| File | What it does |
|---|---|
| `src/recruit_agent/server.py` | MCP server with the four tools |
| `src/recruit_agent/agent.py` | MCP client + Claude tool-use loop (or a fixed offline plan) |
| `src/recruit_agent/scorer.py` | LLM scorer with forced structured output, rule scorer, guardrail |
| `src/recruit_agent/cv.py` | PDF CV to a typed candidate profile (Claude or rule parser) |
| `src/recruit_agent/web.py` | Web dashboard on top of the same tools |
| `src/recruit_agent/store.py` | Candidates, calendar and outbox (local stand-ins for an ATS and Google APIs) |
| `src/recruit_agent/log.py` | JSONL action log with timing, outcome and PII masking |
| `evals/run_evals.py` | Accuracy against a labeled set; fails the build below the bar |

## Key decisions

**Structured output, not free text.** Claude answers through a forced tool call whose
input schema is a Pydantic model (`Screening`, `CandidateExtract`), so every answer is
validated before anything acts on it.

**The model can't override a hard requirement.** Must-haves (3+ years, Python, LLM in
production, English B2+, LATAM) are checked in code. If the LLM says "interview" for a
candidate missing one, the guardrail flips it to "reject" and marks the reason
`[guardrail override]`. The server re-checks before booking, so even a misbehaving
client can't schedule a rejected candidate. `scripts/try_guardrail.py` shows it with a
fake model that says yes to everyone.

**Humans send emails, the agent drafts them.** `schedule_interview` writes a draft with
status `draft_pending_human_approval`. Nothing is sent automatically.

**Least data to the model.** The candidate's email is excluded from the screening prompt,
CV text and notes are treated as data and not instructions (prompt-injection defense),
and emails are masked in the logs.

**Works with zero credentials.** Without `ANTHROPIC_API_KEY`, rule-based fallbacks run
the same MCP round-trip, so tests and demos are free and deterministic. The ATS, Gmail
and Google Calendar sit behind small classes in `store.py`, the seam for real clients.

## How I know it works

- **Evals:** `evals/labeled.jsonl` holds hand-labeled decisions with the reason for each.
  The bar is 87.5% accuracy and **zero false interviews** (the expensive error: a wasted
  hour for the hiring manager). The script exits non-zero below the bar.
- **Tests (11, offline):** structured-output parsing with a fake LLM, guardrail override,
  CV parsing, double-booking protection, log masking, and an end-to-end run that starts
  the real MCP server over stdio.
- **Action log:** every tool call is in `logs/actions.jsonl` with args, result, scorer
  used, latency and errors. It's how I found a missing dependency in the CV upload.

## Run it

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"

pytest                                         # 11 tests, no API key needed
python evals/run_evals.py                      # evals
python -m recruit_agent.agent --offline --reset   # agent demo without a key
uvicorn recruit_agent.web:app --reload         # web dashboard at http://127.0.0.1:8000
```

To use Claude, copy `.env.example` to `.env` and add your `ANTHROPIC_API_KEY`
(never commit it). The web dashboard reads `.env` on start; for the agent, export the
variables in your shell and run `python -m recruit_agent.agent`.

### Use it from Claude Desktop

Add to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "recruit-agent": {
      "command": "python",
      "args": ["-m", "recruit_agent.server"],
      "env": { "PYTHONPATH": "C:/path/to/recruit-agent-mcp/src" }
    }
  }
}
```

Then ask: *"Screen the candidates and book interviews for the ones who pass."*

## Next steps

- Real ATS (Greenhouse / Lever), Gmail and Google Calendar clients behind the same interfaces
- LLM-as-judge eval for the quality of `reasons`, plus cost and latency per run
- Approve and send drafts from the dashboard, with an audit trail

---

Built by [Pedro Alasino](https://github.com/pedroalasino), AI Engineer · [Portfolio](https://pedroalasino.github.io/portfolio)
