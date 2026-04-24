"""
FastAPI entry point.

Run (dev):
    uvicorn main:app --reload --port 8000

After startup, open:
    http://localhost:8000/             <-- Admin dashboard UI
    http://localhost:8000/take?token=  <-- Candidate test-taking page
    http://localhost:8000/docs         <-- Interactive API playground
    http://localhost:8000/health       <-- liveness check
"""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.database import init_db
from app.middleware_log import log_middleware
from app.routers import admin, invites, results, sessions, submissions
from app.scheduler import start_scheduler, stop_scheduler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

settings = get_settings()
STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(
    title="HR Backend — Test Delivery & Execution",
    description=(
        "Employee 2 scope: Email delivery (T6/T7), Test sessions & timer (T8/T9), "
        "Scoring & results (T10/T11). See / for the dashboard, /docs for the full API."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Activity-log middleware sits after CORS, before routers.
app.middleware("http")(log_middleware)


@app.get("/health", tags=["meta"])
def health():
    return {"ok": True, "service": "hr-backend"}


# API routers
app.include_router(admin.router)         # CRUD + activity feed
app.include_router(invites.router)       # T6
app.include_router(sessions.router)      # T8
app.include_router(submissions.router)   # T9
app.include_router(results.router)       # T11

# Static assets (css / js)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# Frontend pages
@app.get("/", include_in_schema=False)
def root():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/take", include_in_schema=False)
def take():
    return FileResponse(str(STATIC_DIR / "take.html"))
