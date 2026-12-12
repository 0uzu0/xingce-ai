"""Task06 复验：在最新代码上重跑 acceptance.py（隔离副本 + mock LLM）。"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
E2E = ROOT / ".e2e"
PY = ROOT / "backend" / ".venv" / "Scripts" / "python.exe"
SRC_DB = ROOT / "backend" / "data" / "xingce.db"
DB = E2E / "acceptance2.db"
MOCK_LOG = E2E / "mock_llm_calls.log"


def reset_db() -> None:
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(DB) + suffix)
        if p.exists():
            p.unlink()
    if not SRC_DB.exists():
        raise SystemExit(f"missing source db: {SRC_DB}")
    shutil.copy2(SRC_DB, DB)
    print(f"db copied: {DB.stat().st_size/1048576:.2f} MiB")


def wait_http(url: str, timeout: float = 60.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = httpx.get(url, timeout=2.0)
            if r.status_code < 500:
                return
        except Exception:
            pass
        time.sleep(0.3)
    raise SystemExit(f"timeout waiting for {url}")


def main() -> int:
    reset_db()
    before = len(MOCK_LOG.read_text(encoding="utf-8").splitlines()) if MOCK_LOG.exists() else 0
    env = os.environ.copy()
    env.update(
        {
            "XINGCE_DB_PATH": str(DB),
            "XINGCE_JWT_SECRET": "task06-acceptance-secret",
            "XINGCE_ADMIN_EMAIL": "admin@task06.example.com",
            "XINGCE_ADMIN_PASSWORD": "admin-pass-12345",
            "XINGCE_AUTO_SYNC_ENABLED": "false",
            "OPENAI_BASE_URL": "http://127.0.0.1:8011/v1",
            "OPENAI_API_KEY": "mock-key",
        }
    )
    procs: list[subprocess.Popen] = []
    try:
        procs.append(
            subprocess.Popen(
                [str(PY), str(E2E / "mock_llm.py")],
                cwd=str(ROOT),
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        )
        procs.append(
            subprocess.Popen(
                [
                    str(PY),
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "8010",
                    "--log-level",
                    "warning",
                ],
                cwd=str(ROOT / "backend"),
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        )
        wait_http("http://127.0.0.1:8010/health")
        # mock 只实现 POST /v1/chat/completions（GET 返回 501），用 POST 探活
        probe_ok = False
        for _ in range(200):
            try:
                httpx.post(
                    "http://127.0.0.1:8011/v1/chat/completions",
                    json={"model": "m", "messages": [{"role": "user", "content": "ping"}]},
                    timeout=2.0,
                )
                probe_ok = True
                break
            except Exception:
                time.sleep(0.3)
        if not probe_ok:
            raise SystemExit("mock llm not reachable on 127.0.0.1:8011")
        before = len(MOCK_LOG.read_text(encoding="utf-8").splitlines()) if MOCK_LOG.exists() else 0
        print("server ready")

        run = subprocess.run(
            [str(PY), str(E2E / "acceptance.py")],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=900,
        )
        out = run.stdout or ""
        Path(E2E / "acceptance2_run.log").write_text(out + "\n[stderr]\n" + (run.stderr or ""), encoding="utf-8")
        lines = [ln for ln in out.splitlines() if ln.startswith("[")]
        fails = [ln for ln in lines if ln.startswith("[FAIL]")]
        print(f"steps={len(lines)} fails={len(fails)}")
        for ln in fails:
            print(ln.encode("ascii", "replace").decode("ascii"))
        # 给异步 BackgroundTasks 留时间，再统计 mock 调用增量
        time.sleep(3.0)
        after = len(MOCK_LOG.read_text(encoding="utf-8").splitlines()) if MOCK_LOG.exists() else 0
        print(f"\nmock calls: before={before} after={after} delta={after - before}")
        print(f"PASS={len(lines)-len(fails)} FAIL={len(fails)}")
        summary = {
            "pass": len(lines) - len(fails),
            "fail": len(fails),
            "fails": fails,
            "mock_delta": after - before,
            "finished_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        Path(E2E / "acceptance2_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return 0 if not fails else 1
    finally:
        for proc in procs:
            proc.terminate()
        for proc in procs:
            try:
                proc.wait(timeout=10)
            except Exception:
                proc.kill()


if __name__ == "__main__":
    sys.exit(main())
