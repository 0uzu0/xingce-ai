"""Distill worker loop — container entrypoint baked into the api image.

Why this file exists: the distill logic lives in
``backend/app/services/distill_worker.py`` as an importable library; it is
normally triggered by the ``/admin/distill/process`` API endpoint
(backend/app/api/v1/router.py). This loop runs the same library from a
dedicated container so pending distill tasks are processed without anyone
opening the web UI. No backend/app code is modified.

Env:
    XINGCE_WORKER_INTERVAL_SECONDS  loop interval (default 30)
    XINGCE_WORKER_BATCH_LIMIT       tasks claimed per round (default 20)
    XINGCE_WORKER_HEARTBEAT         heartbeat file path (healthcheck reads it)
"""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, "/app")

from app.database import SessionLocal  # noqa: E402
from app.services import ai_credentials  # noqa: E402
from app.services.distill_worker import recover_interrupted, run_pending  # noqa: E402

INTERVAL = int(os.getenv("XINGCE_WORKER_INTERVAL_SECONDS", "30"))
BATCH_LIMIT = int(os.getenv("XINGCE_WORKER_BATCH_LIMIT", "20"))
HEARTBEAT = os.getenv("XINGCE_WORKER_HEARTBEAT", "/app/data/.worker_heartbeat")


def _touch_heartbeat() -> None:
    try:
        with open(HEARTBEAT, "a"):
            os.utime(HEARTBEAT, None)
    except OSError as exc:
        print(f"[worker] cannot write heartbeat {HEARTBEAT}: {exc}", flush=True)


def main() -> None:
    print(f"[worker] started interval={INTERVAL}s batch={BATCH_LIMIT}", flush=True)
    _touch_heartbeat()
    while True:
        try:
            db = SessionLocal()
            try:
                # Pick up keys entered in the web UI without a container restart.
                ai_credentials.refresh_from_db(db)
                # Recover tasks stuck in "running" (e.g. a container restart
                # mid-task) before claiming fresh work. Same recovery the API
                # endpoint performs; see distill_worker.recover_interrupted.
                recovery = recover_interrupted(db)
                if recovery.get("recovered") or recovery.get("requeued"):
                    print(f"[worker] recovered: {recovery}", flush=True)
                result = run_pending(
                    db, limit=BATCH_LIMIT, allow_local=True, worker_id="compose-worker"
                )
                db.commit()
                if result.get("pending") or result.get("processed") or result.get("reason"):
                    print(f"[worker] {result}", flush=True)
            finally:
                db.close()
        except Exception as exc:  # noqa: BLE001 - worker must survive any error
            print(f"[worker] loop error: {exc}", flush=True)
        _touch_heartbeat()
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
