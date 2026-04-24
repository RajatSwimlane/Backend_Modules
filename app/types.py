"""
Shared Pydantic type helpers.
"""
from datetime import datetime, timezone
from typing import Annotated, Optional

from pydantic import PlainSerializer


def _to_utc_iso(v: Optional[datetime]) -> Optional[str]:
    """Serialize naive datetimes as UTC; aware ones are normalized to UTC.

    Result is ISO 8601 with a 'Z' suffix so browsers don't mis-interpret
    naive strings as the user's local time.
    """
    if v is None:
        return None
    if v.tzinfo is None:
        v = v.replace(tzinfo=timezone.utc)
    else:
        v = v.astimezone(timezone.utc)
    # Replace +00:00 with Z for compactness
    s = v.isoformat()
    return s.replace("+00:00", "Z")


UtcDatetime = Annotated[datetime, PlainSerializer(_to_utc_iso, return_type=str, when_used="json")]
