"""Typed data contracts shared by the MCP server, the agent and the evals."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

CEFR = ["A1", "A2", "B1", "B2", "C1", "C2"]
LATAM = {
    "Argentina", "Bolivia", "Brasil", "Brazil", "Chile", "Colombia", "Costa Rica",
    "Ecuador", "El Salvador", "Guatemala", "Honduras", "México", "Mexico",
    "Nicaragua", "Panamá", "Panama", "Paraguay", "Perú", "Peru",
    "República Dominicana", "Uruguay", "Venezuela",
}


class Candidate(BaseModel):
    id: str
    name: str
    email: str
    country: str
    years_experience: int
    english: str
    skills: list[str]
    llm_in_production: bool
    notes: str = ""


class Screening(BaseModel):
    """Structured output of the scorer. The LLM must return exactly this shape."""

    candidate_id: str
    decision: Literal["interview", "reject"]
    score: int = Field(ge=0, le=100, description="Overall fit, 0-100")
    must_haves_met: list[str]
    must_haves_missing: list[str]
    reasons: str = Field(max_length=400)


class InterviewDraft(BaseModel):
    candidate_id: str
    slot: str
    subject: str
    body: str
    status: Literal["draft_pending_human_approval"] = "draft_pending_human_approval"
