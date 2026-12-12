"""Read-only probe for task05 backend audit. Writes only into .e2e/ (temp sqlite).

Confirms:
1. github_service.register_repository arity vs sync_facade.sync call site.
2. What POST /api/v1/admin/sync actually raises for a new and an existing repo.
3. Whether the 10-section distill JSON is validated anywhere (grep-level).
4. Whether UpdateReport rows are ever produced by the sync flow.
"""
from __future__ import annotations

import inspect
import sqlite3
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

PROBE_DB = ROOT / ".e2e" / "probe_task05.db"
if PROBE_DB.exists():
    PROBE_DB.unlink()

from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.models import Base, GithubRepository, UpdateReport  # noqa: E402
from app.services import github_service, sync_facade  # noqa: E402

engine = create_engine(f"sqlite:///{PROBE_DB.as_posix()}")
Base.metadata.create_all(engine)
Session = sessionmaker(bind=engine)
db = Session()

print("register_repository signature:", inspect.signature(github_service.register_repository))
print("sync_repository signature   :", inspect.signature(github_service.sync_repository))

payload = SimpleNamespace(
    name="upstream-t05",
    full_name="ERRRC/xingcezhenti",
    url="https://github.com/ERRRC/xingcezhenti",
    branch="main",
    role="staging",
    dry_run=True,
    apply=True,
)

print("\n--- case A: new repo via /admin/sync ---")
try:
    out = sync_facade.sync(db, payload)
    print("UNEXPECTED SUCCESS:", out)
except Exception as exc:  # noqa: BLE001
    print(f"RAISED {type(exc).__name__}: {exc}")
    traceback.print_exc(limit=3)

print("\n--- case B: repo already registered ---")
db.add(
    GithubRepository(
        name="upstream-t05",
        full_name="ERRRC/xingcezhenti",
        url="https://github.com/ERRRC/xingcezhenti",
        branch="main",
        role="staging",
    )
)
db.commit()
try:
    out = sync_facade.sync(db, payload)
    print("UNEXPECTED SUCCESS:", out)
except Exception as exc:  # noqa: BLE001
    print(f"RAISED {type(exc).__name__}: {exc}")

print("\n--- UpdateReport rows written by any sync flow ---")
print("update_reports count:", len(list(db.scalars(select(UpdateReport)).all())))
print("sync_history count  :", db.execute(select(1)).fetchall() and "")

print("\n--- distill ten-section validation ---")
src = "\n".join(
    p.read_text(encoding="utf-8")
    for p in (ROOT / "backend" / "app" / "services").glob("*.py")
)
for needle in ("review_required", "题目模型", "适用边界", "十段", "REQUIRED_SECTIONS"):
    print(f"  occurrences of {needle!r}: {src.count(needle)}")

db.close()
engine.dispose()
print("\nprobe db:", PROBE_DB)
with sqlite3.connect(PROBE_DB) as conn:
    print("tables:", [row[0] for row in conn.execute("select name from sqlite_master where type='table' order by 1")])
