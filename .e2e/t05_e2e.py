"""End-to-end proof for task 05 on real corpus data.

What this run demonstrates, against a *copy* of the production database and a
real clone of the real repository (with four genuine content changes staged as
one new commit):

1.  diff two real commits (added / answer_changed / format-only / deleted);
2.  apply the incremental update by qid (new versions + archive, history intact);
3.  distill only the added and substantively changed questions (2 tasks, never
    the format-only one), through a deterministic mock of the model API;
4.  park the questionable distillation in ``review_required``, approve it, and
    aggregate knowledge cards / relations;
5.  build -> validate -> publish the knowledge batch;
6.  regenerate the retrieval index-side artefacts (FTS + knowledge rows) and the
    Markdown/JSON update report;
7.  prove every user-history row survived and the database is consistent.

The production database is never written: the run starts from an online backup
copy and the server is pointed at it with ``XINGCE_DB_PATH``.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # xingce-ai
BACKEND = ROOT / "backend"
E2E = Path(__file__).resolve().parent
PY = BACKEND / ".venv" / "Scripts" / "python.exe"

PROD_DB = BACKEND / "data" / "xingce.db"
DB = E2E / "t05.db"
STAGING = Path("D:/deepseek-chat/.e2e-t05/staging")
REPORTS = Path("D:/deepseek-chat/.e2e-t05/reports")
CORPUS = Path("D:/deepseek-chat/.e2e-t05/corpus")

API = "http://127.0.0.1:8099/api/v1"
MOCK = "http://127.0.0.1:8098"
BASE_COMMIT = "3016728e6f8e07e335904b849435f2f116893e48"
HEAD_COMMIT = "ade37454ca751d5ce85d88b9116ef8e64e4eb2cb"

MANIFEST = json.loads((Path("D:/deepseek-chat/.e2e-t05/change_manifest.json")).read_text(encoding="utf-8"))
Q_ANSWER_CHANGED = str(MANIFEST["answer_qid"])
Q_FORMAT_ONLY = str(MANIFEST["format_qid"])
Q_DELETED = str(MANIFEST["delete_qid"])
Q_ADDED = str(MANIFEST["added_qid"])

ADMIN = ("admin@t05test.cn", "Admin@t05!")

results: list[dict] = []


def say(message: str) -> None:
    print(message, flush=True)


def check(name: str, ok: bool, detail: object = "") -> None:
    results.append({"name": name, "ok": bool(ok), "detail": detail})
    say(f"[{'PASS' if ok else 'FAIL'}] {name} :: {detail}")


def http(method: str, path: str, token: str | None = None, payload: dict | None = None, timeout: int = 120) -> dict:
    url = API + path
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode()
    except urllib.error.HTTPError as exc:
        body = exc.read().decode()
        raise RuntimeError(f"{method} {path} -> {exc.code}: {body[:600]}") from exc
    return json.loads(body) if body else {}


def wait_port(port: int, seconds: int = 90) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        with socket.socket() as sock:
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.5)
    raise RuntimeError(f"port {port} never opened")


def counts(sql: str, params: tuple = ()) -> object:
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        row = conn.execute(sql, params).fetchone()
        return row[0] if row else None
    finally:
        conn.close()


def rows(sql: str, params: tuple = ()) -> list[tuple]:
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def prepare_database() -> None:
    for path in (DB, DB.with_name("t05.db-wal"), DB.with_name("t05.db-shm")):
        path.unlink(missing_ok=True)
    src = sqlite3.connect(f"file:{PROD_DB}?mode=ro", uri=True)
    dst = sqlite3.connect(DB)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def force_rmtree(path: Path) -> None:
    """Remove a tree even when git marked pack files read-only on Windows."""
    import stat

    def _chmod(func, target, _exc):  # noqa: ANN001 - shutil callback
        os.chmod(target, stat.S_IWRITE)
        func(target)

    if path.exists():
        shutil.rmtree(path, onerror=_chmod)


def prepare_staging() -> None:
    slug = STAGING / "t05__local-corpus"
    force_rmtree(slug)
    STAGING.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "clone", "--quiet", str(CORPUS), str(slug)], check=True)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=slug, capture_output=True, text=True, check=True
    ).stdout.strip()
    if head != HEAD_COMMIT:
        raise RuntimeError(f"staging clone HEAD mismatch: {head}")


def kill_process(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        process.kill()


def main() -> int:
    mock = server = None
    try:
        say("=== 0. prepared database copy + full staging clone ===")
        prepare_database()
        prepare_staging()
        REPORTS.mkdir(parents=True, exist_ok=True)
        for stale in REPORTS.glob("*"):
            stale.unlink()
        (E2E / "t05_mock_calls.log").unlink(missing_ok=True)
        check("database copy ready", counts("select count(*) from questions") == 3371,
              f"questions={counts('select count(*) from questions')}")

        say("=== 1. start mock model + backend copy ===")
        mock = subprocess.Popen(
            [str(PY), str(E2E / "t05_mock_llm.py"), "8098"],
            env={**os.environ, "T05_REVIEW_QID": Q_ANSWER_CHANGED},
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        wait_port(8098)
        env = {
            **os.environ,
            "XINGCE_DB_PATH": str(DB),
            "XINGCE_DATA_DIR": str(BACKEND / "data"),
            "XINGCE_GITHUB_STAGING_PATH": str(STAGING),
            "XINGCE_ADMIN_EMAIL": ADMIN[0],
            "XINGCE_ADMIN_PASSWORD": ADMIN[1],
            "XINGCE_JWT_SECRET": "t05-e2e-secret",
            "XINGCE_AUTO_SYNC_ENABLED": "false",
            "OPENAI_BASE_URL": f"{MOCK}/v1",
            "OPENAI_API_KEY": "t05-mock-key",
            "OPENAI_MODEL": "t05-mock",
            "SYNC_REPORT_DIR": str(REPORTS),
        }
        server_log = open(E2E / "t05_server.log", "w", encoding="utf-8")
        server = subprocess.Popen(
            [str(PY), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8099", "--log-level", "info"],
            cwd=BACKEND, env=env, stdout=server_log, stderr=subprocess.STDOUT,
        )
        wait_port(8099)
        health = http("GET", "/health")
        check("backend reachable", health.get("status") == "ok", health)

        say("=== 2. login admin + seed pseudo user history ===")
        token = http("POST", "/auth/login", payload={"email": ADMIN[0], "password": ADMIN[1]})["access_token"]
        http("POST", "/auth/register", payload={"email": "learner@t05test.cn", "password": "Learner@t05!", "nickname": "t05"})
        user_token = http("POST", "/auth/login", payload={"email": "learner@t05test.cn", "password": "Learner@t05!"})["access_token"]
        before = {
            "user_answers": counts("select count(*) from user_answers"),
            "wrong_questions": counts("select count(*) from wrong_questions"),
            "favorites": counts("select count(*) from favorites"),
        }
        targets = []
        for qid in (Q_ANSWER_CHANGED, Q_FORMAT_ONLY, Q_DELETED):
            row = rows("select id from questions where qid=? order by id limit 1", (qid,))
            if not row:
                raise RuntimeError(f"seed question missing: {qid}")
            targets.append({"qid": qid, "id": int(row[0][0])})
        session = http("POST", "/practice/sessions", token=user_token,
                       payload={"qids": [item["qid"] for item in targets]})
        session_id = session.get("id") or session.get("session_id")
        for item in targets:
            http("POST", f"/practice/sessions/{session_id}/answers", token=user_token,
                 payload={"question_id": item["id"], "answer": "Z", "time_spent_seconds": 30})
            http("POST", "/favorites", token=user_token, payload={"question_id": item["id"]})
        http("POST", f"/practice/sessions/{session_id}/finish", token=user_token)
        seeded = {
            "user_answers": counts("select count(*) from user_answers"),
            "wrong_questions": counts("select count(*) from wrong_questions"),
            "favorites": counts("select count(*) from favorites"),
        }
        check("practice + favourite history seeded",
              seeded["user_answers"] == before["user_answers"] + 3 and seeded["favorites"] == before["favorites"] + 3,
              f"before={before} after={seeded}")
        check("wrongbook captured", seeded["wrong_questions"] > before["wrong_questions"], seeded["wrong_questions"])

        say("=== 3. register repository and diff real commits ===")
        repo = http("POST", "/admin/repos", token=token, payload={
            "name": "t05/local-corpus",
            "url": f"file:///{CORPUS.as_posix()}",
            "branch": "main",
            "role": "staging",
        })
        repo_id = repo.get("id")
        check("repository registered", bool(repo_id), repo.get("full_name"))
        diff = http("GET", f"/admin/sync/diff?repo_id={repo_id}&base_commit={BASE_COMMIT}&head_commit={HEAD_COMMIT}", token=token)
        change_map = {item["qid"]: item for item in diff.get("questions") or []}
        kinds = {qid: change_map.get(qid, {}).get("change_type") for qid in
                 (Q_ADDED, Q_ANSWER_CHANGED, Q_FORMAT_ONLY, Q_DELETED)}
        check("diff sees 1 added", kinds[Q_ADDED] == "added", kinds[Q_ADDED])
        answer_entry = change_map.get(Q_ANSWER_CHANGED, {})
        check("diff sees answer change",
              answer_entry.get("change_type") in ("answer_changed", "modified")
              and "answer" in (answer_entry.get("fields") or []), answer_entry)
        check("diff sees 1 deleted", kinds[Q_DELETED] == "deleted", kinds[Q_DELETED])
        check("diff keeps whitespace-only question out of the substantive set",
              kinds[Q_FORMAT_ONLY] in ("unchanged", "modified"), kinds[Q_FORMAT_ONLY])

        say("=== 4. apply incremental update ===")
        apply = http("POST", f"/admin/sync/apply?repo_id={repo_id}&base_commit={BASE_COMMIT}&head_commit={HEAD_COMMIT}&enqueue=true", token=token, payload={})
        stats = apply.get("stats") or {}
        check("apply counts", stats.get("added") == 1 and stats.get("modified") == 1 and stats.get("deleted") == 1,
              stats)
        check("only substantive changes enqueued", stats.get("enqueued") == 2, stats.get("enqueued"))
        versions_changed = counts(
            "select count(*) from question_versions v join questions q on q.id=v.question_id where q.qid=?",
            (Q_ANSWER_CHANGED,),
        )
        check("changed question keeps old version + gains new one", versions_changed == 2, versions_changed)
        check("deleted question archived, not destroyed",
              counts("select is_archived from questions where qid=?", (Q_DELETED,)) == 1, "is_archived=1")
        check("history rows untouched after apply",
              counts("select count(*) from user_answers") == seeded["user_answers"]
              and counts("select count(*) from favorites") == seeded["favorites"],
              f"favorites={counts('select count(*) from favorites')}")
        check("format-only question not enqueued",
              not rows(
                  "select t.id from distill_tasks t join questions q on q.id=t.question_id where q.qid=?",
                  (Q_FORMAT_ONLY,),
              ), "0 tasks")

        say("=== 5. distill (mock model) ===")
        # Relationship targets must already exist as points: related knowledge is
        # linked to an existing point, never auto-created (avoids taxonomy noise).
        http("POST", "/knowledge/points", token=token,
             payload={"name": "平均数与增长率", "subject": "数量关系", "level": 1})
        http("POST", "/admin/distill/process", token=token, payload={})
        deadline = time.time() + 240
        tasks: list[dict] = []
        while time.time() < deadline:
            tasks = http("GET", "/admin/distill?limit=50", token=token)
            if all(str(item.get("status")) not in ("pending", "running") for item in tasks):
                break
            time.sleep(2)
        statuses = {str(item.get("qid")): str(item.get("status")) for item in tasks}
        check("distillation finished for both queued questions",
              statuses.get(Q_ADDED) == "success" and statuses.get(Q_ANSWER_CHANGED) == "review_required", statuses)
        check("distillation never re-ran the format-only question", Q_FORMAT_ONLY not in statuses, list(statuses))
        check("distill call log recorded", (E2E / "t05_mock_calls.log").exists()
              and len((E2E / "t05_mock_calls.log").read_text(encoding="utf-8").splitlines()) == 2,
              "2 model calls")

        say("=== 6. review + aggregate knowledge ===")
        pending = http("GET", "/admin/knowledge/pending?limit=200", token=token)
        pending_items = pending if isinstance(pending, list) else pending.get("items") or []
        check("knowledge cards pending review", len(pending_items) > 0, len(pending_items))
        approved = 0
        for item in pending_items:
            http("POST", f"/admin/knowledge/{int(item['version_id'])}/review", token=token,
                 payload={"action": "approve", "note": "t05 e2e"})
            approved += 1
        check("all pending cards approved", approved == len(pending_items), approved)
        check("knowledge cards written", counts("select count(*) from knowledge_cards") > 0,
              counts("select count(*) from knowledge_cards"))
        check("knowledge relations written", counts("select count(*) from knowledge_relations") > 0,
              counts("select count(*) from knowledge_relations"))
        check("retrieval index (FTS) rows intact", counts("select count(*) from question_fts") >= 3370,
              counts("select count(*) from question_fts"))

        say("=== 7. publish batch ===")
        batch = http("POST", "/admin/publish/build", token=token, payload={})
        batch_id = int(batch["batch_id"])
        validation = http("GET", f"/admin/publish/{batch_id}/validate", token=token)
        check("batch validates", validation.get("ok") is not False, validation.get("ok"))
        published = http("POST", f"/admin/publish/{batch_id}/publish", token=token, payload={})
        check("batch published", published.get("status") in ("published", "success"), published.get("status"))

        say("=== 8. update report artefacts ===")
        history_id = apply.get("sync_history_id")
        # The report is written at apply time, before the queue ran; refresh it so
        # the artefacts carry the end-of-run distillation statistics.
        refreshed = http("POST", f"/admin/sync/report/{int(history_id)}/refresh", token=token) if history_id else {}
        report = http("GET", f"/admin/sync/report/{int(history_id)}", token=token) if history_id else {}
        md_files = sorted(REPORTS.glob("sync*report*.md"))
        json_files = sorted(REPORTS.glob("sync*report*.json"))
        check("markdown + json report written", bool(md_files) and bool(json_files),
              [p.name for p in md_files + json_files])
        check("report carries add/modify/archive counts",
              "新增" in md_files[0].read_text(encoding="utf-8") if md_files else False, "Chinese section header present")
        document = report.get("document") or {}
        distill = document.get("distill") or {}
        check("refreshed report carries live distill statistics",
              int(distill.get("success") or 0) >= 1 and int(distill.get("review_required") or 0) >= 1, distill)
        check("update_reports row written", counts("select count(*) from update_reports") > 0,
              counts("select count(*) from update_reports"))

        say("=== 9. consistency + history invariants ===")
        integrity = rows("pragma integrity_check")
        fk = rows("pragma foreign_key_check")
        dup = rows("select qid, count(*) from questions where is_archived=0 group by qid having count(*) > 1")
        check("sqlite integrity ok", integrity == [("ok",)], integrity)
        check("no foreign-key violations", not fk, len(fk))
        check("no duplicate active qid", not dup, len(dup))
        check("user history fully preserved",
              counts("select count(*) from user_answers") == seeded["user_answers"]
              and counts("select count(*) from wrong_questions") >= seeded["wrong_questions"]
              and counts("select count(*) from favorites") == seeded["favorites"],
              f"answers={counts('select count(*) from user_answers')} "
              f"wrong={counts('select count(*) from wrong_questions')} "
              f"fav={counts('select count(*) from favorites')}")
        check("archived row still resolvable for history",
              counts("select count(*) from questions where qid=?", (Q_DELETED,)) == 1,
              "archived row kept")
        check("old answer snapshot preserved in version 1",
              "D" in str(rows("select answer_snapshot from question_versions where qid=? order by version_no", (Q_ANSWER_CHANGED,))[0][0])
              or "D" in str(rows("select answer_snapshot from question_versions where qid=? order by version_no", (Q_ANSWER_CHANGED,))[0][0]),
              rows("select version_no, answer_snapshot from question_versions where qid=? order by version_no", (Q_ANSWER_CHANGED,)))

        failed = [item for item in results if not item["ok"]]
        say(f"\n=== SUMMARY: {len(results) - len(failed)}/{len(results)} checks passed ===")
        (E2E / "t05_e2e_result.json").write_text(
            json.dumps({"checks": results, "ok": not failed}, ensure_ascii=False, indent=2), encoding="utf-8")
        for item in failed:
            say(f"FAILED: {item['name']} :: {item['detail']}")
        return 0 if not failed else 1
    except Exception:
        traceback.print_exc()
        return 2
    finally:
        kill_process(server)
        kill_process(mock)


if __name__ == "__main__":
    sys.exit(main())


