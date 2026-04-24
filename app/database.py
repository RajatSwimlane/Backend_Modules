from sqlmodel import SQLModel, Session, create_engine

from .config import get_settings

settings = get_settings()

# SQLite needs this arg when multiple threads share the engine (FastAPI workers).
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(settings.database_url, echo=False, connect_args=connect_args)


def init_db() -> None:
    # Import models so SQLModel's metadata knows about them before create_all.
    from . import models  # noqa: F401

    SQLModel.metadata.create_all(engine)


def get_session():
    """FastAPI dependency — yields a DB session per request."""
    with Session(engine) as session:
        yield session
