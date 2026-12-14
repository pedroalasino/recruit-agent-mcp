"""Evals: compare the scorer's decisions against a hand-labeled set.

    python evals/run_evals.py            # LLM scorer if ANTHROPIC_API_KEY is set, else rules
    python evals/run_evals.py --rules    # force the rule scorer

Reports accuracy, false interviews (the costly error: wasting a hiring manager's
hour) and false rejects (losing a good candidate). Exits non-zero below the bar,
so it can gate CI.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from recruit_agent.scorer import RuleScorer, default_scorer  # noqa: E402
from recruit_agent.store import CandidateStore  # noqa: E402

MIN_ACCURACY = 0.875
MAX_FALSE_INTERVIEWS = 0


def run(scorer) -> dict:
    store = CandidateStore()
    labels = [json.loads(l) for l in (ROOT / "evals" / "labeled.jsonl").read_text(encoding="utf-8").splitlines() if l]
    rows = []
    for lab in labels:
        s = scorer.screen(store.get(lab["id"]))
        rows.append({"id": lab["id"], "expected": lab["expected"], "got": s.decision, "score": s.score})
    correct = sum(r["expected"] == r["got"] for r in rows)
    return {
        "scorer": type(scorer).__name__,
        "n": len(rows),
        "accuracy": round(correct / len(rows), 3),
        "false_interviews": [r["id"] for r in rows if r["got"] == "interview" and r["expected"] == "reject"],
        "false_rejects": [r["id"] for r in rows if r["got"] == "reject" and r["expected"] == "interview"],
        "rows": rows,
    }


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--rules", action="store_true")
    a = p.parse_args()
    report = run(RuleScorer() if a.rules else default_scorer())
    for r in report["rows"]:
        mark = "ok " if r["expected"] == r["got"] else "XX "
        print(f"{mark} {r['id']}  expected={r['expected']:<9} got={r['got']:<9} score={r['score']}")
    print(f"\nscorer={report['scorer']}  accuracy={report['accuracy']:.1%}  "
          f"false_interviews={report['false_interviews']}  false_rejects={report['false_rejects']}")
    ok = report["accuracy"] >= MIN_ACCURACY and len(report["false_interviews"]) <= MAX_FALSE_INTERVIEWS
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
