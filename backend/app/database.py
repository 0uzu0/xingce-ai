"""Database engine and session helpers for the Xingce AI backend."""

from __future__ import annotations

import logging
import os
import sqlite3
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import Boolean, Engine, create_engine, event, inspect
from sqlalchemy.exc import DatabaseError, OperationalError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.schema import Column

from app.config import DATABASE_URL, DB_PATH
from app.models import Base

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, future=True)


def _apply_environment_pragmas(dbapi_connection: sqlite3.Connection) -> None:
    """Pragmas that every SQLite connection needs, whoever created the engine.

    Windows: SQLite's file-backed temp store can fail to create its scratch
    file ("unable to open database file") during long batch inserts such as
    the 8,418-row paper_questions import, and also when an FTS5 virtual table
    is dropped or rebuilt inside a transaction. Keeping the temp store in
    memory removes that failure mode and is safe for the dataset size
    involved. ``busy_timeout`` keeps concurrent writers waiting instead of
    failing immediately.
    """
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA temp_store=MEMORY")
        cursor.execute("PRAGMA busy_timeout=10000")
    finally:
        cursor.close()


def _apply_app_pragmas(dbapi_connection: sqlite3.Connection) -> None:
    """Pragmas for the application database engine."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
        except sqlite3.Error:
            # A read-only or network-hosted database cannot switch journal
            # mode; the remaining pragmas are still worth applying.
            pass
    finally:
        cursor.close()


@event.listens_for(Engine, "connect")
def _sqlite_environment_pragmas(dbapi_connection, _connection_record) -> None:
    """Apply the environment pragmas to every engine, not just the app one.

    Tests, the E2E verifier and maintenance scripts build their own engines;
    without these pragmas they inherit SQLite's file-backed temp store and hit
    "unable to open database file" on FTS5 DDL. Foreign-key enforcement and
    WAL stay scoped to the application engine so auxiliary databases keep
    their previous semantics.
    """
    if isinstance(dbapi_connection, sqlite3.Connection):
        _apply_environment_pragmas(dbapi_connection)


@event.listens_for(engine, "connect")
def _sqlite_app_pragmas(dbapi_connection, _connection_record) -> None:
    if isinstance(dbapi_connection, sqlite3.Connection):
        _apply_app_pragmas(dbapi_connection)


if DATABASE_URL.startswith("sqlite"):
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db() -> None:
    """Create all tables from metadata (used by tests and local bootstrap)."""
    if DATABASE_URL.startswith("sqlite"):
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    reconcile_legacy_columns(engine)
    ensure_additive_columns(engine)


_SYNC_CHANGES_REBUILD = """
CREATE TABLE sync_changes__reconciled (
    id INTEGER NOT NULL,
    sync_id INTEGER NOT NULL,
    path TEXT NOT NULL,
    change_type VARCHAR(32) NOT NULL,
    status VARCHAR(32) NOT NULL,
    detail_json JSON,
    qid VARCHAR(64),
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(sync_id) REFERENCES sync_history (id) ON DELETE CASCADE
)
"""

_SYNC_CHANGES_COPY = """
INSERT INTO sync_changes__reconciled
    (id, sync_id, path, change_type, status, detail_json, qid, created_at)
SELECT id, COALESCE(sync_id, history_id), path, change_type, status,
       COALESCE(detail_json, details_json), qid, created_at
