"""Web demo: a small dashboard on top of the SAME tools the MCP server exposes.

Run:  uvicorn recruit_agent.web:app --reload   then open http://127.0.0.1:8000
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[2]


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Read KEY=value lines from .env into the environment (keys stay out of the code)."""
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                if v.strip():
                    os.environ.setdefault(k.strip(), v.strip())


load_dotenv()

from . import cv, server  # noqa: E402  (after .env so the scorer sees the key)
from .log import LOG_PATH, logged  # noqa: E402
from .models import Candidate  # noqa: E402
from .store import DATA_DIR  # noqa: E402

MAX_CV_BYTES = 5 * 1024 * 1024

app = FastAPI(title="recruit-agent demo")
STATIC = Path(__file__).parent / "static"


class ScheduleIn(BaseModel):
    slot: str | None = None  # if empty, take the first free slot


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/job")
def job():
    return {"markdown": (DATA_DIR / "job.md").read_text(encoding="utf-8")}


@app.get("/api/candidates")
def candidates():
    return server.list_candidates()


@app.post("/api/screen/{candidate_id}")
def screen(candidate_id: str):
    try:
        return server.screen_candidate(candidate_id)
    except KeyError as e:
        raise HTTPException(404, str(e))


@app.get("/api/slots")
def slots():
    return server.list_free_slots()


@app.post("/api/schedule/{candidate_id}")
def schedule(candidate_id: str, body: ScheduleIn):
    free = server.list_free_slots()
    slot = body.slot or (free[0] if free else None)
    if not slot:
        raise HTTPException(409, "No free slots left")
    try:
        return server.schedule_interview(candidate_id, slot)
    except (ValueError, KeyError) as e:
        raise HTTPException(409, str(e))


@app.get("/api/drafts")
def drafts():
    return [d.model_dump() for d in server.outbox.all()]


@app.get("/api/log")
def log(limit: int = 25):
    if not LOG_PATH.exists():
        return []
    lines = LOG_PATH.read_text(encoding="utf-8").splitlines()[-limit:]
    return [json.loads(l) for l in reversed(lines)]


@app.post("/api/upload-cv")
async def upload_cv(file: UploadFile = File(...)):
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(415, "Upload a PDF file")
    data = await file.read()
    if len(data) > MAX_CV_BYTES:
        raise HTTPException(413, "PDF is larger than 5 MB")
    with logged("upload_cv", {"filename": file.filename, "bytes": len(data)}) as rec:
        try:
            extracted, method = cv.extract(cv.pdf_to_text(data))
        except ValueError as e:
            raise HTTPException(422, str(e))
        extracted = cv.normalize(extracted)
        store = server.candidates
        candidate = Candidate(id=store.next_id(), **extracted.model_dump())
        store.add(candidate)
        rec["candidate_id"] = candidate.id
        rec["method"] = method
    return {"candidate": candidate.model_dump(exclude={"email"}), "method": method}


@app.post("/api/reset")
def reset():
    for f in ("calendar.state.json", "outbox.jsonl", "uploads.csv"):
        (DATA_DIR / f).unlink(missing_ok=True)
    server.calendar = server.Calendar()  # recreate state from the seed file
    return {"ok": True}
