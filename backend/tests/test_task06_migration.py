"""Task-06: alembic migration chain vs SQLAlchemy metadata consistency.

Reproduces the Task-06 audit item 11 finding: a fresh ``alembic upgrade head``
deployment must produce a schema that the ORM can actually use. The 0001
chain drifted from app.models (sync_changes column names, missing
prompt_versions.is_active / github_repositories.enabled+config_json /
study_plans.goal), which made SyncChange inserts fail on fresh deployments.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("alembic") is None
    or importlib.util.find_spec("sqlalchemy") is None,
    reason="backend dependencies unavailable",
)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, inspect  # noqa: E402

from app.models import Base  # noqa: E402

# Legacy columns that the migration chain keeps but models no longer declare.
# They are nullable extras and tolerated by Base.metadata.create_all.
TOLERATED_EXTRA_COLUMNS: dict[str, set[str]] = {
    "distill_tasks": {"error", "prompt"},
    "github_repositories": {"last_sync_at"},
    "knowledge_relations": {"created_at", "metadata_json", "to_question_id"},
    "paper_questions": {"created_at"},
    "question_knowledge": {"created_at", "source"},
    "question_materials": {"created_at", "updated_at"},
    "wrong_question_reviews": {"created_at"},
    "study_plans": {"description"},  # legacy name of `goal` (renamed in 0005)
}


@pytest.fixture()
def migrated_engine(tmp_path, monkeypatch):
    db_path = tmp_path / "task06mig.sqlite3"
    url = f"sqlite:///{db_path.as_posix()}"
    import app.config as config_module

    monkeypatch.setattr(config_module, "DATABASE_URL", url, raising=False)
    # migrations/env.py reads app.config.DATABASE_URL at import time; force a
    # fresh import so it picks up the patched URL instead of production.
    sys.modules.pop("migrations.env", None)
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    command.upgrade(cfg, "head")
    engine = create_engine(url, future=True)
    try:
        yield engine
    finally:
        engine.dispose()


def test_alembic_head_creates_every_model_table(migrated_engine):
    inspector = inspect(migrated_engine)
    db_tables = set(inspector.get_table_names()) - {"alembic_version"}
    missing = sorted(set(Base.metadata.tables.keys()) - db_tables)
    assert missing == [], f"tables missing after alembic upgrade head: {missing}"


def test_alembic_schema_matches_model_columns(migrated_engine):
    inspector = inspect(migrated_engine)
    problems: dict[str, dict[str, list[str]]] = {}
    for table, model_table in sorted(Base.metadata.tables.items()):
        if table not in inspector.get_table_names():
            continue
        db_cols = {col["name"] for col in inspector.get_columns(table)}
        model_cols = {col.name for col in model_table.columns}
        missing = sorted(model_cols - db_cols)
        if missing:
            problems[table] = {"missing_in_db": missing}
    assert problems == {}, (
        "alembic schema drifted from app.models (fresh deployments would "
        f"break on these tables): {problems}"
    )


def test_alembic_extra_columns_are_known_legacy_only(migrated_engine):
    inspector = inspect(migrated_engine)
    unexpected: dict[str, list[str]] = {}
    for table, model_table in sorted(Base.metadata.tables.items()):
        if table not in inspector.get_table_names():
            continue
        db_cols = {col["name"] for col in inspector.get_columns(table)}
        model_cols = {col.name for col in model_table.columns}
        extra = sorted(db_cols - model_cols - TOLERATED_EXTRA_COLUMNS.get(table, set()))
        if extra:
            unexpected[table] = extra
    assert unexpected == {}, f"unrecognized extra columns in DB: {unexpected}"


def test_migration_chain_has_single_head():
    from alembic.script import ScriptDirectory

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert len(heads) == 1, f"multiple alembic heads: {heads}"


def test_sync_change_insert_works_on_fresh_migrated_schema(migrated_engine):
    """The drift bug: SyncChange maps history_id->sync_id; a fresh alembic DB
    still had a column named history_id, so inserts failed with
    UndefinedTable/OperationalError."""
    from sqlalchemy.orm import Session

    from app.models import GithubRepository, SyncChange, SyncHistory

    if "sync_changes" not in inspect(migrated_engine).get_table_names():
        pytest.skip("sync_changes not in this schema")
    with Session(migrated_engine) as session:
        repo = GithubRepository(
            name="demo",
            full_name="demo/repo",
            url="https://example.com/demo/repo",
            enabled=True,
        )
        session.add(repo)
        session.flush()
        history = SyncHistory(repository_id=repo.id, status="success")
        session.add(history)
        session.flush()
        change = SyncChange(
            sync_id=history.id,
            path="docs/a.md",
            change_type="added",
            details_json={"qid": "T06-1"},
        )
        session.add(change)
        session.commit()
        row = session.get(SyncChange, change.id)
        assert row is not None
        assert row.sync_id == history.id

def test_additive_boolean_default_renders_sqlite_literal(tmp_path):
    """Regression: sa.false() compiled to ``false()`` and broke startup.

    ``ensure_additive_columns`` renders ``ALTER TABLE ... ADD COLUMN ...
    DEFAULT false()`` for the new scheduled-sync flag, which SQLite rejects
    with ``near "(": syntax error`` and takes the whole app down on boot.
    """
    import sqlalchemy as sa
    from sqlalchemy import create_engine, text

    from app.database import _column_ddl

    engine = create_engine(f"sqlite:///{(tmp_path / 'ddl.sqlite3').as_posix()}")
    column = sa.Column(
        "auto_sync_enabled", sa.Boolean(), nullable=False, server_default=sa.false()
    )
    ddl = _column_ddl(column, engine.dialect)
    assert "false()" not in ddl and "DEFAULT 0" in ddl, ddl
    with engine.begin() as conn:
        conn.exec_driver_sql("create table demo (id integer primary key)")
        conn.exec_driver_sql(f"alter table demo add column {ddl}")
        conn.exec_driver_sql("insert into demo (id) values (1)")
        assert conn.exec_driver_sql("select auto_sync_enabled from demo").scalar() == 0
