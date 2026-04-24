"""
In-memory activity log. Every API call is recorded here and streamed to
the admin dashboard via Server-Sent Events, so the user can watch the
system operate in real time.

For production, replace with a proper log sink (ELK, Loki, etc).
"""
from __future__ import annotations

import asyncio
from collections import deque
from datetime import datetime
from typing import Any, Deque, Dict, List

_MAX = 500
_entries: Deque[Dict[str, Any]] = deque(maxlen=_MAX)
_subscribers: List[asyncio.Queue] = []
_lock = asyncio.Lock()


def record(kind: str, message: str, **extra: Any) -> None:
    """Thread-safe-ish: called from request middleware + jobs."""
    entry = {
        "ts": datetime.utcnow().isoformat() + "Z",
        "kind": kind,
        "message": message,
        **extra,
    }
    _entries.append(entry)
    for q in list(_subscribers):
        try:
            q.put_nowait(entry)
        except asyncio.QueueFull:
            pass


def recent(limit: int = 200) -> List[Dict[str, Any]]:
    return list(_entries)[-limit:]


async def subscribe() -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue(maxsize=100)
    async with _lock:
        _subscribers.append(q)
    return q


async def unsubscribe(q: asyncio.Queue) -> None:
    async with _lock:
        if q in _subscribers:
            _subscribers.remove(q)
