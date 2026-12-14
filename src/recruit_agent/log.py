"""Append-only JSONL action log. Every tool call is recorded with timing and outcome.

Emails are masked before writing, so the log can be shared for debugging
without leaking candidate contact data.
"""

from __future__ import annotations

import json
import re
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

LOG_PATH = Path(__file__).resolve().parents[2] / "logs" / "actions.jsonl"
_EMAIL = re.compile(r"([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*(@[A-Za-z0-9.-]+)")


def mask(value):
    if isinstance(value, str):
        return _EMAIL.sub(r"\1***\2", value)
    if isinstance(value, dict):
        return {k: mask(v) for k, v in value.items()}
    if isinstance(value, list):
        return [mask(v) for v in value]
    return value


@contextmanager
def logged(tool: str, args: dict, path: Path = LOG_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"ts": datetime.now(timezone.utc).isoformat(), "tool": tool, "args": mask(args)}
    start = time.perf_counter()
    try:
        yield record
        record["ok"] = True
    except Exception as e:
        record["ok"] = False
        record["error"] = f"{type(e).__name__}: {e}"
        raise
    finally:
        record["ms"] = round((time.perf_counter() - start) * 1000, 1)
        record = mask(record)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
