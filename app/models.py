"""
All database tables. SQLModel classes double as ORM models and Pydantic
base schemas — route handlers can return them directly and FastAPI will
serialize them.
"""
from datetime import datetime
from enum import Enum
from typing import List, Optional
from uuid import uuid4

from sqlalchemy import Column, JSON
from sqlmodel import Field, Relationship, SQLModel


def _uuid() -> str:
    return uuid4().hex


# ---------- Enums ----------

class QuestionType(str, Enum):
    mcq = "mcq"
    coding = "coding"


class InviteStatus(str, Enum):
    pending = "pending"        # created, not yet dispatched
    sent = "sent"              # invite email delivered
    reminded = "reminded"      # reminder email sent
    opened = "opened"          # candidate clicked the link
    submitted = "submitted"    # candidate finished (or auto-submitted)
    expired = "expired"        # deadline passed without submission
    cancelled = "cancelled"    # manually cancelled


class SessionStatus(str, Enum):
    in_progress = "in_progress"
    submitted = "submitted"
    auto_submitted = "auto_submitted"
    expired = "expired"


class ResultTrigger(str, Enum):
    submission = "submission"
    expiry = "expiry"


# ---------- Core tables ----------

class Candidate(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    name: str
    email: str = Field(index=True)
    phone: str = ""
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Question(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    type: QuestionType
    prompt: str
    max_score: float = 1.0

    # MCQ specifics
    # options: [{"id": "a", "text": "..."}]
    options: Optional[List[dict]] = Field(default=None, sa_column=Column(JSON))
    correct_option_ids: Optional[List[str]] = Field(default=None, sa_column=Column(JSON))
    allow_multiple: bool = False

    # Coding specifics
    language: str = "python"
    starter_code: str = ""
    # test_cases: [{"input": "...", "expected_output": "...", "hidden": true, "weight": 1}]
    test_cases: Optional[List[dict]] = Field(default=None, sa_column=Column(JSON))
    time_limit_ms: int = 2000

    created_at: datetime = Field(default_factory=datetime.utcnow)


class Test(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    title: str
    description: str = ""
    duration_minutes: int
    passing_score: float = 0
    active: bool = True
    # question_ids stored as JSON list to keep ordering explicit
    question_ids: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Invite(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    candidate_id: str = Field(foreign_key="candidate.id", index=True)
    test_id: str = Field(foreign_key="test.id", index=True)

    scheduled_at: datetime = Field(index=True)
    expires_at: datetime = Field(index=True)

    token_jti: str = Field(default="", unique=True, index=True)

    status: InviteStatus = Field(default=InviteStatus.pending, index=True)

    sent_at: Optional[datetime] = None
    reminders_sent: List[dict] = Field(default_factory=list, sa_column=Column(JSON))
    completion_notified_at: Optional[datetime] = None

    created_at: datetime = Field(default_factory=datetime.utcnow)


class TestSession(SQLModel, table=True):
    """Named TestSession to avoid clashing with sqlmodel.Session."""
    id: str = Field(default_factory=_uuid, primary_key=True)
    invite_id: str = Field(foreign_key="invite.id", unique=True)
    candidate_id: str = Field(foreign_key="candidate.id", index=True)
    test_id: str = Field(foreign_key="test.id", index=True)

    started_at: datetime = Field(default_factory=datetime.utcnow)
    duration_minutes: int
    deadline_at: datetime = Field(index=True)

    session_token_jti: str = Field(default="", unique=True)

    status: SessionStatus = Field(default=SessionStatus.in_progress, index=True)
    submitted_at: Optional[datetime] = None


class Answer(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    session_id: str = Field(foreign_key="testsession.id", index=True)
    question_id: str = Field(foreign_key="question.id", index=True)

    # MCQ
    selected_option_ids: Optional[List[str]] = Field(default=None, sa_column=Column(JSON))
    # Coding
    code: str = ""
    language: str = "python"

    submitted_at: datetime = Field(default_factory=datetime.utcnow)

    # Filled by scoring engine
    score: Optional[float] = None
    max_score: float = 0
    scored_at: Optional[datetime] = None
    score_breakdown: Optional[dict] = Field(default=None, sa_column=Column(JSON))

    # SQLModel handles this composite uniqueness at the app level; we also check in code.
    # For rock-solid DB uniqueness on Postgres, add __table_args__ with UniqueConstraint.


class Result(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    candidate_id: str = Field(foreign_key="candidate.id", index=True)
    test_id: str = Field(foreign_key="test.id", index=True)
    session_id: str = Field(foreign_key="testsession.id", unique=True)

    total_score: float = 0
    max_score: float = 0
    percentage: float = 0
    passed: bool = False

    per_question: List[dict] = Field(default_factory=list, sa_column=Column(JSON))

    trigger: ResultTrigger = ResultTrigger.submission
    finalized_at: datetime = Field(default_factory=datetime.utcnow)
