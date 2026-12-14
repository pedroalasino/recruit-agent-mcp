"""Simulate Claude making a mistake and watch the guardrail catch it. No API key needed."""

from types import SimpleNamespace

from recruit_agent.scorer import LLMScorer
from recruit_agent.store import CandidateStore


class FakeClaude:
    """Pretends to be Claude and (wrongly) says 'interview' for everyone."""

    def __init__(self):
        self.messages = self

    def create(self, **kwargs):
        cand = kwargs["messages"][0]["content"]
        assert "@" not in cand, "the email must never reach the model"
        answer = {"candidate_id": "?", "decision": "interview", "score": 88,
                  "must_haves_met": [], "must_haves_missing": [],
                  "reasons": "Great builder, let's talk!"}
        return SimpleNamespace(content=[SimpleNamespace(type="tool_use", input=answer)])


scorer = LLMScorer(client=FakeClaude())
for c in CandidateStore().all():
    r = scorer.screen(c)
    print(f"{c.name:<18} -> {r.decision:<9} | {r.reasons}")
