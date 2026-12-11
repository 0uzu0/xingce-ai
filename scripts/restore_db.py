"""Restore a SQLite backup created by scripts/backup_db.py (or sync_corpus.py).

Safety model:
  1. STOP the backend first (docker compose stop api worker scheduler, or stop
     uvicorn / the scheduler task on Windows) — restoring over a live database
     while a writer holds it can corrupt both copies.
  2. integrity_check the BACKUP before touching anything; a bad backup aborts.
  3. The current live DB is moved aside (xingce_pre_restore_<stamp>.db), never
     deleted, so the restore itself is reversible.
  4. After restoring, integrity_check runs on the restored file.
  5. Restart the backend and smoke-test login + a practice session.

Usage::

    python scripts/restore_db.py backend/backups/xingce_backup_20261211_120000.db
    python scripts/restore_db.py <backup> --target path/to/xingce.db --yes
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TARGET = PROJECT_ROOT / "backend" / "data" / "xingce.db"


def integrity_check(db: Path) -> str:
    with sqlite3.connect(str(db)) as conn:
        (result,) = conn.execute("PRAGMA integrity_check").fetchone()
    return str(result)


def table_counts(db: Path) -> dict[str, int]:
    """Row counts for the user-learning tables, as restore evidence."""
    tables = ["users", "user_answers", "wrong_questions", "favorites", "questions"]
    counts: dict[str, int] = {}
    with sqlite3.connect(str(db)) as conn:
        for table in tables:
            try:
                counts[table] = int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            except sqlite3.Error:
                counts[table] = -1
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("backup", type=Path, help="backup file to restore")
    parser.add_argument("--target", type=Path, default=DEFAULT_TARGET, help="live database path")
    parser.add_argument(
        "--yes", action="store_true", help="skip the interactive confirmation (for scripts)"
    )
    args = parser.parse_args(argv)

    backup = args.backup.resolve()
    target = args.target.resolve()
    if not backup.exists():
        print(f"ERROR: backup not found: {backup}")
        return 1

    print(f"[restore] backup: {backup}")
    print(f"[restore] target: {target}")

    result = integrity_check(backup)
    print(f"[restore] backup integrity_check: {result}")
    if result != "ok":
        print("ERROR: backup is corrupt; aborting without touching the target")
        return 2

    if target.exists():
        counts = table_counts(backup)
        print("[restore] row counts that WILL be restored:")
        for table, count in counts.items():
            print(f"    {table}: {count}")

    if not args.yes:
        print()
        print("!! Make sure the backend is STOPPED before continuing.")
        print("   docker: docker compose -f deploy/docker-compose.yml stop api worker scheduler")
        print("   local:  stop uvicorn / stop the Windows scheduled task")
        answer = input(f'Type "RESTORE" to overwrite {target}: ').strip()
        if answer != "RESTORE":
            print("aborted: target unchanged")
            return 3

    # Never delete the current live DB — move it aside as a rollback copy.
    if target.exists():
        keep = target.with_name(f"xingce_pre_restore_{datetime.now():%Y%m%d_%H%M%S}.db")
        shutil.move(str(target), str(keep))
        print(f"[restore] previous DB kept as: {keep}")
    else:
        target.parent.mkdir(parents=True, exist_ok=True)

    shutil.copy2(backup, target)
    # Stale sidecars of the OLD database must not survive next to the new file
    for suffix in ("-wal", "-shm"):
        sidecar = target.with_name(target.name + suffix)
        sidecar.unlink(missing_ok=True)

    result = integrity_check(target)
    counts = table_counts(target)
    print(f"[restore] restored integrity_check: {result}")
    for table, count in counts.items():
        print(f"    {table}: {count}")
    if result != "ok":
        print("ERROR: restored file failed integrity_check; investigate before starting services")
        return 4

    print("[restore] done. Start the backend and smoke-test login + a practice session.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
