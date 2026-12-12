"""Read-only database resilience: degrade instead of crash-looping.

A data volume left root-owned by an older image makes SQLite fail every write
with "attempt to write a readonly database". Previously that aborted uvicorn
startup, the container restart-looped, and every dependent service (web) failed
its health-gated start. These tests pin the replacement behaviour: report the
problem once with the path and uid, keep serving reads, and expose the state
through /health.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import app.database as database_module  # noqa: E402
from app.models import Base  # noqa: E402


@pytest.fixture()
def memory_session():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_writability_reports_reason(monkeypatch, tmp_path):
    monkeypatch.setattr(database_module, "DATABASE_URL", f"sqlite:///{tmp_path / 'xingce.db'}")
    monkeypatch.setattr(database_module.os, "access", lambda *args, **kwargs: False)

    writable, reason = database_module.database_writability()

    assert writable is False
    assert "not writable" in reason
    assert str(tmp_path) in reason


def test_sqlite_path_from_url_variants():
    assert database_module.sqlite_path_from_url("sqlite:////app/data/xingce.db") == Path(
        "/app/data/xingce.db"
    )
    relative = database_module.sqlite_path_from_url("sqlite:///data/xingce.db")
    assert relative is not None and relative.is_absolute()
    assert relative.name == "xingce.db"
    assert database_module.sqlite_path_from_url("sqlite://") is None
    assert database_module.sqlite_path_from_url("postgresql://user@host/db") is None


def test_prepare_schema_degrades_when_probe_passes_but_ddl_fails(monkeypatch, caplog, tmp_path):
    """The probe is advisory: a passing probe must not resurrect the crash loop.

    ``os.access`` and SQLite disagree in several real situations (a path that
    is a directory, an unwritable journal, a URL/DB_PATH mismatch), so the DDL
    attempt itself has to degrade instead of raising out of the lifespan.
    """
    missing = tmp_path / "absent" / "xingce.db"
    engine = create_engine(f"sqlite:///{missing}")
    monkeypatch.setattr(database_module, "database_writability", lambda *a, **k: (True, ""))

    with caplog.at_level(logging.ERROR, logger="xingce.db"):
        assert database_module.prepare_schema(engine) is False

    assert "read-only mode" in caplog.text
    assert "schema preparation failed" in caplog.text
    engine.dispose()


def test_prepare_schema_degrades_and_logs(monkeypatch, caplog):
    engine = create_engine("sqlite://", poolclass=StaticPool)
    monkeypatch.setattr(
        database_module, "database_writability", lambda *a, **k: (False, "database file is not writable: /app/data/xingce.db")
    )

    with caplog.at_level(logging.ERROR, logger="xingce.db"):
        assert database_module.prepare_schema(engine) is False

    assert "read-only mode" in caplog.text
    assert "/app/data/xingce.db" in caplog.text
    assert "uid=" in caplog.text
    engine.dispose()


def test_prepare_schema_strict_mode_raises(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool)
    monkeypatch.setattr(database_module, "database_writability", lambda *a, **k: (False, "nope"))

    with pytest.raises(RuntimeError, match="read-only mode"):
        database_module.prepare_schema(engine, degraded_ok=False)
    engine.dispose()


def test_health_reports_degraded_database(monkeypatch, memory_session):
    from app.api.v1.router import health

    monkeypatch.setattr(database_module, "database_writability", lambda: (False, "readonly"))

    payload = health(memory_session)

    assert payload["status"] == "degraded"
    assert payload["database"] == "read-only"


def test_health_reports_ok_database(monkeypatch, memory_session):
    from app.api.v1.router import health

    monkeypatch.setattr(database_module, "database_writability", lambda: (True, ""))

    payload = health(memory_session)

    assert payload["status"] == "ok"
    assert payload["database"] == "ok"


def test_health_survives_unreadable_database(monkeypatch):
    from sqlalchemy.exc import OperationalError

    import app.api.v1.router as router_module

    def explode(_self):
        raise OperationalError("PRAGMA", {}, Exception("attempt to write a readonly database"))

    monkeypatch.setattr(
        router_module.QuestionRepository, "counts", explode, raising=True
    )
    monkeypatch.setattr(database_module, "database_writability", lambda: (True, ""))

    payload = router_module.health(object())

    assert payload["status"] == "degraded"
    assert payload["database"] == "read-only"
    assert payload["questions"] is None
