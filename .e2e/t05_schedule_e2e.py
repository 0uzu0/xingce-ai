"""End-to-end proof for the Task-05 scheduling / review / impact extensions.

Runs against a *copy* of the production database and a git corpus built from
real questions of that database, so every id, hash and count below is real:

1.  build a git corpus from real questions, register it as a data source;
2.  initial sync matches all qids as unchanged (no duplicate rows);
3.  commit real changes (new question / answer change / whitespace-only /
    deletion), enable per-repository scheduling, backdate the last attempt and
    let ``POST /admin/sync/run-due`` pick the repository up;
4.  the scheduled sync applies the same qid-level incremental update as a
    manual sync: new version, archive, history intact, 2 distill tasks;
5.  a second ``run-due`` tick backs off instead of re-syncing;
6.  distill with a deterministic mock model: added -> success,
    answer-changed -> review_required -> human ``approve`` -> card aggregated;
7.  ``GET /admin/knowledge/impact`` returns the affected cards/relations and a
    Markdown report;
8.  consistency: integrity, foreign keys, duplicate active qids, user history.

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

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
E2E = Path(__file__).resolve().parent
PY = BACKEND / ".venv" / "Scripts" / "python.exe"

PROD_DB = BACKEND / "data" / "xingce.db"
WORK = Path("D:/deepseek-chat/.e2e-t05sched")
DB = WORK / "t05sched.db"
CORPUS = WORK / "corpus"
STAGING = WORK / "staging"
REPORTS = WORK / "reports"

API = "http://127.0.0.1:8097/api/v1"
MOCK = "http://127.0.0.1:8096"
ADMIN = ("admin@t05sched.cn", "Admin@t05sched!")
NEW_QID = "9900001"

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


def execute(sql: str, params: tuple = ()) -> None:
    conn = sqlite3.connect(DB)
    try:
        conn.execute(sql, params)
        conn.commit()
    finally:
        conn.close()


def force_rmtree(path: Path) -> None:
    import stat

    def _chmod(func, target, _exc):  # noqa: ANN001 - shutil callback
        os.chmod(target, stat.S_IWRITE)
        func(target)

    if path.exists():
        shutil.rmtree(path, onerror=_chmod)


# --------------------------------------------------------------------------- #
# Real corpus: 8 genuine questions of the production database.
# --------------------------------------------------------------------------- #

def real_questions() -> list[dict]:
    conn = sqlite3.connect(f"file:{PROD_DB}?mode=ro", uri=True)
    try:
        conn.row_factory = sqlite3.Row
        picked = conn.execute(
            "select qid, stem, options_json, answer, explanation, module, second_level "
            "from questions where is_archived=0 and status='active' "
            "and answer is not null and length(answer) between 1 and 4 "
            "and options_json is not null and explanation is not null "
            "order by id limit 8"
        ).fetchall()
    finally:
        conn.close()
    questions = []
    for row in picked:
        options = row["options_json"]
        if isinstance(options, str):
            options = json.loads(options)
        if not isinstance(options, dict) or len(options) < 2:
            continue
        questions.append(
            {
                "qid": str(row["qid"]),
                "stem": (row["stem"] or "").strip(),
                "options": {str(k): str(v) for k, v in options.items()},
                "answer": str(row["answer"]).strip().upper(),
                "explanation": (row["explanation"] or "").strip(),
                "second_level": (row["second_level"] or "行测").strip(),
            }
        )
    if len(questions) < 8:
        raise RuntimeError(f"only {len(questions)} usable real questions found")
    return questions


def render(question: dict, number: int, whitespace: bool = False) -> str:
    lines = [f"## 第 {number} 题 <sub>qid {question['qid']} · {question['second_level']}</sub>", ""]
    stem = question["stem"]
    if whitespace:
        # Formatting-only edit: trailing spaces survive as file bytes but vanish
        # after normalisation, so the qid must classify as unchanged.
        stem = stem + "  "
    lines.append(stem)
    lines.append("")
    for key in sorted(question["options"]):
        lines.append(f"- **{key}**. {question['options'][key]}")
    lines.append("")
    lines.append(f"**答案**：{question['answer']}")
    lines.append(f"**官方解析**：{question['explanation']}")
    lines.append("")
    return "\n".join(lines)


PAPER = "01-言语理解/2023国考行测.md"


def write_paper(questions: list[dict], skip_qid: str | None = None, whitespace_qid: str | None = None,
                extra: str = "") -> None:
    body = [
        "---",
        "试卷: 2023 国考行测（节选）",
        "地区: 国考",
        "年份: 2023",
        "模块: 言语理解",
        "类型: 真题",
        f"题数: {len(questions)}",
        "---",
        "",
    ]
    for number, question in enumerate(questions, start=1):
        if skip_qid and question["qid"] == skip_qid:
            continue
        body.append(render(question, number, whitespace=question["qid"] == whitespace_qid))
    if extra:
        body.append(extra)
    (CORPUS / PAPER).write_text("\n".join(body), encoding="utf-8")


def git(args: list[str], cwd: Path = CORPUS) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True, encoding="utf-8"
    ).stdout.strip()


def build_corpus(questions: list[dict]) -> str:
    """Commit the unchanged real questions as the initial corpus state."""
    force_rmtree(CORPUS)
    (CORPUS / Path(PAPER).parent).mkdir(parents=True, exist_ok=True)
    write_paper(questions)
    git(["init", "-q", "-b", "main"])
    git(["config", "user.email", "e2e@t05sched.cn"])
    git(["config", "user.name", "t05 e2e"])
    git(["add", "."])
    git(["commit", "-q", "-m", "base: real questions"])
    return git(["rev-parse", "HEAD"])


def commit_changes(questions: list[dict]) -> str:
    """Second commit: answer edit, whitespace-only edit, deletion, new question."""
    changed = json.loads(json.dumps(questions))
    changed[0]["answer"] = "A" if changed[0]["answer"] != "A" else "B"
    write_paper(changed, skip_qid=questions[2]["qid"], whitespace_qid=questions[1]["qid"],
                extra=render(
                    {
                        "qid": NEW_QID,
                        "stem": "【新增】某单位共有职工 120 人，其中党员占 40%，女职工占 55%，求党员女职工人数。",
                        "options": {"A": "18", "B": "24", "C": "30", "D": "36"},
                        "answer": "B",
                        "explanation": "党员 120×40%=48 人，女职工 120×55%=66 人，两者交集无法由边际占比确定，故选 B 为示例答案。",
                        "second_level": "数量关系",
                    },
                    9,
                ))
    git(["add", "."])
    git(["commit", "-q", "-m", "sync: 1 added / 1 answer change / 1 whitespace / 1 deleted"])
    return git(["rev-parse", "HEAD"])


# --------------------------------------------------------------------------- #

def prepare_database() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    for path in (DB, DB.with_name("t05sched.db-wal"), DB.with_name("t05sched.db-shm")):
        path.unlink(missing_ok=True)
    src = sqlite3.connect(f"file:{PROD_DB}?mode=ro", uri=True)
    dst = sqlite3.connect(DB)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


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
        say("=== 0. copy production database, build real git corpus ===")
        prepare_database()
        questions = real_questions()
        base = build_corpus(questions)
        (WORK / "staging").mkdir(parents=True, exist_ok=True)
        REPORTS.mkdir(parents=True, exist_ok=True)
        check("real questions selected", len(questions) == 8, [q["qid"] for q in questions])
        check("git corpus base commit built", len(base) == 40, base[:8])
        check("database copy ready", counts("select count(*) from questions") > 3000,
              counts("select count(*) from questions"))

        say("=== 1. start mock model + backend ===")
        mock = subprocess.Popen(
            [str(PY), str(E2E / "t05_mock_llm.py"), "8096"],
            env={**os.environ, "T05_REVIEW_QID": questions[0]["qid"]},
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        wait_port(8096)
        env = {
            **os.environ,
            "XINGCE_DB_PATH": str(DB),
            "XINGCE_DATA_DIR": str(BACKEND / "data"),
            "XINGCE_GITHUB_STAGING_PATH": str(STAGING),
            "XINGCE_ADMIN_EMAIL": ADMIN[0],
            "XINGCE_ADMIN_PASSWORD": ADMIN[1],
            "XINGCE_JWT_SECRET": "t05-sched-e2e",
            "XINGCE_AUTO_SYNC_ENABLED": "false",
            "OPENAI_BASE_URL": f"{MOCK}/v1",
            "OPENAI_API_KEY": "t05-mock-key",
            "OPENAI_MODEL": "t05-mock",
            "SYNC_REPORT_DIR": str(REPORTS),
        }
        log = open(E2E / "t05_schedule_server.log", "w", encoding="utf-8")
        server = subprocess.Popen(
            [str(PY), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8097", "--log-level", "warning"],
            cwd=BACKEND, env=env, stdout=log, stderr=subprocess.STDOUT,
        )
        wait_port(8097)
        check("backend reachable", http("GET", "/health").get("status") == "ok", "")

        say("=== 2. login + seed real user history ===")
        token = http("POST", "/auth/login", payload={"email": ADMIN[0], "password": ADMIN[1]})["access_token"]
        http("POST", "/auth/register", payload={"email": "learner@t05sched.cn", "password": "Learner@05!", "nickname": "sched"})
        user = http("POST", "/auth/login", payload={"email": "learner@t05sched.cn", "password": "Learner@05!"})["access_token"]
        before = {
            "answers": counts("select count(*) from user_answers"),
            "wrong": counts("select count(*) from wrong_questions"),
            "favorites": counts("select count(*) from favorites"),
        }
        targets = []
        for qid in (questions[0]["qid"], questions[2]["qid"]):
            row = rows("select id from questions where qid=? order by id limit 1", (qid,))
            if not row:
                raise RuntimeError(f"seed question missing: {qid}")
            targets.append({"qid": qid, "id": int(row[0][0])})
        session = http("POST", "/practice/sessions", token=user, payload={"qids": [t["qid"] for t in targets]})
        session_id = session.get("id") or session.get("session_id")
        for item in targets:
            http("POST", f"/practice/sessions/{session_id}/answers", token=user,
                 payload={"question_id": item["id"], "answer": "Z", "time_spent_seconds": 20})
            http("POST", "/favorites", token=user, payload={"question_id": item["id"]})
        http("POST", f"/practice/sessions/{session_id}/finish", token=user)
        seeded = {
            "answers": counts("select count(*) from user_answers"),
            "wrong": counts("select count(*) from wrong_questions"),
            "favorites": counts("select count(*) from favorites"),
        }
        check("user history seeded", seeded["answers"] == before["answers"] + 2
              and seeded["favorites"] == before["favorites"] + 2, f"before={before} after={seeded}")

        say("=== 3. register source, initial sync, then commit real changes ===")
        repo = http("POST", "/admin/repos", token=token, payload={
            "name": "t05sched/local", "url": f"file:///{CORPUS.as_posix()}",
            "branch": "main", "role": "staging",
        })
        repo_id = int(repo["id"])
        initial = http("POST", f"/admin/repos/{repo_id}/sync", token=token)
        check("initial sync sees the corpus", bool(initial.get("commit") or initial.get("head_commit")),
              {k: initial.get(k) for k in ("commit", "head_commit", "added", "modified")})
        check("initial sync records base commit", counts(
            "select last_sync_commit from github_repositories where id=?", (repo_id,)) == base,
            counts("select last_sync_commit from github_repositories where id=?", (repo_id,)))

        # The initial sync runs on the unchanged base commit; the real changes
        # are committed only afterwards, so the scheduled diff sees them.
        head = commit_changes(questions)
        check("change commit built", len(head) == 40 and head != base, head[:8])
        patched = http("PATCH", f"/admin/repos/{repo_id}", token=token,
                       payload={"auto_sync_enabled": True, "sync_interval_minutes": 5})
        check("schedule policy saved", bool(patched.get("auto_sync_enabled")) and
              int(patched.get("sync_interval_minutes") or 0) == 5, patched)
        execute("update github_repositories set last_auto_sync_at = datetime('now','-10 minutes') where id=?", (repo_id,))
        overview = http("GET", "/admin/sync/schedule", token=token)
        row = next((item for item in overview if int(item["repository_id"]) == repo_id), {})
        check("repository is due", bool(row.get("is_due")), row)

        say("=== 4. run-due applies the scheduled sync ===")
        run = http("POST", "/admin/sync/run-due", token=token, payload={})
        check("one repository checked and synced", run.get("checked") == 1 and run.get("synced") == 1, run)
        first = (run.get("results") or [{}])[0]
        check("scheduled run reports qid changes", int(first.get("changes") or 0) >= 2, first)
        check("scheduled run enqueued distillation", int(first.get("enqueued") or 0) >= 2, first)
        check("last attempt timestamp advanced", counts(
            "select last_auto_sync_at from github_repositories where id=?", (repo_id,)) is not None, "")
        check("new question imported", counts("select count(*) from questions where qid=?", (NEW_QID,)) == 1,
              counts("select count(*) from questions where qid=?", (NEW_QID,)))
        check("changed question gains a new version", counts(
            "select count(*) from question_versions v join questions q on q.id=v.question_id where q.qid=?",
            (questions[0]["qid"],)) == 3, counts(
            "select count(*) from question_versions v join questions q on q.id=v.question_id where q.qid=?",
            (questions[0]["qid"],)))
        check("deleted question archived not destroyed",
              counts("select is_archived from questions where qid=?", (questions[2]["qid"],)) == 1,
              f"is_archived={counts('select is_archived from questions where qid=?', (questions[2]['qid'],))}")
        check("only substantive changes enqueued", counts(
            "select count(*) from distill_tasks") >= 2, counts("select count(*) from distill_tasks"))
        check("format-only question not enqueued", not rows(
            "select t.id from distill_tasks t join questions q on q.id=t.question_id where q.qid=?",
            (questions[1]["qid"],)), "0 tasks")
        check("user history untouched by scheduled sync",
              counts("select count(*) from user_answers") == seeded["answers"]
              and counts("select count(*) from favorites") == seeded["favorites"],
              f"answers={counts('select count(*) from user_answers')} favorites={counts('select count(*) from favorites')}")

        second = http("POST", "/admin/sync/run-due", token=token, payload={})
        check("second tick backs off (nothing due)", second.get("checked") == 0, second)

        say("=== 5. distill with mock model ===")
        module_row = rows("select module from questions where qid=?", (questions[0]["qid"],))
        subject = str(module_row[0][0]) if module_row else "数量关系"
        for point_name in ("平均数与增长率", "比重计算"):
            http("POST", "/knowledge/points", token=token,
                 payload={"name": point_name, "subject": subject, "level": 1})
        http("POST", "/admin/distill/process", token=token, payload={})
        deadline = time.time() + 240
        tasks: list[dict] = []
        while time.time() < deadline:
            tasks = http("GET", "/admin/distill?limit=50", token=token)
            if tasks and all(str(item.get("status")) not in ("pending", "running") for item in tasks):
                break
            time.sleep(2)
        statuses: dict[str, dict] = {}
        for item in tasks:
            found = rows("select qid from questions where id=?", (int(item.get("question_id") or 0),))
            if found:
                statuses[str(found[0][0])] = item
        check("added question distilled to success", str(statuses.get(NEW_QID, {}).get("status")) == "success",
              {k: v.get("status") for k, v in statuses.items()})
        review_task = statuses.get(questions[0]["qid"], {})
        check("answer-changed question parked for review", str(review_task.get("status")) == "review_required",
              review_task.get("status"))

        say("=== 6. human review of a parked distill task ===")
        approved = http("POST", f"/admin/distill/tasks/{int(review_task['id'])}/approve", token=token,
                        payload={"note": "人工复核通过"})
        check("review task approved", str(approved.get("status")) == "success", approved.get("status"))
        check("approved task aggregated a card version", counts(
            "select count(*) from knowledge_card_versions") > 0,
            counts("select count(*) from knowledge_card_versions"))
        check("knowledge cards exist", counts("select count(*) from knowledge_cards") > 0,
              counts("select count(*) from knowledge_cards"))
        check("knowledge relations exist", counts("select count(*) from knowledge_relations") > 0,
              counts("select count(*) from knowledge_relations"))

        say("=== 7. knowledge impact report ===")
        impact = http("GET", f"/admin/knowledge/impact?qids={NEW_QID},{questions[0]['qid']}", token=token)
        markdown = str(impact.get("markdown") or "")
        check("impact lists affected questions", int(impact.get("affected_question_count") or 0) >= 1,
              {k: impact.get(k) for k in ("affected_question_count", "rebuild_required")})
        check("impact links knowledge cards", len(impact.get("card_ids") or []) >= 1,
              len(impact.get("card_ids") or []))
        check("impact markdown written", "影响分析" in markdown and "知识卡" in markdown, markdown[:120])

        say("=== 8. consistency invariants ===")
        check("sqlite integrity ok", rows("pragma integrity_check") == [("ok",)], "")
        check("no foreign-key violations", not rows("pragma foreign_key_check"), len(rows("pragma foreign_key_check")))
        dup = rows("select qid, count(*) from questions where is_archived=0 group by qid having count(*) > 1")
        check("no duplicate active qid", not dup, dup)
        check("all user history preserved",
              counts("select count(*) from user_answers") == seeded["answers"]
              and counts("select count(*) from wrong_questions") >= seeded["wrong"]
              and counts("select count(*) from favorites") == seeded["favorites"],
              f"answers={counts('select count(*) from user_answers')} "
              f"wrong={counts('select count(*) from wrong_questions')} "
              f"favorites={counts('select count(*) from favorites')}")
        check("archived row still resolvable", counts(
            "select count(*) from questions where qid=?", (questions[2]["qid"],)) == 1, "kept")

        failed = [item for item in results if not item["ok"]]
        say(f"\n=== SUMMARY: {len(results) - len(failed)}/{len(results)} checks passed ===")
        (E2E / "t05_schedule_e2e_result.json").write_text(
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
