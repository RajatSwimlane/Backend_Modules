"""
Admin CRUD endpoints used by the dashboard UI.
Covers Candidate / Question / Test creation so you can build a full
flow from the browser without touching the seed script.

Also exposes the activity log (recent + SSE stream).
"""
import asyncio
import json
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, EmailStr
from sqlmodel import Session, select

from ..activity_log import recent as recent_log
from ..activity_log import subscribe as log_subscribe
from ..activity_log import unsubscribe as log_unsubscribe
from ..database import get_session
from ..deps import require_admin
from ..models import Answer, Candidate, Invite, InviteStatus, Question, QuestionType, Result, Test, TestSession

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


# ---------- Candidates ----------

class CandidateIn(BaseModel):
    name: str
    email: EmailStr
    phone: str = ""


@router.post("/candidates", status_code=201)
def create_candidate(payload: CandidateIn, db: Session = Depends(get_session)):
    c = Candidate(name=payload.name, email=str(payload.email), phone=payload.phone)
    db.add(c)
    db.commit()
    db.refresh(c)
    return c


@router.get("/candidates")
def list_candidates(db: Session = Depends(get_session)):
    rows = db.exec(select(Candidate).order_by(Candidate.created_at.desc()).limit(200)).all()
    return rows


# ---------- Questions ----------

class OptionIn(BaseModel):
    id: str
    text: str


class TestCaseIn(BaseModel):
    input: str = ""
    expected_output: str
    hidden: bool = True
    weight: float = 1


class QuestionIn(BaseModel):
    type: QuestionType
    prompt: str
    max_score: float = 1

    # MCQ
    options: Optional[List[OptionIn]] = None
    correct_option_ids: Optional[List[str]] = None
    allow_multiple: bool = False

    # Coding
    language: str = "python"
    starter_code: str = ""
    test_cases: Optional[List[TestCaseIn]] = None
    time_limit_ms: int = 2000


@router.post("/questions", status_code=201)
def create_question(payload: QuestionIn, db: Session = Depends(get_session)):
    q = Question(
        type=payload.type,
        prompt=payload.prompt,
        max_score=payload.max_score,
        options=[o.model_dump() for o in (payload.options or [])] or None,
        correct_option_ids=payload.correct_option_ids,
        allow_multiple=payload.allow_multiple,
        language=payload.language,
        starter_code=payload.starter_code,
        test_cases=[tc.model_dump() for tc in (payload.test_cases or [])] or None,
        time_limit_ms=payload.time_limit_ms,
    )
    db.add(q)
    db.commit()
    db.refresh(q)
    return q


@router.get("/questions")
def list_questions(db: Session = Depends(get_session)):
    rows = db.exec(select(Question).order_by(Question.created_at.desc()).limit(200)).all()
    return rows


# ---------- Tests ----------

class TestIn(BaseModel):
    title: str
    description: str = ""
    duration_minutes: int
    passing_score: float = 0
    question_ids: List[str]


@router.post("/tests", status_code=201)
def create_test(payload: TestIn, db: Session = Depends(get_session)):
    # validate all question_ids exist
    for qid in payload.question_ids:
        if db.get(Question, qid) is None:
            raise HTTPException(status_code=400, detail=f"Question {qid} not found")

    t = Test(
        title=payload.title,
        description=payload.description,
        duration_minutes=payload.duration_minutes,
        passing_score=payload.passing_score,
        question_ids=payload.question_ids,
    )
    db.add(t)
    db.commit()
    db.refresh(t)
    return t


@router.get("/tests")
def list_tests(db: Session = Depends(get_session)):
    rows = db.exec(select(Test).order_by(Test.created_at.desc()).limit(200)).all()
    return rows


@router.get("/tests/{test_id}")
def get_test(test_id: str, db: Session = Depends(get_session)):
    t = db.get(Test, test_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Test not found")
    questions = [db.get(Question, qid) for qid in t.question_ids]
    return {"test": t, "questions": [q for q in questions if q is not None]}


# ---------- Invite / session reset (admin convenience) ----------

@router.post("/invites/{invite_id}/reset")
def reset_invite(invite_id: str, db: Session = Depends(get_session)):
    """
    Wipe any session + answers + result tied to this invite and mark the invite
    as 'sent' again. Useful when a candidate's session got auto-submitted due
    to a clock/timer glitch and you want to let them retake the test using the
    same link.
    """
    invite = db.get(Invite, invite_id)
    if invite is None:
        raise HTTPException(status_code=404, detail="Invite not found")

    session = db.exec(select(TestSession).where(TestSession.invite_id == invite_id)).first()
    if session is not None:
        for ans in db.exec(select(Answer).where(Answer.session_id == session.id)).all():
            db.delete(ans)
        res = db.exec(select(Result).where(Result.session_id == session.id)).first()
        if res is not None:
            db.delete(res)
        db.delete(session)

    invite.status = InviteStatus.sent
    db.add(invite)
    db.commit()
    return {"ok": True, "invite_id": invite_id, "status": invite.status.value}


# ---------- Activity log ----------

@router.get("/activity")
def get_recent_activity(limit: int = Query(200, ge=1, le=500)):
    return {"entries": recent_log(limit=limit)}


@router.get("/activity/stream")
async def stream_activity(request: Request):
    """Server-Sent Events stream — the dashboard subscribes for live updates."""
    queue = await log_subscribe()

    async def event_gen():
        try:
            # flush a recent backlog first so the UI hydrates instantly
            for entry in recent_log(limit=50):
                yield f"data: {json.dumps(entry)}\n\n"

            while True:
                if await request.is_disconnected():
                    break
                try:
                    entry = await asyncio.wait_for(queue.get(), timeout=15)
                    yield f"data: {json.dumps(entry)}\n\n"
                except asyncio.TimeoutError:
                    # keep-alive ping so proxies don't close the connection
                    yield ": keepalive\n\n"
        finally:
            await log_unsubscribe(queue)

    return StreamingResponse(event_gen(), media_type="text/event-stream")
