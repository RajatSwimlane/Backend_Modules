"""
Async SMTP + HTML templates (T7).
Covers three emails: invite, reminder (24h/1h), completion confirmation.

Two backends:
  * "smtp" -> real send via aiosmtplib
  * "file" -> write the rendered HTML to ./outbox/<ts>-<to>.html  (dev mode:
    lets you demo the whole flow without configuring a real SMTP provider).
"""
import logging
import re
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import quote

import aiosmtplib
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .activity_log import record as record_activity
from .config import get_settings

log = logging.getLogger(__name__)
settings = get_settings()

TEMPLATE_DIR = Path(__file__).parent / "templates"
OUTBOX_DIR = Path(__file__).parent.parent / "outbox"
_env = Environment(
    loader=FileSystemLoader(str(TEMPLATE_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)


def _format_dt(dt: datetime) -> str:
    if dt is None:
        return ""
    return dt.strftime("%b %d, %Y %H:%M UTC")


def _build_link(token: str) -> str:
    base = settings.candidate_portal_url or settings.app_base_url
    return f"{base}/take?token={quote(token)}"


def _safe_name(s: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "_", s)[:80]


async def _send(to: str, subject: str, html: str) -> None:
    backend = (settings.mail_backend or "smtp").lower()

    if backend == "file":
        OUTBOX_DIR.mkdir(exist_ok=True)
        ts = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
        filename = f"{ts}-{_safe_name(to)}-{_safe_name(subject)}.html"
        path = OUTBOX_DIR / filename
        body = (
            f"<!-- To: {to} -->\n"
            f"<!-- Subject: {subject} -->\n"
            f"<!-- From: {settings.mail_from} -->\n"
            f"{html}"
        )
        path.write_text(body, encoding="utf-8")
        log.info("[mail/file] wrote %s", path)
        record_activity(
            kind="mail.file",
            message=f"Email written to outbox: {filename} (to {to})",
            to=to, subject=subject, file=str(path.name),
        )
        return

    msg = EmailMessage()
    msg["From"] = settings.mail_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content("HTML email. Please enable HTML to view.")
    msg.add_alternative(html, subtype="html")

    await aiosmtplib.send(
        msg,
        hostname=settings.smtp_host,
        port=settings.smtp_port,
        username=settings.smtp_user or None,
        password=settings.smtp_pass or None,
        start_tls=settings.smtp_use_tls,
    )
    record_activity(
        kind="mail.smtp",
        message=f"Email sent via SMTP to {to}",
        to=to, subject=subject,
    )


async def send_invite_email(*, candidate, test, invite, token: str) -> None:
    html = _env.get_template("invite.html").render(
        candidate_name=candidate.name,
        test_title=test.title,
        duration_minutes=test.duration_minutes,
        scheduled_at=_format_dt(invite.scheduled_at),
        expires_at=_format_dt(invite.expires_at),
        test_link=_build_link(token),
    )
    await _send(candidate.email, f"Your {test.title} assessment is ready", html)


async def send_reminder_email(*, candidate, test, invite, window_hours: int, token: str) -> None:
    window_label = f"{round(window_hours / 24)} day(s)" if window_hours >= 24 else f"{window_hours} hour(s)"
    html = _env.get_template("reminder.html").render(
        candidate_name=candidate.name,
        test_title=test.title,
        duration_minutes=test.duration_minutes,
        expires_at=_format_dt(invite.expires_at),
        window_label=window_label,
        test_link=_build_link(token),
    )
    await _send(
        candidate.email,
        f"Reminder: your {test.title} assessment expires in {window_label}",
        html,
    )


async def send_completion_email(*, candidate, test, session) -> None:
    status_label = (
        "Auto-submitted when the timer expired"
        if session.status.value == "auto_submitted"
        else "Submitted"
    )
    html = _env.get_template("completion.html").render(
        candidate_name=candidate.name,
        test_title=test.title,
        submitted_at=_format_dt(session.submitted_at or datetime.utcnow()),
        status_label=status_label,
    )
    await _send(candidate.email, f"We've received your {test.title} submission", html)
