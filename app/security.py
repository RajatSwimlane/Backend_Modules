"""
Signed JWT tokens.
  * Invite token  -> emailed to the candidate; embeds invite/candidate/test ids.
  * Session token -> issued when the candidate opens the link; short-lived
                     (matches test duration) and required for every answer save.
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Tuple
from uuid import uuid4

from jose import JWTError, jwt

from .config import get_settings

settings = get_settings()


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def sign_invite_token(invite_id: str, candidate_id: str, test_id: str, expires_at: datetime) -> Tuple[str, str]:
    jti = uuid4().hex
    # Pydantic v2 accepts both naive and aware datetimes; normalize to UTC-aware.
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    payload: Dict[str, Any] = {
        "kind": "invite",
        "invite_id": invite_id,
        "candidate_id": candidate_id,
        "test_id": test_id,
        "jti": jti,
        "iat": int(_now_utc().timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, jti


def verify_invite_token(token: str) -> Dict[str, Any]:
    payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    if payload.get("kind") != "invite":
        raise JWTError("wrong token kind")
    return payload


def sign_session_token(session_id: str, candidate_id: str, test_id: str, duration_minutes: int) -> Tuple[str, str]:
    jti = uuid4().hex
    payload: Dict[str, Any] = {
        "kind": "session",
        "session_id": session_id,
        "candidate_id": candidate_id,
        "test_id": test_id,
        "jti": jti,
        "iat": int(_now_utc().timestamp()),
        "exp": int((_now_utc() + timedelta(minutes=max(1, duration_minutes))).timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, jti


def verify_session_token(token: str) -> Dict[str, Any]:
    payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    if payload.get("kind") != "session":
        raise JWTError("wrong token kind")
    return payload
