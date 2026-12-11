"""Daily full SQLite backup with integrity check and retention.

What is backed up: the single application database
``backend/data/xingce.db`` holds ALL user learning data — user_answers,
wrong_questions, favorites, users, plus the question bank and knowledge
cards — so one consistent file copy covers everything. SQLite WAL mode means
the copy must include the -wal/-shm sidecar files when present; this script
uses the SQLite backup API (safer than a raw copy: it produces a consistent,
compacted snapshot even while the app is writing) and falls back to
copy2 + sidecar copy on failure.

Also backs up configuration (optional, --include-config): backend/.env,
deploy/.env and a corpus.txt pointer recording the corpus repo location.

Usage::

    python scripts/backup_db.py                          # default target
    python scripts/backup_db.py --keep-days 14
    python scripts/backup_db.py --db path/to/xingce.db --out-dir path/to/dir

Retention: backups older than --keep-days (default 14) in the output
directory are deleted. The pre-sync copies written by
scripts/sync_corpus.py (xingce_backup_before_sync_*.db, stored next to the
live DB, not in --out-dir) are NOT touched by retention here.
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = PROJECT_ROOT / "backend" / "data" / "xingce.db"
DEFAULT_OUT = PROJECT_ROOT / "backend" / "backups"
CONFIG_FILES = [
    PROJECT_ROOT / "backend" / ".env",
    PROJECT_ROOT / "deploy" / ".env",
]


def backup_via_sqlite(src: Path, dst: Path) -> bool:
    """Consistent snapshot through the SQLite backup API; False if unavailable."""
    try:
        with sqlite3.connect(str(src)) as conn:
            with sqlite3.connect(str(dst)) as out:
                conn.backup(out)
        return True
    except sqlite3.Error as exc:
        print(f"  sqlite backup API unavailable ({exc}); falling back to copy2")
        return False


def copy_with_sidecars(src: Path, dst: Path) -> None:
    shutil.copy2(src, dst)
    for suffix in ("-wal", "-shm"):
        sidecar = src.with_name(src.name + suffix)
        if sidecar.exists():
            shutil.copy2(sidecar, dst.with_name(dst.name + suffix))


def integrity_check(db: Path) -> str:
    with sqlite3.connect(str(db)) as conn:
        (result,) = conn.execute("PRAGMA integrity_check").fetchone()
    return str(result)


def backup_config(out_dir: Path, stamp: str) -> list[Path]:
    cfg_dir = out_dir / f"config_{stamp}"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    for path in CONFIG_FILES:
        if path.exists():
            dst = cfg_dir / f"{path.parent.name}_{path.name}"
            shutil.copy2(path, dst)
            saved.append(dst)
        else:
            print(f"  config not found (skipped): {path}")
    # Corpus repo pointer: the checkout location, not the corpus content
    # itself (the corpus lives in its own git repo and is re-clonable).
    corpus = PROJECT_ROOT / "data" / "source" / "xingcezhenti"
    pointer = cfg_dir / "corpus.txt"
    if corpus.is_dir():
        try:
            import subprocess

            head = subprocess.run(
                ["git", "-C", str(corpus), "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                timeout=10,
            ).stdout.strip()
            remote = subprocess.run(
                ["git", "-C", str(corpus), "remote", "get-url", "origin"],
                capture_output=True,
                text=True,
                timeout=10,
            ).stdout.strip()
        except Exception:  # noqa: BLE001 - pointer is best-effort
            head, remote = "", ""
        pointer.write_text(
            f"path={corpus}\norigin={remote}\nhead={head}\n"
            "note=corpus is a git checkout; restore by re-cloning and git checkout <head>\n",
            encoding="utf-8",
        )
        saved.append(pointer)
    else:
        pointer.write_text("corpus checkout not found on this machine\n", encoding="utf-8")
        saved.append(pointer)
    print(f"  config backup dir: {cfg_dir}")
    return saved


def apply_retention(out_dir: Path, keep_days: int) -> list[Path]:
    cutoff = datetime.now() - timedelta(days=keep_days)
    removed: list[Path] = []
    for path in sorted(out_dir.glob("xingce_backup_*.db")):
        mtime = datetime.fromtimestamp(path.stat().st_mtime)
        if mtime < cutoff:
            path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                sidecar = path.with_name(path.name + suffix)
                if sidecar.exists():
                    sidecar.unlink(missing_ok=True)
            removed.append(path)
    return removed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="live database file")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT, help="backup directory")
    parser.add_argument("--keep-days", type=int, default=14, help="retention window in days")
    parser.add_argument(
        "--include-config", action="store_true", help="also copy backend/.env, deploy/.env and corpus pointer"
    )
    args = parser.parse_args(argv)

    db = args.db.resolve()
    if not db.exists():
        print(f"ERROR: database not found: {db}")
        return 1
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dst = out_dir / f"xingce_backup_{stamp}.db"
    print(f"[backup] {db} -> {dst}")

    if not backup_via_sqlite(db, dst):
        copy_with_sidecars(db, dst)

    size_mb = dst.stat().st_size / (1024 * 1024)
    result = integrity_check(dst)
    print(f"  size: {size_mb:.2f} MiB")
    print(f"  integrity_check: {result}")
    if result != "ok":
        print("ERROR: backup failed integrity check; DO NOT trust this copy")
        dst.unlink(missing_ok=True)
        return 2

    if args.include_config:
        backup_config(out_dir, stamp)

    removed = apply_retention(out_dir, args.keep_days)
    if removed:
        print(f"  retention (<{args.keep_days}d): removed {len(removed)} old backup(s)")
    kept = len(list(out_dir.glob("xingce_backup_*.db")))
    print(f"[backup] done. {kept} backup(s) kept in {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
