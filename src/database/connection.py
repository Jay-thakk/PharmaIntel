"""Database connectivity layer for PharmaIntel using SQLAlchemy 2.0.

All credentials are read from environment variables via `src.utils.config`.
PostgreSQL is the production backend (`DB_BACKEND=postgresql`).
SQLite (`DB_BACKEND=sqlite`) is supported strictly for local development/testing
when PostgreSQL is not installed.
"""

from __future__ import annotations

from typing import Any

import pandas as pd
from sqlalchemy import Engine, create_engine, event, text

from src.database.models import Base
from src.utils.config import get_settings


def create_db_engine(database_url: str | None = None, echo: bool = False) -> Engine:
    """Create a SQLAlchemy Engine with safe foreign-key enforcement."""
    settings = get_settings()
    url = database_url or settings.database_url

    connect_args: dict[str, Any] = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False

    engine = create_engine(url, echo=echo, future=True, pool_pre_ping=True, connect_args=connect_args)

    # Enable SQLite foreign-key constraints (off by default in SQLite!)
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _enable_sqlite_fk(dbapi_conn: Any, _connection_record: Any) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def init_schema(engine: Engine) -> None:
    """Create all normalized PharmaIntel tables and indexes if absent."""
    Base.metadata.create_all(bind=engine)


def query_df(engine: Engine, sql: str, params: dict[str, Any] | None = None) -> pd.DataFrame:
    """Execute a parameterized SQL SELECT query and return a DataFrame."""
    with engine.connect() as conn:
        return pd.read_sql_query(text(sql), con=conn, params=params or {})


def health_check(engine: Engine) -> dict[str, Any]:
    """Check connectivity and report active SQL dialect."""
    with engine.connect() as conn:
        val = conn.execute(text("SELECT 1")).scalar_one()
    return {
        "connected": val == 1,
        "dialect": engine.dialect.name,
        "database": str(engine.url.database),
    }
