"""
T8 critical job: auto-submit any in-progress session whose deadline has
passed. Partial answers (saved via T9) are scored as-is; un-attempted
questions count as 0.
"""
import logging
from datetime import datetime

from sqlmodel import Session, select

from ..activity_log import record as record_activity
from ..database import engine
from ..email_service import send_completion_email
from ..models import Candidate, Invite, InviteStatus, ResultTrigger, SessionStatus, Test, TestSession
from ..scoring import finalize_session

log = logging.getLogger(__name__)


async def run_expiry_job() -> None:
    now = datetime.utcnow()
    with Session(engine) as db:
        expired = db.exec(
            select(TestSession)
            .where(TestSession.status == SessionStatus.in_progress)
            .where(TestSession.deadline_at <= now)
            .limit(50)
        ).all()

        for sess in expired:
            try:
                sess.status = SessionStatus.auto_submitted
                sess.submitted_at = now
                db.add(sess)

                invite = db.get(Invite, sess.invite_id)
                if invite is not None:
                    invite.status = InviteStatus.submitted
                    db.add(invite)
                db.commit()

                finalize_session(db, sess.id, trigger=ResultTrigger.expiry)

                candidate = db.get(Candidate, sess.candidate_id)
                test = db.get(Test, sess.test_id)
                try:
                    await send_completion_email(candidate=candidate, test=test, session=sess)
                except Exception as exc:  # noqa: BLE001
                    log.warning("[expiry] completion email failed: %s", exc)

                log.info("[expiry] auto-submitted session %s (%s)", sess.id, candidate.email if candidate else "?")
                record_activity(
                    kind="job.auto_submit",
                    message=f"Session auto-submitted (timer expired): {candidate.email if candidate else sess.id}",
                    session_id=sess.id,
                )
            except Exception as exc:  # noqa: BLE001
                log.error("[expiry] failed to finalize %s: %s", sess.id, exc)
                record_activity(
                    kind="job.auto_submit_failed",
                    message=f"Auto-submit failed for session {sess.id}: {exc}",
                    session_id=sess.id,
                )
