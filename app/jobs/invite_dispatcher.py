"""
T6 background job: every minute, send any invite whose scheduled_at has arrived.
"""
import logging
from datetime import datetime, timezone

from sqlmodel import Session, select

from ..activity_log import record as record_activity
from ..database import engine
from ..email_service import send_invite_email
from ..models import Candidate, Invite, InviteStatus, Test
from ..security import sign_invite_token

log = logging.getLogger(__name__)


async def run_invite_dispatcher() -> None:
    now = datetime.utcnow()
    with Session(engine) as db:
        due = db.exec(
            select(Invite)
            .where(Invite.status == InviteStatus.pending)
            .where(Invite.scheduled_at <= now)
            .where(Invite.expires_at > now)
            .limit(50)
        ).all()

        for invite in due:
            candidate = db.get(Candidate, invite.candidate_id)
            test = db.get(Test, invite.test_id)
            if not candidate or not test:
                continue

            try:
                expires_utc = invite.expires_at.replace(tzinfo=timezone.utc)
                token, jti = sign_invite_token(invite.id, candidate.id, test.id, expires_utc)
                invite.token_jti = jti

                await send_invite_email(candidate=candidate, test=test, invite=invite, token=token)

                invite.status = InviteStatus.sent
                invite.sent_at = datetime.utcnow()
                db.add(invite)
                db.commit()
                log.info("[invites] sent to %s for '%s'", candidate.email, test.title)
                record_activity(
                    kind="job.invite_sent",
                    message=f"Invite email sent to {candidate.email} for '{test.title}'",
                    invite_id=invite.id,
                )
            except Exception as exc:  # noqa: BLE001
                log.error("[invites] failed for invite %s: %s", invite.id, exc)
                record_activity(
                    kind="job.invite_failed",
                    message=f"Invite email FAILED for {candidate.email}: {exc}",
                    invite_id=invite.id,
                )

        # Mark stale unresolved invites as expired
        stale = db.exec(
            select(Invite)
            .where(Invite.status.in_([
                InviteStatus.pending, InviteStatus.sent,
                InviteStatus.reminded, InviteStatus.opened,
            ]))
            .where(Invite.expires_at <= now)
        ).all()
        for inv in stale:
            inv.status = InviteStatus.expired
            db.add(inv)
        if stale:
            db.commit()
