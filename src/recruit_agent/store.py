"""Data access: candidates (CSV), calendar (JSON) and an email outbox of drafts.

Gmail and Google Calendar are swapped for local files so the project runs with
no credentials. Each class is the seam where a real API client would plug in.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from .models import Candidate, InterviewDraft

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


FIELDS = ["id", "name", "email", "country", "years_experience", "english", "skills", "llm_in_production", "notes"]


class CandidateStore:
    """Seed candidates come from candidates.csv; uploaded CVs go to uploads.csv (reset deletes it)."""

    def __init__(self, path: Path = DATA_DIR / "candidates.csv", uploads: Path | None = None):
        self.path = path
        self.uploads = uploads or path.with_name("uploads.csv")

    def all(self) -> list[Candidate]:
        rows = self._read(self.path)
        if self.uploads.exists():
            rows += self._read(self.uploads)
        return rows

    @staticmethod
    def _read(path: Path) -> list[Candidate]:
        with path.open(encoding="utf-8") as f:
            return [
                Candidate(
                    id=row["id"],
                    name=row["name"],
                    email=row["email"],
                    country=row["country"],
                    years_experience=int(row["years_experience"]),
                    english=row["english"].strip().upper(),
                    skills=[s.strip().lower() for s in row["skills"].split(",") if s.strip()],
                    llm_in_production=row["llm_in_production"].strip().lower() == "yes",
                    notes=row.get("notes", ""),
                )
                for row in csv.DictReader(f)
            ]

    def add(self, c: Candidate) -> None:
        new = not self.uploads.exists()
        with self.uploads.open("a", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(FIELDS)
            w.writerow([
                c.id, c.name, c.email, c.country, c.years_experience, c.english,
                ",".join(c.skills), "yes" if c.llm_in_production else "no", c.notes,
            ])

    def next_id(self) -> str:
        nums = [int(c.id[1:]) for c in self.all() if c.id[1:].isdigit()]
        return f"c{max(nums, default=0) + 1:02d}"

    def get(self, candidate_id: str) -> Candidate:
        for c in self.all():
            if c.id == candidate_id:
                return c
        raise KeyError(f"Unknown candidate: {candidate_id}")


class Calendar:
    """Local stand-in for Google Calendar. Writes go to a copy, never the seed file."""

    def __init__(self, seed: Path = DATA_DIR / "calendar.json", state: Path | None = None):
        self.state = state or seed.with_name("calendar.state.json")
        if not self.state.exists():
            self.state.write_text(seed.read_text(encoding="utf-8"), encoding="utf-8")

    def _load(self) -> dict:
        return json.loads(self.state.read_text(encoding="utf-8"))

    def free_slots(self) -> list[str]:
        data = self._load()
        booked = {b["slot"] for b in data["booked"]}
        return [s for s in data["free_slots"] if s not in booked]

    def book(self, slot: str, candidate_id: str) -> None:
        data = self._load()
        if slot not in data["free_slots"]:
            raise ValueError(f"{slot} is not an offered slot")
        if any(b["slot"] == slot for b in data["booked"]):
            raise ValueError(f"{slot} is already booked")
        if any(b["candidate_id"] == candidate_id for b in data["booked"]):
            raise ValueError(f"{candidate_id} already has an interview")
        data["booked"].append({"slot": slot, "candidate_id": candidate_id})
        self.state.write_text(json.dumps(data, indent=2), encoding="utf-8")


class Outbox:
    """Emails are only drafted. A human approves and sends them: the agent never sends."""

    def __init__(self, path: Path = DATA_DIR / "outbox.jsonl"):
        self.path = path

    def add(self, draft: InterviewDraft) -> None:
        with self.path.open("a", encoding="utf-8") as f:
            f.write(draft.model_dump_json() + "\n")

    def all(self) -> list[InterviewDraft]:
        if not self.path.exists():
            return []
        return [InterviewDraft.model_validate_json(l) for l in self.path.read_text(encoding="utf-8").splitlines() if l]
