"""
T8 — Test session & timer engine (candidate-facing, no admin auth).
Endpoints:
  POST /api/sessions/start            redeem invite token, create/resume session
  GET  /api/sessions/time-remaining   authoritative countdown
  POST /api/sessions/submit           explicit submission (triggers scoring)
"""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from jose import ExpiredSignatureError, JWTError
from sqlmodel import Session, select

from ..database import get_session
from ..deps import get_current_session
from ..email_service import send_completion_email
from ..models import (
    Candidate,
    Invite,
    InviteStatus,
    Question,
    QuestionType,
    ResultTrigger,
    SessionStatus,
    Test,
    TestSession,
)
from ..schemas import (
    QuestionOut,
    SessionStartIn,
    SessionStartOut,
    TimeRemainingOut,
)
from ..scoring import finalize_session
from ..security import sign_session_token, verify_invite_token

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


def _sanitize_question(q: Question) -> QuestionOut:
    """Strip answer keys + hidden test cases before returning to candidate."""
    base = {"id": q.id, "type": q.type.value, "prompt": q.prompt, "max_score": q.max_score}
    if q.type == QuestionType.mcq:
        return QuestionOut(
            **base,
            options=[{"id": o.get("id"), "text": o.get("text")} for o in (q.options or [])],
            allow_multiple=q.allow_multiple,
        )
    return QuestionOut(
        **base,
        language=q.language,
        starter_code=q.starter_code,
        sample_test_cases=[
            {"input": tc.get("input", ""), "expected_output": tc.get("expected_output", "")}
            for tc in (q.test_cases or [])
            if not tc.get("hidden", True)
        ],
    )


@router.post("/start", response_model=SessionStartOut)
def start_session(payload: SessionStartIn, db: Session = Depends(get_session)) -> SessionStartOut:
    try:
        claims = verify_invite_token(payload.token)
    except ExpiredSignatureError:
        raise HTTPException(status_code=410, detail="Invite link has expired")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid invite token")

    invite = db.get(Invite, claims["invite_id"])
    if invite is None:
        raise HTTPException(status_code=404, detail="Invite not found")
    if invite.token_jti != claims["jti"]:
        raise HTTPException(status_code=401, detail="Token superseded")

    if invite.status == InviteStatus.cancelled:
        raise HTTPException(status_code=409, detail="Invite was cancelled")
    if invite.status == InviteStatus.expired:
        raise HTTPException(status_code=410, detail="Invite has expired")

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if now < invite.scheduled_at:
        raise HTTPException(status_code=425, detail="Assessment has not started yet")
    if now > invite.expires_at:
        invite.status = InviteStatus.expired
        db.add(invite)
        db.commit()
        raise HTTPException(status_code=410, detail="Invite window has closed")

    test = db.get(Test, invite.test_id)
    if test is None:
        raise HTTPException(status_code=404, detail="Test not found")

    # Reuse existing session (reconnect support) or create a new one.
    existing = db.exec(
        select(TestSession).where(TestSession.invite_id == invite.id)
    ).first()

    if existing is None:
        started_at = datetime.utcnow()
        natural_deadline = started_at + timedelta(minutes=test.duration_minutes)
        deadline_at = min(natural_deadline, invite.expires_at)

        session_obj = TestSession(
            invite_id=invite.id,
            candidate_id=invite.candidate_id,
            test_id=invite.test_id,
            started_at=started_at,
            duration_minutes=test.duration_minutes,
            deadline_at=deadline_at,
            session_token_jti="pending-" + invite.id[:8],
        )
        db.add(session_obj)
        if invite.status != InviteStatus.opened:
            invite.status = InviteStatus.opened
            db.add(invite)
        db.commit()
        db.refresh(session_obj)
    else:
        session_obj = existing
        if session_obj.status != SessionStatus.in_progress:
            raise HTTPException(status_code=409, detail=f"Session is {session_obj.status.value}")

    remaining_ms = int((session_obj.deadline_at - datetime.utcnow()).total_seconds() * 1000)
    remaining_minutes = max(1, (remaining_ms + 59_999) // 60_000)

    token, jti = sign_session_token(
        session_id=session_obj.id,
        candidate_id=session_obj.candidate_id,
        test_id=session_obj.test_id,
        duration_minutes=remaining_minutes,
    )
    session_obj.session_token_jti = jti
    db.add(session_obj)
    db.commit()
    db.refresh(session_obj)

    # Load questions in the order declared on the Test
    questions_out = []
    for qid in test.question_ids:
        q = db.get(Question, qid)
        if q is not None:
            questions_out.append(_sanitize_question(q))

    return SessionStartOut(
        session_token=token,
        session_id=session_obj.id,
        started_at=session_obj.started_at,
        deadline_at=session_obj.deadline_at,
        time_remaining_ms=max(0, remaining_ms),
        test_id=test.id,
        test_title=test.title,
        test_description=test.description,
        duration_minutes=test.duration_minutes,
        questions=questions_out,
    )


@router.get("/time-remaining", response_model=TimeRemainingOut)
def get_time_remaining(current: TestSession = Depends(get_current_session)) -> TimeRemainingOut:
    remaining_ms = max(0, int((current.deadline_at - datetime.utcnow()).total_seconds() * 1000))
    return TimeRemainingOut(
        session_id=current.id,
        deadline_at=current.deadline_at,
        time_remaining_ms=remaining_ms,
        status=current.status.value,
    )


@router.post("/submit")
async def submit_session(
    current: TestSession = Depends(get_current_session),
    db: Session = Depends(get_session),
):
    current.status = SessionStatus.submitted
    current.submitted_at = datetime.utcnow()
    db.add(current)

    invite = db.get(Invite, current.invite_id)
    if invite is not None:
        invite.status = InviteStatus.submitted
        db.add(invite)
    db.commit()

    result = finalize_session(db, current.id, trigger=ResultTrigger.submission)

    candidate = db.get(Candidate, current.candidate_id)
    test = db.get(Test, current.test_id)
    try:
        await send_completion_email(candidate=candidate, test=test, session=current)
    except Exception as exc:  # noqa: BLE001
        # Non-fatal: submission succeeded even if email delivery hiccups.
        import logging
        logging.getLogger(__name__).warning("completion email failed: %s", exc)

    return {
        "ok": True,
        "session_id": current.id,
        "status": current.status.value,
        "result_id": result.id,
    }
