"""Offline tests: no API key, no network. The LLM is replaced by a fake client."""

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from recruit_agent.cv import extract_with_rules, normalize
from recruit_agent.log import logged, mask
from recruit_agent.scorer import LLMScorer, RuleScorer, apply_guardrail
from recruit_agent.store import Calendar, CandidateStore

DATA = Path(__file__).resolve().parents[1] / "data"


@pytest.fixture
def store(tmp_path):
    return CandidateStore(uploads=tmp_path / "uploads.csv")


@pytest.fixture
def calendar(tmp_path):
    seed = tmp_path / "calendar.json"
    shutil.copy(DATA / "calendar.json", seed)
    return Calendar(seed=seed)


def test_rule_scorer_matches_every_label(store):
    labels = [json.loads(l) for l in (DATA.parent / "evals" / "labeled.jsonl").read_text(encoding="utf-8").splitlines() if l]
    scorer = RuleScorer()
    for lab in labels:
        assert scorer.screen(store.get(lab["id"])).decision == lab["expected"], lab["id"]


def test_calendar_blocks_double_booking(calendar):
    slot = calendar.free_slots()[0]
    calendar.book(slot, "c01")
    assert slot not in calendar.free_slots()
    with pytest.raises(ValueError):
        calendar.book(slot, "c04")
    with pytest.raises(ValueError):
        calendar.book(calendar.free_slots()[0], "c01")  # one interview per candidate


def test_calendar_rejects_unknown_slot(calendar):
    with pytest.raises(ValueError):
        calendar.book("2030-01-01T09:00", "c01")


class FakeClient:
    """Mimics anthropic.Anthropic().messages.create returning a forced tool call."""

    def __init__(self, payload):
        self.payload = payload
        self.messages = self

    def create(self, **kwargs):
        assert kwargs["tool_choice"]["name"] == "submit_screening"
        assert "@" not in kwargs["messages"][0]["content"], "email must not be sent to the LLM"
        return SimpleNamespace(content=[SimpleNamespace(type="tool_use", input=self.payload)])


def test_llm_scorer_parses_structured_output(store):
    payload = {"candidate_id": "c01", "decision": "interview", "score": 91,
               "must_haves_met": ["Python"], "must_haves_missing": [], "reasons": "Strong fit."}
    s = LLMScorer(client=FakeClient(payload)).screen(store.get("c01"))
    assert s.decision == "interview" and s.score == 91


def test_guardrail_overrides_llm_on_missing_must_have(store):
    payload = {"candidate_id": "c06", "decision": "interview", "score": 80,
               "must_haves_met": [], "must_haves_missing": [], "reasons": "Great builder."}
    s = LLMScorer(client=FakeClient(payload)).screen(store.get("c06"))
    assert s.decision == "reject"
    assert "English B2+" in s.must_haves_missing
    assert s.reasons.startswith("[guardrail override]")


def test_guardrail_leaves_valid_decision_alone(store):
    s = RuleScorer().screen(store.get("c04"))
    assert apply_guardrail(store.get("c04"), s) == s


def test_cv_rule_parser():
    text = ("Ana Pérez\nAI Engineer, Montevideo, Uruguay - ana@x.io\n5 years building software.\n"
            "English: C1. Shipped a RAG assistant with Claude to production for 3k users.\n"
            "Skills: Python, FastAPI, LangGraph, pgvector")
    c = normalize(extract_with_rules(text))
    assert (c.name, c.country, c.years_experience, c.english) == ("Ana Pérez", "Uruguay", 5, "C1")
    assert {"python", "fastapi", "langgraph", "vector-db", "rag"} <= set(c.skills)
    assert c.llm_in_production


def test_uploaded_candidate_is_added_and_screened(store):
    from recruit_agent.models import Candidate

    new_id = store.next_id()
    assert new_id == "c09"
    store.add(Candidate(id=new_id, name="Ana", email="a@x.io", country="Uruguay", years_experience=5,
                        english="C1", skills=["python", "rag"], llm_in_production=True))
    assert RuleScorer().screen(store.get("c09")).decision == "interview"


def test_log_masks_emails(tmp_path):
    path = tmp_path / "log.jsonl"
    with logged("t", {"to": "lucia.fernandez@example.com"}, path=path):
        pass
    rec = json.loads(path.read_text(encoding="utf-8"))
    assert rec["args"]["to"] == "l***@example.com"
    assert rec["ok"] is True
    assert mask(["a.b@x.io"]) == ["a***@x.io"]


def test_log_records_failures(tmp_path):
    path = tmp_path / "log.jsonl"
    with pytest.raises(KeyError):
        with logged("t", {}, path=path):
            raise KeyError("boom")
    assert json.loads(path.read_text(encoding="utf-8"))["ok"] is False
