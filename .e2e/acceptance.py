"""Task06 上线验收：10 项检查，直接打真实 HTTP 接口（uvicorn 127.0.0.1:8010）.

输出 .e2e/acceptance_report.json + 控制台表格。所有结果均为真实调用记录。
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8010"
API = BASE + "/api/v1"
ROOT = Path(__file__).resolve().parent
RESULTS: list[dict] = []
HTTP_LOG: list[dict] = []
FINDINGS: list[dict] = []
ADMIN_EMAIL = "admin@task06.example.com"
ADMIN_PASSWORD = "admin-pass-12345"


def items_of(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("items", "data", "questions"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
    return []


def call(step: str, method: str, path: str, token: str | None = None, **kw):
    headers = kw.pop("headers", {}) or {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    started = time.perf_counter()
    try:
        resp = httpx.request(method, API + path, headers=headers, timeout=60, **kw)
    except Exception as exc:
        HTTP_LOG.append(
            {"step": step, "method": method, "url": path, "status": -1, "detail": f"EXC {type(exc).__name__}: {exc}"}
        )
        raise
    elapsed = time.perf_counter() - started
    try:
        body = resp.json()
    except ValueError:
        body = resp.text[:300]
    summary = json.dumps(body, ensure_ascii=False)[:220] if isinstance(body, (dict, list)) else str(body)
    HTTP_LOG.append(
        {"step": step, "method": method, "url": path, "status": resp.status_code, "ms": round(elapsed * 1000, 1), "detail": summary}
    )
    return resp, body


def record(item: str, name: str, ok: bool, evidence: str, extra: dict | None = None) -> None:
    RESULTS.append({"item": item, "name": name, "ok": bool(ok), "evidence": evidence, **(extra or {})})
    print(f"[{'PASS' if ok else 'FAIL'}] {item} {name} :: {evidence}")


def main() -> None:
    # ---------- 1 后端启动 ----------
    started = time.perf_counter()
    resp, body = call("1", "GET", "/health")
    record(
        "1 后端启动",
        "uvicorn 启动 + /health",
        resp.status_code == 200 and isinstance(body, dict) and body.get("status") == "ok",
        f"HTTP {resp.status_code} {body} ({(time.perf_counter()-started)*1000:.0f}ms)",
        {"body": body},
    )

    # ---------- 3 管理员登录 ----------
    resp, body = call("3", "POST", "/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    admin_token = (body or {}).get("access_token") if isinstance(body, dict) else None
    record(
        "3 管理员登录",
        "POST /auth/login (admin)",
        resp.status_code == 200 and bool(admin_token),
        f"HTTP {resp.status_code} token={'yes' if admin_token else 'no'}",
        {"has_token": bool(admin_token)},
    )
    resp, body = call("3b", "GET", "/auth/me", token=admin_token)
    record(
        "3b 管理员身份",
        "GET /auth/me role=admin",
        resp.status_code == 200 and isinstance(body, dict) and body.get("role") == "admin",
        f"HTTP {resp.status_code} role={(body or {}).get('role') if isinstance(body, dict) else body}",
    )
    resp, body = call("3c", "GET", "/admin/stats", token=admin_token)
    record(
        "3c 管理端只读接口",
        "GET /admin/stats",
        resp.status_code == 200,
        f"HTTP {resp.status_code} keys={sorted(body.keys())[:8] if isinstance(body, dict) else type(body).__name__}",
    )

    # ---------- 4 普通用户注册/登录 ----------
    email = f"student{int(time.time())}@task06.example.com"
    resp, body = call("4", "POST", "/auth/register", json={"email": email, "password": "student-pass-1", "full_name": "验收学生"})
    reg_ok = resp.status_code in (200, 201)
    resp2, body2 = call("4", "POST", "/auth/login", json={"email": email, "password": "student-pass-1"})
    user_token = (body2 or {}).get("access_token") if isinstance(body2, dict) else None
    record(
        "4 普通用户",
        "注册 + 登录",
        reg_ok and resp2.status_code == 200 and bool(user_token),
        f"register HTTP {resp.status_code}; login HTTP {resp2.status_code} token={'yes' if user_token else 'no'}",
        {"email": email},
    )
    resp, body = call("4b", "GET", "/auth/me", token=user_token)
    record(
        "4b 学生身份",
        "GET /auth/me role=student",
        resp.status_code == 200 and isinstance(body, dict) and body.get("role") == "student",
        f"HTTP {resp.status_code} role={(body or {}).get('role') if isinstance(body, dict) else body}",
    )
    resp, body = call("4c", "GET", "/admin/stats", token=user_token)
    record(
        "4c 越权拦截",
        "学生访问 admin 接口应 403",
        resp.status_code == 403,
        f"HTTP {resp.status_code} detail={(body or {}).get('detail') if isinstance(body, dict) else body}",
    )

    # ---------- 5 抽题 → 答题 → 交卷 ----------
    resp, sess = call("5", "POST", "/practice/sessions", token=user_token, json={"mode": "random", "limit": 5, "shuffle": True})
    ok5 = resp.status_code in (200, 201)
    sid = sess.get("id") if isinstance(sess, dict) else None
    questions = items_of(sess)
    answered = 0
    if sid and questions:
        for idx, q in enumerate(questions[:3]):
            qid_int = q.get("question_id") or q.get("id")
            r, _b = call(
                "5",
                "POST",
                f"/practice/sessions/{sid}/answers",
                token=user_token,
                json={"question_id": qid_int, "answer": "A", "time_spent_seconds": 12 + idx},
            )
            if r.status_code in (200, 201):
                answered += 1
    finish_ok = False
    if sid:
        r, fb = call("5", "POST", f"/practice/sessions/{sid}/finish", token=user_token, json={})
        finish_ok = r.status_code in (200, 201)
    record(
        "5 练习闭环",
        "抽题 → 答题 → 交卷",
        ok5 and answered > 0 and finish_ok,
        f"session HTTP {resp.status_code} id={sid} 题数={len(questions)} 已答={answered} finish={finish_ok}",
        {"session_id": sid, "answered": answered, "questions": len(questions)},
    )

    # ---------- 5b 考试闭环 ----------
    resp, exam = call("5b", "POST", "/exams", token=user_token, json={"title": "验收模拟考", "question_count": 10, "shuffle": True})
    eid = exam.get("id") if isinstance(exam, dict) else None
    eqs = items_of(exam)
    exam_ans = 0
    if eid and eqs:
        payload = {"answers": [{"question_id": (eqs[0].get("question_id") or eqs[0].get("id")), "answer": "B"}]}
        r, _b = call("5b", "POST", f"/exams/{eid}/submit", token=user_token, json=payload)
        if r.status_code in (200, 201):
            exam_ans = 1
    record(
        "5b 考试闭环",
        "生成试卷 → 提交答案",
        resp.status_code in (200, 201) and eid is not None and exam_ans > 0,
        f"POST /exams HTTP {resp.status_code} id={eid} 题数={len(eqs)} 提交={exam_ans}",
        {"exam_id": eid},
    )

    # ---------- 6 知识卡 / 知识点查询 ----------
    resp, cards = call("6", "GET", "/knowledge/cards", token=user_token)
    resp2, points = call("6", "GET", "/knowledge/points", token=user_token)
    resp3, rels = call("6", "GET", "/knowledge/relations", token=user_token)
    record(
        "6 知识卡",
        "GET cards/points/relations",
        resp.status_code == 200 and resp2.status_code == 200 and resp3.status_code == 200,
        f"cards HTTP {resp.status_code} 条数={len(items_of(cards))}; points={len(items_of(points))}; relations={len(items_of(rels))}",
        {"cards": len(items_of(cards)), "points": len(items_of(points))},
    )

    # ---------- 7 搜索 ----------
    resp, found = call("7", "GET", "/search", token=user_token, params={"q": "资料分析", "limit": 10})
    n_hits = len(items_of(found))
    record(
        "7 搜索",
        "GET /search?q=资料分析",
        resp.status_code == 200 and n_hits > 0,
        f"HTTP {resp.status_code} 命中={n_hits}",
        {"hits": n_hits},
    )

    # ---------- 8 增量同步 (dry-run) ----------
    resp, diff = call("8", "POST", "/admin/repos/1/sync", token=admin_token, params={"dry_run": "true"})
    record(
        "8 增量同步",
        "POST /admin/repos/1/sync?dry_run=true",
        resp.status_code == 200 and isinstance(diff, dict) and "commit" in diff,
        f"HTTP {resp.status_code} commit={(diff or {}).get('commit') if isinstance(diff, dict) else diff} "
        f"changes={len((diff or {}).get('changes') or []) if isinstance(diff, dict) else 'n/a'} "
        f"protected={(diff or {}).get('protected') if isinstance(diff, dict) else None}",
        {"dry_run": True},
    )
    # 已知缺陷探针：/admin/sync 对已存在仓库应直接同步，实际永远 400（sync_facade.sync else 分支抛错）
    resp_bad, bad = call("8c", "POST", "/admin/sync", token=admin_token, json={"name": "local corpus", "dry_run": True})
    FINDINGS.append(
        {
            "id": "DEF-1",
            "severity": "P1",
            "where": "backend/app/services/sync_facade.py:29-40",
            "title": "POST /admin/sync 对已存在的仓库永远返回 400",
            "detail": "repo 命中后 else 分支 raise BadRequestError('name or full_name/url is required')，"
            f"实测已存在仓库 local corpus 返回 HTTP {resp_bad.status_code} {bad}",
            "impact": "管理端『同步』按钮对已登记仓库不可用，只能改调 /admin/repos/{id}/sync",
        }
    )
    resp, hist = call("8b", "GET", "/admin/sync/history", token=admin_token)
    record(
        "8b 同步历史",
        "GET /admin/sync/history",
        resp.status_code == 200,
        f"HTTP {resp.status_code} 记录数={len(items_of(hist))}",
        {"rows": len(items_of(hist))},
    )

    # ---------- 9 增量蒸馏 ----------
    mock_log = ROOT / "mock_llm_calls.log"
    before = len(mock_log.read_text(encoding="utf-8").strip().splitlines()) if mock_log.exists() else 0
    resp, enq = call("9", "POST", "/admin/distill/enqueue", token=admin_token, json={"question_id": 1, "priority": 5})
    task_id = (enq or {}).get("id") or (enq or {}).get("task_id")
    resp2, proc = call("9", "POST", "/admin/distill/process", token=admin_token)
    time.sleep(1)
    resp3, tasks = call("9", "GET", "/admin/distill", token=admin_token, params={"status": "success", "limit": 50})
    distilled = [t for t in items_of(tasks) if isinstance(t, dict) and t.get("question_id") == 1]
    after = len(mock_log.read_text(encoding="utf-8").strip().splitlines()) if mock_log.exists() else 0
    record(
        "9 增量蒸馏",
        "enqueue(question_id=1) → process → success",
        resp.status_code in (200, 201) and bool(distilled) and (after - before) > 0,
        f"enqueue HTTP {resp.status_code} id={task_id}; process={json.dumps(proc, ensure_ascii=False)[:140] if isinstance(proc, dict) else proc}; "
        f"任务 success={len(distilled)}; 模型调用增量={after - before}",
        {"task_id": task_id, "mock_calls_delta": after - before},
    )
    resp, t2 = call("9b", "GET", "/admin/distill", token=admin_token, params={"limit": 100})
    statuses: dict[str, int] = {}
    for t in items_of(t2):
        if isinstance(t, dict):
            statuses[t.get("status")] = statuses.get(t.get("status"), 0) + 1
    record("9b 蒸馏任务表", "GET /admin/distill 状态分布", resp.status_code == 200, f"HTTP {resp.status_code} {statuses}", {"statuses": statuses})

    # ---------- 10 日志真实性 ----------
    resp, logs = call("10", "GET", "/admin/logs", token=admin_token, params={"limit": 5})
    log_rows = len(items_of(logs))
    resp2, summ = call("10", "GET", "/admin/logs/summary", token=admin_token)
    record(
        "10 日志",
        "GET /admin/logs 有真实写入",
        resp.status_code == 200 and log_rows > 0,
        f"logs HTTP {resp.status_code} 条数={log_rows}; summary={json.dumps(summ, ensure_ascii=False)[:160] if isinstance(summ, dict) else summ}",
        {"log_rows": log_rows},
    )

    # ---------- 2 前端页面 ----------
    fe = "http://127.0.0.1:8080/"
    started = time.perf_counter()
    try:
        r = httpx.get(fe, timeout=15)
        idx = r.text
        assets = [a for a in idx.split('"') if a.startswith("/assets/")]
        detail = []
        asset_ok = True
        for a in assets[:4]:
            ra = httpx.get(fe.rstrip("/") + a, timeout=15)
            detail.append(f"{a}:{ra.status_code}")
            asset_ok = asset_ok and ra.status_code == 200
        record(
            "2 前端页面",
            "静态站点 index + 首屏资源",
            r.status_code == 200 and asset_ok and len(assets) > 0,
            f"index HTTP {r.status_code} 资源={len(assets)} {detail} ({1000*(time.perf_counter()-started):.0f}ms)",
            {"assets": len(assets)},
        )
    except Exception as exc:
        record("2 前端页面", "静态站点", False, f"EXC {type(exc).__name__}: {exc}")

    ok = sum(1 for r in RESULTS if r["ok"])
    print(f"\n=== {ok}/{len(RESULTS)} 项通过 ===")
    (ROOT / "acceptance_report.json").write_text(
        json.dumps(
            {
                "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "passed": ok,
                "total": len(RESULTS),
                "results": RESULTS,
                "findings": FINDINGS,
                "http_log": HTTP_LOG,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"http 调用记录 {len(HTTP_LOG)} 条 → .e2e/acceptance_report.json")


if __name__ == "__main__":
    main()
