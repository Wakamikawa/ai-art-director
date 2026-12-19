from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, create_engine

from app.config import get_data_dir

_engine: Engine | None = None
_db_path_cache: Path | None = None


def get_db_path() -> Path:
    return get_data_dir() / "app.db"


def get_engine() -> Engine:
    global _engine, _db_path_cache
    db_path = get_db_path()
    if _engine is not None and _db_path_cache == db_path:
        return _engine

    db_path.parent.mkdir(parents=True, exist_ok=True)
    url = f"sqlite:///{db_path.as_posix()}"
    engine = create_engine(
        url,
        echo=False,
        connect_args={"check_same_thread": False, "timeout": 15},
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_conn, _connection_record):
        cursor = dbapi_conn.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA busy_timeout=5000;")
            cursor.execute("PRAGMA foreign_keys=ON;")
        finally:
            cursor.close()

    _engine = engine
    _db_path_cache = db_path
    return engine


def reset_engine() -> None:
    """仅供测试切换 AI_ART_DIRECTOR_DATA_DIR 时重置连接。"""
    global _engine, _db_path_cache
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _db_path_cache = None


def init_db() -> None:
    from app import models  # noqa: F401

    engine = get_engine()
    SQLModel.metadata.create_all(engine)


@contextmanager
def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session


def session_dep() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session
