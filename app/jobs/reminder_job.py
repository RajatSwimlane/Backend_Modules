"""
T7 background job: at each configured window (default 24h and 1h before
expiry), email a reminder. Each window fires at most once per invite.
"""
import logging
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, select

from ..activity_log import record as record_activity
from ..config import get_settings
from ..database import engine
from ..email_service import send_reminder_email
from ..models import Candidate, Invite, InviteStatus, Test
from ..security import sign_invite_token

log = logging.getLogger(__name__)
settings = get_settings()


async def run_reminder_job() -> None:
    now = datetime.utcnow()
    windows = settings.reminder_windows

    for window_hours in windows:
        lower = now + timedelta(hours=window_hours - 1)
        upper = now + timedelta(hours=window_hours)

        with Session(engine) as db:
            candidates = db.exec(
                select(Invite)
                .where(Invite.status.in_([
                    InviteStatus.sent, InviteStatus.reminded, InviteStatus.opened,
                ]))
                .where(Invite.expires_at > lower)
                .where(Invite.expires_at <= upper)
                .limit(100)
            ).all()

            for invite in candidates:
                # skip if this window has already fired
                already = any(
                    r.get("window_hours") == window_hours
                    for r in (invite.reminders_sent or [])
                )
                if already:
                    continue

                candidate = db.get(Candidate, invite.candidate_id)
                test = db.get(Test, invite.test_id)
                if not candidate or not test:
                    continue

                try:
                    expires_utc = invite.expires_at.replace(tzinfo=timezone.utc)
                    token, jti = sign_invite_token(invite.id, candidate.id, test.id, expires_utc)
                    invite.token_jti = jti

                    await send_reminder_email(
                        candidate=candidate, test=test, invite=invite,
                        window_hours=window_hours, token=token,
                    )

                    invite.reminders_sent = [
                        *(invite.reminders_sent or []),
                        {"window_hours": window_hours, "sent_at": datetime.utcnow().isoformat()},
                    ]
                    if invite.status == InviteStatus.sent:
                        invite.status = InviteStatus.reminded
                    db.add(invite)
                    db.commit()
                    log.info("[reminders] %sh reminder -> %s", window_hours, candidate.email)
                    record_activity(
                        kind="job.reminder_sent",
                        message=f"{window_hours}h reminder sent to {candidate.email}",
                        invite_id=invite.id,
                    )
                except Exception as exc:  # noqa: BLE001
                    log.error("[reminders] failed for %s: %s", invite.id, exc)
                    record_activity(
                        kind="job.reminder_failed",
                        message=f"Reminder FAILED for {candidate.email}: {exc}",
                        invite_id=invite.id,
                    )