FROM sync_changes
"""

_SYNC_CHANGES_INDEXES = (
    "CREATE INDEX IF NOT EXISTS ix_sync_changes_sync_id ON sync_changes (sync_id)",
    "CREATE INDEX IF NOT EXISTS ix_sync_changes_path ON sync_changes (path)",
    "CREATE INDEX IF NOT EXISTS ix_sync_changes_change_type ON sync_changes (change_type)",
    "CREATE INDEX IF NOT EXISTS ix_sync_changes_status ON sync_changes (status)",
)


def reconcile_legacy_columns(engine: Engine) -> bool:
    """Heal databases whose table columns still use pre-rename names.

    Older schemas created ``sync_changes.history_id`` / ``details_json`` as NOT
    NULL columns; the current model writes ``sync_id`` / ``detail_json``. A
    database that has both (a rename was additively applied) rejects every
    ``SyncChange`` insert with ``NOT NULL constraint failed:
    sync_changes.history_id``, which silently breaks all staging syncs. This
    helper renames when only the legacy name exists and rebuilds the table when
    both exist, preserving every row.

    Returns:
        True when a repair was performed.
    """
    if not DATABASE_URL.startswith("sqlite"):
        return False
    repaired = False
    with engine.begin() as conn:
        inspector_exists = conn.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='sync_changes'"
        ).fetchone()
        if not inspector_exists:
            return False
        columns = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(sync_changes)")}
        legacy = {"history_id", "details_json"}
        modern = {"sync_id", "detail_json"}
        if not legacy & columns:
            return False
        if legacy <= columns and not modern & columns:
            # Pre-rename schema only: rename in place, keep indexes.
            conn.exec_driver_sql(
                "ALTER TABLE sync_changes RENAME COLUMN history_id TO sync_id"
            )
            conn.exec_driver_sql(
                "ALTER TABLE sync_changes RENAME COLUMN details_json TO detail_json"
            )
            for statement in _SYNC_CHANGES_INDEXES:
                conn.exec_driver_sql(statement)
            repaired = True
        else:
            # Both families coexist (or a partial mixture): rebuild the table.
            conn.exec_driver_sql(_SYNC_CHANGES_REBUILD)
            conn.exec_driver_sql(_SYNC_CHANGES_COPY)
            conn.exec_driver_sql("DROP TABLE sync_changes")
            conn.exec_driver_sql("ALTER TABLE sync_changes__reconciled RENAME TO sync_changes")
            for statement in _SYNC_CHANGES_INDEXES:
                conn.exec_driver_sql(statement)
            repaired = True
    if repaired:
        logging.getLogger("xingce.schema").info(
            "reconciled legacy sync_changes columns",
            extra={"table": "sync_changes"},
        )
    return repaired



def _column_ddl(column: Column, dialect) -> str:
    """Render one additive ``ADD COLUMN`` clause for the given dialect.

    Only nullable columns and columns with a server default are ever rendered;
    SQLite cannot add a NOT NULL column without a default to a populated table.
    """
    parts = [f'"{column.name}"', column.type.compile(dialect=dialect)]
    default = column.server_default
    arg = getattr(default, "arg", None) if default is not None else None
    if arg is not None:
        if isinstance(arg, str):
            rendered = f"'{arg}'"
        elif isinstance(column.type, Boolean) and getattr(arg, "value", None) is not None:
            # ``sa.false()`` / ``sa.true()`` compile to ``false()`` / ``true()``
            # under literal_binds, which SQLite rejects; booleans are integers.
            rendered = "1" if arg.value else "0"
        else:
            try:
                rendered = str(
                    arg.compile(dialect=dialect, compile_kwargs={"literal_binds": True})
                )
            except TypeError:
                rendered = str(arg.compile(dialect=dialect))
            if rendered.rstrip("()") in {"false", "true"}:
                rendered = "0" if rendered.startswith("false") else "1"
        parts.append(f"DEFAULT {rendered}")
    return " ".join(parts)


def ensure_additive_columns(engine: Engine) -> list[str]:
    """Add model columns that a pre-existing SQLite database is missing.

    ``Base.metadata.create_all`` never alters existing tables, so a database
    created before a model grew a column keeps failing on every write that
    touches it. Alembic remains the canonical migration path for deployments;
    this guard keeps locally created SQLite databases (and the bundled dev
    database) usable without a stamp/upgrade dance. It is strictly additive:
    only missing nullable/defaulted columns are added, nothing is dropped,
    renamed or rewritten.

    Args:
        engine: Engine whose database should be reconciled.

    Returns:
        ``["table.column", ...]`` for every column that was added.
    """
    if not DATABASE_URL.startswith("sqlite"):
        return []
    added: list[str] = []
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if table.name not in existing_tables:
                continue
            current = {
                row[1]
                for row in conn.exec_driver_sql(f'PRAGMA table_info("{table.name}")')
            }
            for column in table.columns:
                if column.name in current:
                    continue
                if not column.nullable and column.server_default is None:
                    continue
                conn.exec_driver_sql(
                    f'ALTER TABLE "{table.name}" ADD COLUMN {_column_ddl(column, engine.dialect)}'
                )
                added.append(f"{table.name}.{column.name}")
    if added:
        logging.getLogger("xingce.schema").info(
            "added missing columns", extra={"columns": added}
        )
    return added


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def sqlite_path_from_url(url: str) -> Path | None:
    """Filesystem path behind a SQLite URL, or None for other databases.

    ``DB_PATH`` and ``DATABASE_URL`` can be configured independently, and when
    only ``XINGCE_DATABASE_URL`` is set they may disagree — probing one while
    SQLite opens the other produced "unable to open database file" on a path
    the probe had declared writable. Always resolve from the URL the engine
    actually uses.
    """
    if not url.startswith("sqlite"):
        return None
    _, _, tail = url.partition(":///")
    if not tail or tail == ":memory:" or tail.startswith("file::memory:"):
        return None
    path = Path(tail)
    if path.is_absolute() or tail.startswith("/"):
        # A POSIX-absolute path is not "absolute" to pathlib on Windows (no
        # drive letter), but it must never be resolved against the cwd.
        return path
    return (Path.cwd() / path).resolve()


def database_writability(url: str | None = None) -> tuple[bool, str]:
    """Whether the application database accepts writes, with a reason when not.

    SQLite needs a writable *directory*, not just a writable file: the journal
    and WAL sidecars live next to the database. The classic container failure
    this guards against is a data volume whose files are still owned by root
    while the image runs as an unprivileged user — SQLite then reports the
    misleading "attempt to write a readonly database" even for a plain
    ``PRAGMA table_info``.

    Returns:
        ``(True, "")`` when writable, else ``(False, human_readable_reason)``.
    """
    path = sqlite_path_from_url(url or DATABASE_URL)
    if path is None:
        return True, ""
    parent = path.parent
    if not parent.exists():
        return False, f"database directory does not exist: {parent}"
    if not os.access(parent, os.W_OK | os.X_OK):
        return False, f"database directory is not writable: {parent}"
    if path.exists():
        if path.is_dir():
            return False, f"database path is a directory: {path}"
        if not os.access(path, os.W_OK):
            return False, f"database file is not writable: {path}"
    return True, ""


def _database_diagnostics(url: str | None = None) -> str:
    """One line of facts to paste into a bug report when the DB is unusable."""
    path = sqlite_path_from_url(url or DATABASE_URL)
    parts = [
        f"uid={getattr(os, 'getuid', lambda: 'n/a')()}",
        f"url={url or DATABASE_URL}",
        f"path={path}",
        f"dir_exists={path.parent.exists() if path else 'n/a'}",
    ]
    if path is None:
        return " ".join(parts)
    for label, target in (("dir", path.parent), ("file", path)):
        try:
            stat = os.stat(target)
        except OSError as exc:
            parts.append(f"{label}_stat_error={exc}")
            continue
        parts.append(
            f"{label}_owner={stat.st_uid}:{stat.st_gid} "
            f"mode={oct(stat.st_mode & 0o777)}"
        )
    return " ".join(parts)


def prepare_schema(engine: Engine, *, degraded_ok: bool = True) -> bool:
    """Create/repair the schema when the database is writable.

    ``Base.metadata.create_all`` needs write access even with ``checkfirst``
    (it issues ``PRAGMA table_info`` on a read-write connection). A read-only
    database therefore used to abort application startup, turning a storage
    permission problem into a crash loop that also took down every container
    depending on the API's health. Instead the failure is reported once, with
    the concrete path and uid to fix, and the process keeps serving reads.

    The writability probe is only advisory — ``os.access`` disagrees with
    SQLite in several situations (root on a read-only mount, a path that is a
    directory, an unwritable journal). The authoritative test is attempting the
    DDL, so a failed attempt degrades exactly like a failed probe.

    Args:
        engine: Application engine.
        degraded_ok: When False, raise instead of continuing read-only.

    Returns:
        True when the schema was prepared, False when running degraded.
    """
    url = str(engine.url)
    writable, reason = database_writability(url)
    if writable:
        try:
            Base.metadata.create_all(bind=engine)
            reconcile_legacy_columns(engine)
            ensure_additive_columns(engine)
            return True
        except (OperationalError, DatabaseError) as exc:
            reason = f"schema preparation failed: {getattr(exc, 'orig', exc)}"

    message = (
        "database is not writable; starting in read-only mode: "
        f"{reason}. diagnostics: {_database_diagnostics(url)}. "
        "Fix ownership, e.g. "
        "`docker compose run --rm --entrypoint sh api -c 'chown -R 10001:10001 /app/data'` "
        "or point the volume at a writable local directory."
    )
    logging.getLogger("xingce.db").error(message)
    if not degraded_ok:
        raise RuntimeError(message)
    return False
