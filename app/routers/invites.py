"""
T6 — Email invite service (admin API).
Endpoints:
  POST /api/invites                 create a scheduled invite
  GET  /api/invites                 list (optionally filtered)
  POST /api/invites/{id}/dispatch   force-send now (admin override)
  POST /api/invites/{id}/cancel     cancel a pending invite
"""
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session, select

from ..config import get_settings
from ..database import get_session
from ..deps import require_admin
from ..email_service import send_invite_email
from ..models import Candidate, Invite, InviteStatus, Test
from ..schemas import InviteCreate, InviteOut
from ..security import sign_invite_token

settings = get_settings()
router = APIRouter(prefix="/api/invites", tags=["invites"], dependencies=[Depends(require_admin)])


@router.post("", response_model=InviteOut, status_code=201)
def create_invite(payload: InviteCreate, db: Session = Depends(get_session)) -> InviteOut:
    candidate = db.get(Candidate, payload.candidate_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="Candidate not found")
    test = db.get(Test, payload.test_id)
    if test is None:
        raise HTTPException(status_code=404, detail="Test not found")

    scheduled = payload.scheduled_at
    if scheduled.tzinfo is None:
        scheduled = scheduled.replace(tzinfo=timezone.utc)

    if payload.expires_at is not None:
        expires = payload.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
    else:
        expires = scheduled + timedelta(days=settings.invite_token_ttl_days)

    if expires <= scheduled:
        raise HTTPException(status_code=400, detail="expires_at must be after scheduled_at")

    # Strip tzinfo for storage — SQLite stores naive datetimes.
    invite = Invite(
        candidate_id=candidate.id,
        test_id=test.id,
        scheduled_at=scheduled.astimezone(timezone.utc).replace(tzinfo=None),
        expires_at=expires.astimezone(timezone.utc).replace(tzinfo=None),
        token_jti="pending-" + candidate.id[:8] + "-" + test.id[:8],
        status=InviteStatus.pending,
    )
    db.add(invite)
    db.commit()
    db.refresh(invite)

    # Reserve a jti for the first eventual send. The dispatcher will regenerate
    # a token when it actually sends, to keep TTL aligned with expires_at.
    _, jti = sign_invite_token(invite.id, candidate.id, test.id, expires)
    invite.token_jti = jti
    db.add(invite)
    db.commit()
    db.refresh(invite)

    return InviteOut(
        id=invite.id,
        candidate_id=invite.candidate_id,
        test_id=invite.test_id,
        scheduled_at=invite.scheduled_at,
        expires_at=invite.expires_at,
        status=invite.status.value,
    )


@router.get("", response_model=List[InviteOut])
def list_invites(
    status: Optional[InviteStatus] = None,
    test_id: Optional[str] = Query(None),
    candidate_id: Optional[str] = Query(None),
    db: Session = Depends(get_session),
) -> List[InviteOut]:
    q = select(Invite)
    if status is not None:
        q = q.where(Invite.status == status)
    if test_id:
        q = q.where(Invite.test_id == test_id)
    if candidate_id:
        q = q.where(Invite.candidate_id == candidate_id)
    q = q.order_by(Invite.scheduled_at.desc()).limit(200)
    rows = db.exec(q).all()
    return [
        InviteOut(
            id=r.id,
            candidate_id=r.candidate_id,
            test_id=r.test_id,
            scheduled_at=r.scheduled_at,
            expires_at=r.expires_at,
            status=r.status.value,
        )
        for r in rows
    ]


@router.post("/{invite_id}/dispatch")
async def dispatch_invite(invite_id: str, db: Session = Depends(get_session)):
    invite = db.get(Invite, invite_id)
    if invite is None:
        raise HTTPException(status_code=404, detail="Invite not found")
    if invite.status in (InviteStatus.submitted, InviteStatus.cancelled):
        raise HTTPException(status_code=409, detail=f"Cannot dispatch: invite is {invite.status.value}")

    candidate = db.get(Candidate, invite.candidate_id)
    test = db.get(Test, invite.test_id)

    expires_utc = invite.expires_at.replace(tzinfo=timezone.utc)
    token, jti = sign_invite_token(invite.id, candidate.id, test.id, expires_utc)
    invite.token_jti = jti

    try:
        await send_invite_email(candidate=candidate, test=test, invite=invite, token=token)
    except Exception as exc:
        # SMTP auth rejected, template missing, network down, etc. Surface the
        # real reason to the admin so they can fix credentials / config.
        raise HTTPException(
            status_code=502,
            detail=f"Email delivery failed: {exc}. "
                   "Tip: set MAIL_BACKEND=file in .env to write emails to the "
                   "./outbox/ folder instead of sending them.",
        )

    invite.status = InviteStatus.sent
    invite.sent_at = datetime.utcnow()
    db.add(invite)
    db.commit()

    return {"ok": True, "invite_id": invite.id, "status": invite.status.value}


@router.post("/{invite_id}/cancel")
def cancel_invite(invite_id: str, db: Session = Depends(get_session)):
    invite = db.get(Invite, invite_id)
    if invite is None:
        raise HTTPException(status_code=404, detail="Invite not found")
    if invite.status in (InviteStatus.submitted, InviteStatus.expired, InviteStatus.cancelled):
        raise HTTPException(status_code=409, detail=f"Already {invite.status.value}")
    invite.status = InviteStatus.cancelled
    db.add(invite)
    db.commit()
    return {"ok": True}
