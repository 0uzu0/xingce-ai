"""Task05: shared lightweight pytest fixtures for isolated SQLite databases."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("sqlalchemy") is None,
    reason="backend dependencies unavailable",
)

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.database import Base  # noqa: E402


def task05_db(suffix: str):
    """Return a pytest fixture yielding a throw-away file-backed SQLite session.

    Production DB paths are never read or written. Module-level code can do
    `db = task05_db("suffix")`, then request `db` as a normal pytest fixture.
    """
    @pytest.fixture()
    def _fixture(tmp_path: Path, monkeypatch):
        db_path = tmp_path / f"{suffix}.sqlite3"
        engine = create_engine(
            f"sqlite:///{db_path.as_posix()}",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=engine)
        TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
        session = TestingSession()

        import app.database as database_module

        monkeypatch.setattr(database_module, "engine", engine, raising=False)
        monkeypatch.setattr(database_module, "SessionLocal", TestingSession, raising=False)

        try:
            yield session
        finally:
            session.close()
            Base.metadata.drop_all(bind=engine)
            engine.dispose()

    return _fixture


def task05_api(suffix: str):
    """Return a ``(client, db)`` fixture pair sharing one throw-away SQLite file.

    The fixture wires the real router to an isolated database through the app's
    dependency overrides (``get_session_factory``) and the same ``deps.get_db``
    monkeypatch used by ``test_backend.py``, so HTTP calls exercise production code
    paths with real requests. ``TestClient`` runs the app lifespan, which creates
    the schema in the patched engine; production database files stay untouched.

    Args:
        suffix: File name stem of the throw-away SQLite database.

    Returns:
        A pytest fixture yielding ``(client, session)``.
    """
    @pytest.fixture()
    def _fixture(tmp_path: Path, monkeypatch):
        from fastapi.testclient import TestClient

        from app.deps import get_session_factory
        from app.main import app

        db_path = tmp_path / f"{suffix}.sqlite3"
        engine = create_engine(
            f"sqlite:///{db_path.as_posix()}",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=engine)
        TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
        session = TestingSession()

        import app.database as database_module
        import app.deps as deps_module

        monkeypatch.setattr(database_module, "engine", engine, raising=False)
        monkeypatch.setattr(database_module, "SessionLocal", TestingSession, raising=False)
        # ``_db_session`` calls ``next(get_db())`` directly, so patch the module name.
        monkeypatch.setattr(deps_module, "get_db", lambda: iter([session]), raising=False)
        app.dependency_overrides[get_session_factory] = lambda: TestingSession
        try:
            with TestClient(app) as test_client:
                yield test_client, session
        finally:
            app.dependency_overrides.clear()
            session.close()
            Base.metadata.drop_all(bind=engine)
            engine.dispose()

    return _fixture


def admin_headers(db, email: str = "admin@example.com") -> dict[str, str]:
    """Create (or reuse) an admin user and return a bearer auth header.

    Args:
        db: Active session bound to the same database the API uses.
        email: Admin e-mail; the JWT subject is the numeric user id.

    Returns:
        ``{"Authorization": "Bearer <token>"}``.
    """
    from sqlalchemy import select

    from app.models import User
    from app.services.auth_service import create_access_token, hash_password

    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(
            email=email,
            hashed_password=hash_password("Passw0rd!"),
            full_name="Admin",
            role="admin",
            is_active=True,
        )
        db.add(user)
        db.flush()
    token, _ = create_access_token(int(user.id), "admin")
    # 请求级 session 在异常路径会 rollback，先提交管理员账号才能跨请求复用。
    db.commit()
    return {"Authorization": f"Bearer {token}"}

