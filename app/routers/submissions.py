"""
T9 — Answer submission API.
Endpoints (all require Bearer <session_token>):
  POST /api/submissions/answer   idempotent upsert per (session, question)
  GET  /api/submissions/mine     return already-saved answers (reconnect support)
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from ..database import get_session
from ..deps import get_current_session
from ..models import Answer, Question, QuestionType, Test, TestSession
from ..schemas import AnswerIn, AnswerOut, MyAnswerItem, MyAnswersOut

router = APIRouter(prefix="/api/submissions", tags=["submissions"])


@router.post("/answer", response_model=AnswerOut)
def save_answer(
    payload: AnswerIn,
    current: TestSession = Depends(get_current_session),
    db: Session = Depends(get_session),
) -> AnswerOut:
    test = db.get(Test, current.test_id)
    if test is None:
        raise HTTPException(status_code=404, detail="Test not found")
    if payload.question_id not in (test.question_ids or []):
        raise HTTPException(status_code=400, detail="question_id is not part of this test")

    question = db.get(Question, payload.question_id)
    if question is None:
        raise HTTPException(status_code=404, detail="Question not found")

    # Type-aware validation so a reconnect saving MCQ doesn't wipe code fields, etc.
    if question.type == QuestionType.mcq:
        if payload.selected_option_ids is None:
            raise HTTPException(status_code=400, detail="selected_option_ids is required for MCQ")
    else:  # coding
        if payload.code is None:
            raise HTTPException(status_code=400, detail="code is required for coding questions")

    # Idempotent upsert on (session, question)
    existing = db.exec(
        select(Answer).where(
            Answer.session_id == current.id,
            Answer.question_id == payload.question_id,
        )
    ).first()

    if existing is None:
        existing = Answer(session_id=current.id, question_id=payload.question_id)

    if question.type == QuestionType.mcq:
        existing.selected_option_ids = payload.selected_option_ids
    else:
        existing.code = payload.code or ""
        if payload.language:
            existing.language = payload.language

    existing.submitted_at = datetime.utcnow()
    db.add(existing)
    db.commit()
    db.refresh(existing)

    return AnswerOut(
        ok=True,
        answer_id=existing.id,
        question_id=payload.question_id,
        submitted_at=existing.submitted_at,
    )


@router.get("/mine", response_model=MyAnswersOut)
def get_my_answers(
    current: TestSession = Depends(get_current_session),
    db: Session = Depends(get_session),
) -> MyAnswersOut:
    rows = db.exec(select(Answer).where(Answer.session_id == current.id)).all()
    return MyAnswersOut(
        session_id=current.id,
        answers=[
            MyAnswerItem(
                question_id=r.question_id,
                selected_option_ids=r.selected_option_ids,
                code=r.code,
                language=r.language,
                submitted_at=r.submitted_at,
            )
            for r in rows
        ],
    )
