"""
APScheduler wiring. Started with the FastAPI app lifespan.
"""
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from .jobs.expiry_job import run_expiry_job
from .jobs.invite_dispatcher import run_invite_dispatcher
from .jobs.reminder_job import run_reminder_job

log = logging.getLogger(__name__)

_scheduler: AsyncIOScheduler | None = None


def start_scheduler() -> AsyncIOScheduler:
    global _scheduler
    if _scheduler is not None:
        return _scheduler

    sched = AsyncIOScheduler(timezone="UTC")

    # Every minute: dispatch any due invites
    sched.add_job(run_invite_dispatcher, CronTrigger.from_crontab("* * * * *"), id="invites")

    # Every 10 minutes: reminder sweep
    sched.add_job(run_reminder_job, CronTrigger.from_crontab("*/10 * * * *"), id="reminders")

    # Every minute: auto-submit expired sessions (authoritative timer enforcement)
    sched.add_job(run_expiry_job, CronTrigger.from_crontab("* * * * *"), id="expiry")

    sched.start()
    _scheduler = sched
    log.info("[hr-backend] scheduler started: invites, reminders, expiry")
    return sched


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
