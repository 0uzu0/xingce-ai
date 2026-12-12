"""Corpus-sync scheduler — container entrypoint mounted into the api image.

Runs ``scripts/sync_corpus.py`` on a timer (repo scripts/ mounted at
/opt/scripts). sync_corpus.py already performs a pre-sync database backup of
its own (xingce_backup_before_sync_*.db next to the live DB), so this loop
adds no backup logic of its own — see docs/task06-backup-manual.md §5.

Per-repository scheduled sync (Task-05) is a separate mechanism: the API
process itself runs a background loop when ``XINGCE_AUTO_SYNC_ENABLED=true``
(see ``app/services/auto_sync_service.py``), calling
``POST /api/v1/admin/sync/run-due`` every ``XINGCE_AUTO_SYNC_TICK_SECONDS``.
This container's timer is for whole-corpus imports and is independent of it.

The scheduler is OFF by default (XINGCE_SYNC_ENABLED=false): enable only
after mounting a writable corpus checkout at XINGCE_SOURCE_PATH and giving
the container network access to GitHub.

Env:
    XINGCE_SYNC_ENABLED           "true" to enable sync runs (default false)
    XINGCE_SYNC_INTERVAL_SECONDS  interval between syncs (default 86400)
    XINGCE_DB_PATH                live DB (default /app/data/xingce.db)
    XINGCE_SOURCE_PATH            corpus checkout (default /app/corpus)
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from datetime import datetime

HEARTBEAT = "/app/data/.scheduler_heartbeat"
SYNC_SCRIPT = "/opt/scripts/sync_corpus.py"

SYNC_ENABLED = os.getenv("XINGCE_SYNC_ENABLED", "false").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
INTERVAL = int(os.getenv("XINGCE_SYNC_INTERVAL_SECONDS", "86400"))
DB_PATH = os.getenv("XINGCE_DB_PATH", "/app/data/xingce.db")
CORPUS_PATH = os.getenv("XINGCE_SOURCE_PATH", "/app/corpus")


def _touch_heartbeat() -> None:
    try:
        with open(HEARTBEAT, "a"):
            os.utime(HEARTBEAT, None)
    except OSError as exc:
        print(f"[scheduler] cannot write heartbeat {HEARTBEAT}: {exc}", flush=True)


def _run_sync() -> int:
    report = f"/app/data/sync-report-{datetime.now():%Y%m%d_%H%M%S}.json"
    cmd = [
        sys.executable,
        SYNC_SCRIPT,
        "--staging",
        CORPUS_PATH,
        "--db",
        DB_PATH,
        "--report-out",
        report,
    ]
    print(f"[scheduler] sync start: {' '.join(cmd)}", flush=True)
    proc = subprocess.run(cmd, cwd="/app")
    print(
        f"[scheduler] sync exit={proc.returncode} report={report}",
        flush=True,
    )
    return proc.returncode


def main() -> None:
    print(
        f"[scheduler] started enabled={SYNC_ENABLED} interval={INTERVAL}s "
        f"db={DB_PATH} corpus={CORPUS_PATH}",
        flush=True,
    )
    _touch_heartbeat()
    while True:
        if SYNC_ENABLED:
            try:
                _run_sync()
            except Exception as exc:  # noqa: BLE001 - scheduler must survive
                print(f"[scheduler] sync error: {exc}", flush=True)
        _touch_heartbeat()
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
