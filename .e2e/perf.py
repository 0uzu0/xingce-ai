"""Task06 性能测试：8 项指标，全部打真实接口（uvicorn 127.0.0.1:8010）。

输出 .e2e/perf_report.json + 控制台结论。
"""
from __future__ import annotations

import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8010/api/v1"
FRONT = "http://127.0.0.1:8080/"
ROOT = Path(__file__).resolve().parent
ADMIN_EMAIL = "admin@task06.example.com"
ADMIN_PASSWORD = "admin-pass-12345"
RESULT: dict = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "items": []}


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(round((p / 100) * (len(ordered) - 1))))
    return ordered[idx]


def record(name: str, ok: bool, detail: str, extra: dict | None = None) -> None:
    RESULT["items"].append({"name": name, "ok": ok, "detail": detail, **(extra or {})})
    print(f"[{'PASS' if ok else 'FAIL'}] {name} :: {detail}")


def timed(client: httpx.Client, method: str, url: str, **kw) -> tuple[int, float]:
    started = time.perf_counter()
    resp = client.request(method, url, **kw)
    return resp.status_code, (time.perf_counter() - started) * 1000


def main() -> None:
    client = httpx.Client(timeout=60)
    login = client.post(BASE + "/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # ---------- 1 首页首屏（静态资源链路） ----------
    t0 = time.perf_counter()
    idx = client.get(FRONT)
    assets = [a for a in idx.text.split('"') if a.startswith("/assets/")]
    for a in assets:
        client.get(FRONT.rstrip("/") + a)
    first_paint_ms = (time.perf_counter() - t0) * 1000
    record(
        "1 首页首屏加载",
        first_paint_ms < 2000,
        f"index+{len(assets)} 个首屏资源本地总耗时 {first_paint_ms:.0f}ms（阈值 2000ms）",
        {"ms": round(first_paint_ms, 1)},
    )

    # ---------- 2 抽题接口 P95 ----------
    lat: list[float] = []
    for _ in range(100):
        status, ms = timed(client, "POST", BASE + "/practice/sessions", headers=headers, json={"mode": "random", "limit": 10})
        lat.append(ms)
    record(
        "2 抽题接口 P95",
        pct(lat, 95) < 300,
        f"100 次 POST /practice/sessions P95={pct(lat,95):.0f}ms 平均={statistics.mean(lat):.0f}ms（阈值 300ms）",
        {"p95": round(pct(lat, 95), 1), "avg": round(statistics.mean(lat), 1), "n": 100},
    )

    # ---------- 3 答题接口 P95 ----------
    sess = client.post(BASE + "/practice/sessions", headers=headers, json={"mode": "random", "limit": 50}).json()
    sid = sess.get("id")
    qids = [q.get("question_id") or q.get("id") for q in (sess.get("questions") or [])][:60]
    lat = []
    submitted = 0
    for i in range(200):
        qid = qids[i % len(qids)]
        status, ms = timed(
            client,
            "POST",
            BASE + f"/practice/sessions/{sid}/answers",
            headers=headers,
            json={"question_id": qid, "answer": "A", "time_spent_seconds": 5},
        )
        lat.append(ms)
        submitted += 1 if status in (200, 201) else 0
    record(
        "3 答题接口 P95",
        pct(lat, 95) < 200,
        f"200 次 POST answers P95={pct(lat,95):.0f}ms 平均={statistics.mean(lat):.0f}ms 成功={submitted}/200（阈值 200ms）",
        {"p95": round(pct(lat, 95), 1), "avg": round(statistics.mean(lat), 1), "ok": submitted},
    )

    # ---------- 4 搜索接口 P95 ----------
    lat = []
    queries = ["资料分析", "言语理解", "数量关系", "判断推理", "常识判断"]
    for i in range(50):
        status, ms = timed(client, "GET", BASE + "/search", headers=headers, params={"q": queries[i % len(queries)], "limit": 20})
        lat.append(ms)
    record(
        "4 搜索接口 P95",
        pct(lat, 95) < 500,
        f"50 次 GET /search P95={pct(lat,95):.0f}ms 平均={statistics.mean(lat):.0f}ms（阈值 500ms）",
        {"p95": round(pct(lat, 95), 1), "avg": round(statistics.mean(lat), 1)},
    )

    # ---------- 5 知识卡/知识点查询 P95 ----------
    lat = []
    for _ in range(50):
        for path in ("/knowledge/cards", "/knowledge/points", "/knowledge/relations"):
            status, ms = timed(client, "GET", BASE + path, headers=headers)
            lat.append(ms)
    record(
        "5 知识卡查询 P95",
        pct(lat, 95) < 300,
        f"150 次知识卡/知识点/关联查询 P95={pct(lat,95):.0f}ms 平均={statistics.mean(lat):.0f}ms（阈值 300ms）",
        {"p95": round(pct(lat, 95), 1), "avg": round(statistics.mean(lat), 1)},
    )

    # ---------- 6 分页列表 P95 ----------
    lat = []
    for page in range(1, 51):
        status, ms = timed(client, "GET", BASE + "/questions", headers=headers, params={"page": page, "page_size": 20})
        lat.append(ms)
    record(
        "6 分页列表 P95",
        pct(lat, 95) < 300,
        f"50 页 GET /questions P95={pct(lat,95):.0f}ms 平均={statistics.mean(lat):.0f}ms（阈值 300ms）",
        {"p95": round(pct(lat, 95), 1), "avg": round(statistics.mean(lat), 1)},
    )

    # ---------- 7 并发混合请求错误率 ----------
    def worker(_i: int) -> list[int]:
        codes: list[int] = []
        with httpx.Client(timeout=60) as c:
            for j in range(10):
                action = ( _i + j) % 4
                if action == 0:
                    r = c.get(BASE + "/questions", headers=headers, params={"page": 1, "page_size": 10})
                elif action == 1:
                    r = c.get(BASE + "/search", headers=headers, params={"q": "资料分析", "limit": 10})
                elif action == 2:
                    r = c.get(BASE + "/knowledge/cards", headers=headers)
                else:
                    r = c.post(BASE + "/practice/sessions", headers=headers, json={"mode": "random", "limit": 5})
                codes.append(r.status_code)
        return codes

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=50) as pool:
        all_codes = [code for group in pool.map(worker, range(50)) for code in group]
    elapsed = time.perf_counter() - started
    bad = [c for c in all_codes if c >= 400]
    record(
        "7 50 并发错误率",
        len(bad) / max(1, len(all_codes)) < 0.01,
        f"50 并发 × 10 请求 = {len(all_codes)} 次，耗时 {elapsed:.1f}s，非 2xx={len(bad)} 错误率={len(bad)/max(1,len(all_codes))*100:.2f}%（阈值 <1%）",
        {"requests": len(all_codes), "errors": len(bad), "seconds": round(elapsed, 1)},
    )

    # ---------- 8 检索索引重建耗时 ----------
    status, ms = timed(client, "POST", BASE + "/admin/search/rebuild", headers=headers)
    record(
        "8 检索索引重建",
        status in (200, 201) and ms < 10000,
        f"POST /admin/search/rebuild HTTP {status} 耗时={ms:.0f}ms（阈值 10s）",
        {"ms": round(ms, 1), "status": status},
    )

    ok = sum(1 for r in RESULT["items"] if r["ok"])
    print(f"\n=== 性能 {ok}/{len(RESULT['items'])} 项达标 ===")
    (ROOT / "perf_report.json").write_text(json.dumps(RESULT, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
