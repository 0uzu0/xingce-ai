"""Bring an existing SQLite database up to the current ORM metadata.

The project bootstraps fresh databases with ``Base.metadata.create_all`` and keeps
Alembic revisions for review, but a long-lived database created by an older build
only gets *new tables* from ``create_all`` — new *columns* on existing tables are
silently skipped, which surfaces later as ``no such column`` errors mid-sync.

This script closes that gap without Alembic bookkeeping:

1. copy the database file to a timestamped backup (unless ``--no-backup``),
2. ``create_all`` so missing tables appear,
3. add every column the ORM declares but the table lacks,
4. create every index the ORM declares but the table lacks,
5. print a JSON report of what changed.

It never drops a table, a column or a row, so answer / wrong-question / favorite
history is preserved by construction.

Usage::

    python scripts/upgrade_db.py --db backend/data/xingce.db --dry-run
    python scripts/upgrade_db.py --db backend/data/xingce.db
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def _sqlite_type(column) -> str:
    from sqlalchemy.dialects import sqlite

    return column.type.compile(dialect=sqlite.dialect())


def _constant_default(column) -> tuple[str | None, bool]:
    """Return ``(sql, is_constant)`` for the column's server default.

    ``ALTER TABLE ... ADD COLUMN`` only accepts *constant* defaults, so
    ``DEFAULT (false())`` / ``DEFAULT (CURRENT_TIMESTAMP)`` are rejected by
    SQLite ("Cannot add a column with non-constant default"). Booleans map to
    their constant equivalents; anything else non-constant is dropped and the
    column is left nullable, which is the only additive option.
    """
    from sqlalchemy.dialects import sqlite

    default = column.server_default
    if default is None:
        return None, True
    arg = default.arg
    if isinstance(arg, str):
        return "'" + arg.replace("'", "''") + "'", True
    if isinstance(arg, (int, float)):
        return str(arg), True
    if isinstance(arg, bool):
        return ("1" if arg else "0"), True
    compiled = ""
    if hasattr(arg, "compile"):
        compiled = str(arg.compile(dialect=sqlite.dialect()))
    compiled = compiled.strip().lower()
    if compiled in {"false()", "false", "0"}:
        return "0", True
    if compiled in {"true()", "true", "1"}:
        return "1", True
    return None, False


def _column_ddl(column) -> tuple[str, bool]:
    """Render the ``ADD COLUMN`` spec and whether NOT NULL had to be relaxed.

    SQLAlchemy knows how to quote a string default (``'default'``), but SQLite
    refuses expression defaults in ``ADD COLUMN`` and refuses NOT NULL without
    a constant default, so the clause is composed explicitly here.
    """
    default_sql, constant = _constant_default(column)
    parts = [f'"{column.name}"', _sqlite_type(column)]
    if default_sql is not None:
        parts.append(f"DEFAULT {default_sql}")
    relaxed = not column.nullable and not (constant and default_sql is not None)
    if not column.nullable and not relaxed:
        parts.append("NOT NULL")
    return " ".join(parts), relaxed


#: Columns whose legacy values must be derived from existing data once added.
BACKFILLS: dict[tuple[str, str], str] = {
    ("questions", "source_qid"): (
        "UPDATE questions SET source_qid = qid "
        "WHERE source_qid IS NULL OR source_qid = 'default'"
    ),
}


def plan(engine) -> dict:
    """Return the additive changes the database still needs."""
    import sqlalchemy as sa

    from app.models import Base

    inspector = sa.inspect(engine)
    existing_tables = set(inspector.get_table_names())
    missing_tables: list[str] = []
    add_columns: list[dict] = []
    add_indexes: list[dict] = []

    for table in Base.metadata.sorted_tables:
        if table.name not in existing_tables:
            missing_tables.append(table.name)
            continue
        have_columns = {column["name"] for column in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name in have_columns:
                continue
            ddl, relaxed = _column_ddl(column)
            add_columns.append(
                {
                    "table": table.name,
                    "column": column.name,
                    "type": _sqlite_type(column),
                    "nullable": bool(column.nullable),
                    "server_default": (
                        str(column.server_default.arg)
                        if column.server_default is not None
                        else None
                    ),
                    "ddl": ddl,
                    "relaxed_not_null": relaxed,
                    "backfill": BACKFILLS.get((table.name, column.name)),
                }
            )
        have_indexes = {index["name"] for index in inspector.get_indexes(table.name)}
        for index in table.indexes:
            if index.name and index.name not in have_indexes:
                add_indexes.append(
                    {
                        "table": table.name,
                        "index": index.name,
                        "columns": [column.name for column in index.columns],
                        "unique": bool(index.unique),
                    }
                )
    return {
        "missing_tables": missing_tables,
        "add_columns": add_columns,
        "add_indexes": add_indexes,
    }


def apply(engine, changes: dict) -> dict:
    """Apply the additive plan; returns the executed statements."""
    import sqlalchemy as sa

    from app.models import Base

    executed: list[str] = []
    backfilled: list[dict] = []
    with engine.begin() as connection:
        Base.metadata.create_all(bind=connection)
        for change in changes["add_columns"]:
            ddl = (
                f'ALTER TABLE "{change["table"]}" ADD COLUMN {change["ddl"]}'
                if "ddl" in change
                else None
            )
            if ddl is None:  # pragma: no cover - plan always renders ddl now
                raise RuntimeError(f"no DDL rendered for {change}")
            connection.execute(sa.text(ddl))
            executed.append(ddl)
            if change.get("backfill"):
                result = connection.execute(sa.text(change["backfill"]))
                backfilled.append(
                    {
                        "table": change["table"],
                        "column": change["column"],
                        "sql": change["backfill"],
                        "rows": result.rowcount,
                    }
                )
        for change in changes["add_indexes"]:
            unique = "UNIQUE " if change["unique"] else ""
            columns = ", ".join(f'"{name}"' for name in change["columns"])
            ddl = (
                f'CREATE {unique}INDEX IF NOT EXISTS "{change["index"]}" '
                f'ON "{change["table"]}" ({columns})'
            )
            connection.execute(sa.text(ddl))
            executed.append(ddl)
    return {"executed": executed, "backfilled": backfilled}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(BACKEND_DIR / "data" / "xingce.db"))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-backup", action="store_true")
    args = parser.parse_args()

    db_path = Path(args.db).resolve()
    if not db_path.exists():
        print(json.dumps({"ok": False, "error": f"database not found: {db_path}"}, ensure_ascii=False))
        return 2

    from sqlalchemy import create_engine

    # Importing app.database registers the Engine-level SQLite pragmas
    # (temp_store=MEMORY, busy_timeout) for every engine created afterwards,
    # including the throwaway engine built here for the target file.
    import app.database  # noqa: F401

    engine = create_engine(f"sqlite:///{db_path.as_posix()}", future=True)
    changes = plan(engine)
    report: dict = {
        "database": str(db_path),
        "dry_run": args.dry_run,
        "missing_tables": changes["missing_tables"],
        "missing_columns": changes["add_columns"],
        "missing_indexes": changes["add_indexes"],
    }
    if args.dry_run:
        report["ok"] = True
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    backup = None
    if not args.no_backup:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = db_path.with_name(f"{db_path.stem}_backup_before_schema_{stamp}.db")
        shutil.copy2(db_path, backup_path)
        backup = str(backup_path)

    result = apply(engine, changes)
    report["backup"] = backup
    report["executed"] = result["executed"]
    report["backfilled"] = result["backfilled"]
    report["ok"] = True
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
