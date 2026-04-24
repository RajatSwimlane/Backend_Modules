"""
ASGI middleware that records every non-static API call to the activity log.
Gives the dashboard a live feed of what's happening.
"""
import time
from typing import Awaitable, Callable

from fastapi import Request, Response

from .activity_log import record


async def log_middleware(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    path = request.url.path

    # Skip noise: static assets, activity stream, health, docs.
    skip = (
        path.startswith("/static")
        or path.startswith("/api/admin/activity")
        or path in ("/", "/take", "/health", "/favicon.ico", "/docs", "/redoc", "/openapi.json")
    )

    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = round((time.perf_counter() - start) * 1000, 1)

    if not skip:
        record(
            kind="request",
            message=f"{request.method} {path} -> {response.status_code}",
            method=request.method,
            path=path,
            status=response.status_code,
            duration_ms=duration_ms,
        )

    return response
