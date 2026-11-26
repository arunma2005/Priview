"""SQLAlchemy engine and session management with optional local-mode fallback."""

from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine | None:
    """Create and cache SQLAlchemy engine when DATABASE_URL is configured."""
    settings = get_settings()
    if not settings.is_database_configured:
        return None
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
    )


def get_session_factory() -> sessionmaker[Session] | None:
    """Return a configured sessionmaker if database is configured."""
    engine = get_engine()
    if engine is None:
        return None
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a SQLAlchemy session."""
    factory = get_session_factory()
    if factory is None:
        raise RuntimeError("DATABASE_URL is not configured.")
    db = factory()
    try:
        yield db
    finally:
        db.close()


def check_database_connection() -> str:
    """Return database connectivity state: 'connected', 'unconfigured', or 'error'."""
    engine = get_engine()
    if engine is None:
        return "unconfigured"
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return "connected"
    except Exception:
        return "error"
