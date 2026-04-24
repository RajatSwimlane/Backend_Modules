"""
Pydantic request/response schemas used by route handlers.
These are separate from the SQLModel tables so the API contract is
decoupled from the DB shape.
"""
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, EmailStr, Field

from .types import UtcDatetime


# ---------- Invites (T6) ----------

class InviteCreate(BaseModel):
    candidate_id: str
    test_id: str
    scheduled_at: datetime
    expires_at: Optional[datetime] = None


class InviteOut(BaseModel):
    id: str
    candidate_id: str
    test_id: str
    scheduled_at: UtcDatetime
    expires_at: UtcDatetime
    status: str


# ---------- Sessions (T8) ----------

class SessionStartIn(BaseModel):
    token: str


class QuestionOut(BaseModel):
    id: str
    type: str
    prompt: str
    max_score: float
    # MCQ
    options: Optional[List[dict]] = None
    allow_multiple: Optional[bool] = None
    # Coding
    language: Optional[str] = None
    starter_code: Optional[str] = None
    sample_test_cases: Optional[List[dict]] = None


class SessionStartOut(BaseModel):
    session_token: str
    session_id: str
    started_at: UtcDatetime
    deadline_at: UtcDatetime
    time_remaining_ms: int
    test_id: str
    test_title: str
    test_description: str
    duration_minutes: int
    questions: List[QuestionOut]


class TimeRemainingOut(BaseModel):
    session_id: str
    deadline_at: UtcDatetime
    time_remaining_ms: int
    status: str


# ---------- Submissions (T9) ----------

class AnswerIn(BaseModel):
    question_id: str
    selected_option_ids: Optional[List[str]] = None
    code: Optional[str] = None
    language: Optional[str] = None


class AnswerOut(BaseModel):
    ok: bool = True
    answer_id: str
    question_id: str
    submitted_at: UtcDatetime


class MyAnswerItem(BaseModel):
    question_id: str
    selected_option_ids: Optional[List[str]] = None
    code: Optional[str] = None
    language: Optional[str] = None
    submitted_at: UtcDatetime


class MyAnswersOut(BaseModel):
    session_id: str
    answers: List[MyAnswerItem]


# ---------- Results (T11) ----------

class ResultSummary(BaseModel):
    id: str
    candidate_id: str
    candidate_name: Optional[str] = None
    candidate_email: Optional[str] = None
    test_id: str
    test_title: Optional[str] = None
    total_score: float
    max_score: float
    percentage: float
    passed: bool
    trigger: str
    finalized_at: UtcDatetime


class ResultListOut(BaseModel):
    count: int
    results: List[ResultSummary]


# ---------- Candidate / Question / Test create (convenience for tests & seeding) ----------

class CandidateCreate(BaseModel):
    name: str
    email: EmailStr
    phone: str = ""
