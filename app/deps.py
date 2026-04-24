"""
FastAPI dependencies — reusable auth / session-resolution helpers.
"""
from datetime import datetime, timezone

from fastapi import Depends, Header, HTTPException, status
from jose import ExpiredSignatureError, JWTError
from sqlmodel import Session, select

from .config import get_settings
from .database import get_session
from .models import SessionStatus, TestSession
from .security import verify_session_token

settings = get_settings()


def require_admin(x_admin_key: str = Header(..., alias="x-admin-key")) -> None:
    """Simple shared-secret check for admin endpoints (T6/T11)."""
    if x_admin_key != settings.admin_api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Admin auth required")


def get_current_session(
    authorization: str = Header(..., alias="Authorization"),
    db: Session = Depends(get_session),
) -> TestSession:
    """Authenticates submission/session-check endpoints via Bearer session JWT."""
    if not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer session token")
    token = authorization.split(" ", 1)[1].strip()

    try:
        payload = verify_session_token(token)
    except ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session token expired")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid session token")

    session_id = payload.get("session_id")
    test_session = db.get(TestSession, session_id)
    if not test_session:
        raise HTTPException(status_code=404, detail="Session not found")

    if test_session.status != SessionStatus.in_progress:
        raise HTTPException(
            status_code=409,
            detail=f"Session is {test_session.status.value}, no further actions allowed",
        )

    # Authoritative deadline check (don't trust client clock)
    deadline = test_session.deadline_at
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) > deadline:
        raise HTTPException(status_code=410, detail="Session deadline has passed")

    return test_session
