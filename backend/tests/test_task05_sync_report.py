"""Task05 P1: ``/admin/sync`` 签名修复、幂等增量与同步报告生成链路。

覆盖：
* ``sync_facade.sync`` 新签名（``repo_id`` / ``base_commit`` / ``head_commit``）；
* 已存在仓库二次同步走增量而不是 400；
* ``sync_report_service.generate_report`` 产出 Markdown + JSON 并落库
  ``update_reports``，同一天多次追加 ``-2`` 编号；
* ``GET /admin/sync/report/{history_id}`` 回读已落库报告。
所有用例使用 ``task05_api`` 的临时 SQLite，并通过 ``SYNC_REPORT_DIR`` 把产物
写到 ``tmp_path``，生产 ``docs/`` 不会被写入。
"""
from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import func, select

from tests._task05_fixtures import (  # noqa: F401 - dependency gate
    admin_headers,
    pytestmark,
    task05_api,
)
from app.models import GithubRepository, Question, SyncHistory, UpdateReport
from app.services import sync_report_service

api = task05_api("task05_sync_report_api.sqlite3")

QUESTION_TEMPLATE = """\
---
试卷: Task05 sync sample
年份: 2025
模块: 05-判断推理
题数: 1
---

## 第 1 题 <sub>qid {qid} · 逻辑判断</sub>

下列说法正确？

- **A** 甲
- **B** 乙

**答案**：A

**官方解析**：测试解析。
"""


def _corpus(tmp_path: Path, qid: str) -> Path:
    """Write a minimal corpus tree usable by ``import_corpus``."""
    corpus = tmp_path / f"corpus-{qid}"
    paper_dir = corpus / "05-判断推理"
    paper_dir.mkdir(parents=True, exist_ok=True)
    (paper_dir / "sample.md").write_text(QUESTION_TEMPLATE.format(qid=qid), encoding="utf-8")
    return corpus


def _sync(client, headers, **body):
    """POST /admin/sync and return the raw response."""
    return client.post("/api/v1/admin/sync", json=body, headers=headers)


# --------------------------------------------------------------------------- #
# 1. 新仓库首次同步：注册成功并生成报告文件 + update_reports 行
# --------------------------------------------------------------------------- #
def test_first_sync_registers_repository_and_writes_report(api, tmp_path, monkeypatch):
    client, session = api
    out_dir = tmp_path / "docs"
    monkeypatch.setenv("SYNC_REPORT_DIR", str(out_dir))
    headers = admin_headers(session)
    corpus = _corpus(tmp_path, "740101")

    response = _sync(
        client,
        headers,
        name="task05/first",
        full_name="task05/first",
        url="https://github.com/task05/first.git",
        branch="feature/one",
        source_dir=str(corpus),
        apply=True,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["repository_created"] is True
    assert body["repository_name"] == "task05/first"
    assert isinstance(body["sync_history_id"], int)

    report = body["report"]
    assert report["history_id"] == body["sync_history_id"]
    markdown = Path(report["markdown_path"])
    json_path = Path(report["json_path"])
    assert markdown.exists() and markdown.name.startswith("sync-update-report-")
    assert markdown.suffix == ".md"
    assert json_path.exists() and json_path.suffix == ".json"
    assert "增量更新报告" in markdown.read_text(encoding="utf-8")

    session.expire_all()
    assert session.scalar(select(func.count()).select_from(UpdateReport)) == 1
    assert session.scalar(select(func.count()).select_from(Question)) == 1

    listed = client.get("/api/v1/admin/update-reports", headers=headers)
    assert listed.status_code == 200, listed.text
    assert listed.json()["items"][0]["repository"] == "task05/first"


# --------------------------------------------------------------------------- #
# 2. 已存在仓库二次同步：走增量，不再 400；报告追加 -2 编号
# --------------------------------------------------------------------------- #
def test_second_sync_is_incremental_and_appends_report_number(api, tmp_path, monkeypatch):
    client, session = api
    out_dir = tmp_path / "docs"
    monkeypatch.setenv("SYNC_REPORT_DIR", str(out_dir))
    headers = admin_headers(session)
    corpus = _corpus(tmp_path, "740102")

    first = _sync(
        client,
        headers,
        name="task05/second",
        url="https://github.com/task05/second.git",
        branch="feature/two",
        source_dir=str(corpus),
        apply=True,
    )
    assert first.status_code == 200, first.text
    second = _sync(
        client,
        headers,
        full_name="task05/second",
        branch="feature/two",
        source_dir=str(corpus),
        apply=True,
    )
    assert second.status_code == 200, second.text
    body = second.json()
    assert body["repository_created"] is False
    assert body["report"]["markdown_path"].endswith("-2.md")

    session.expire_all()
    # 语料导入会额外登记一个 ``local corpus`` 仓库（role=local），这里只统计目标仓库。
    registered = [
        row
        for row in session.scalars(select(GithubRepository))
        if row.full_name == "task05/second"
    ]
    assert len(registered) == 1
    assert session.scalar(select(func.count()).select_from(Question)) == 1  # 幂等导入
    assert session.scalar(select(func.count()).select_from(UpdateReport)) == 2
    assert len(list(out_dir.glob("sync-update-report-*.md"))) == 2


# --------------------------------------------------------------------------- #
# 3. 指定 base/head commit：语义进入响应与 SyncHistory
# --------------------------------------------------------------------------- #
def test_sync_records_explicit_base_and_head_commit(api, tmp_path, monkeypatch):
    client, session = api
    monkeypatch.setenv("SYNC_REPORT_DIR", str(tmp_path / "docs"))
    headers = admin_headers(session)
    corpus = _corpus(tmp_path, "740103")

    created = _sync(
        client,
        headers,
        name="task05/commits",
        url="https://github.com/task05/commits.git",
        branch="feature/three",
        source_dir=str(corpus),
        apply=True,
    ).json()
    repo_id = int(created["repository"]["id"])

    response = _sync(
        client,
        headers,
        repo_id=repo_id,
        base_commit="a" * 40,
        head_commit="b" * 40,
        source_dir=str(corpus),
        apply=True,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["base_commit"] == "a" * 40
    assert body["head_commit"] == "b" * 40

    session.expire_all()
    # 本地语料导入本身也会写一条 SyncHistory（commit="local-import"），
    # 因此按 repository_id 过滤到目标仓库的那条。
    history = session.scalar(
        select(SyncHistory)
        .where(SyncHistory.repository_id == repo_id)
        .order_by(SyncHistory.id.desc())
        .limit(1)
    )
    assert history.commit_sha == "b" * 40
    assert history.summary_json["base_commit"] == "a" * 40
    assert session.get(GithubRepository, repo_id).last_sync_commit == "b" * 40


# --------------------------------------------------------------------------- #
# 4. dry_run 不生成报告，也不写 update_reports
# --------------------------------------------------------------------------- #
def test_dry_run_sync_skips_report(api, tmp_path, monkeypatch):
    client, session = api
    out_dir = tmp_path / "docs"
    monkeypatch.setenv("SYNC_REPORT_DIR", str(out_dir))
    headers = admin_headers(session)
    corpus = _corpus(tmp_path, "740104")

    response = _sync(
        client,
        headers,
        name="task05/dry",
        url="https://github.com/task05/dry.git",
        branch="feature/four",
        source_dir=str(corpus),
        dry_run=True,
    )
    assert response.status_code == 200, response.text
    assert "report" not in response.json()
    assert not out_dir.exists()


# --------------------------------------------------------------------------- #
# 5. 缺少仓库标识 → 400（新语义的显式错误，而不是 TypeError/500）
# --------------------------------------------------------------------------- #
def test_sync_without_repository_identity_is_400(api):
    client, session = api
    headers = admin_headers(session)
    response = _sync(client, headers, apply=True)
    assert response.status_code == 400, response.text
    assert "repo_id" in response.json()["detail"]


# --------------------------------------------------------------------------- #
# 6. 报告回读端点：已落库 → 返回 JSON 全文；未知 id → 404
# --------------------------------------------------------------------------- #
def test_sync_report_endpoint_reads_stored_report(api, tmp_path, monkeypatch):
    client, session = api
    monkeypatch.setenv("SYNC_REPORT_DIR", str(tmp_path / "docs"))
    headers = admin_headers(session)
    corpus = _corpus(tmp_path, "740105")

    created = _sync(
        client,
        headers,
        name="task05/report",
        url="https://github.com/task05/report.git",
        branch="feature/five",
        source_dir=str(corpus),
        apply=True,
    ).json()
    history_id = int(created["sync_history_id"])

    response = client.get(f"/api/v1/admin/sync/report/{history_id}", headers=headers)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["sync_history_id"] == history_id
    assert payload["repository"] == "task05/report"
    document = payload["document"]
    assert document is not None and document["repository"] == "task05/report"
    assert isinstance(document["counts"], dict)
    assert payload["markdown_path"].endswith(".md")

    missing = client.get("/api/v1/admin/sync/report/999999", headers=headers)
    assert missing.status_code == 404, missing.text


# --------------------------------------------------------------------------- #
# 7. 服务层：同一天多次生成追加编号，JSON 报告内容完整
# --------------------------------------------------------------------------- #
def test_generate_report_appends_sequence_and_keeps_json(api, tmp_path):
    _client, session = api
    out_dir = tmp_path / "docs-direct"
    repo = GithubRepository(
        name="task05/service",
        full_name="task05/service",
        url="https://github.com/task05/service.git",
        branch="feature/six",
        role="staging",
    )
    session.add(repo)
    session.flush()

    first = sync_report_service.generate_report(
        session,
        {
            "counts": {"added": 2, "modified": 1, "unchanged": 3, "archived": 0},
            "distill": {"enqueued": 2, "succeeded": 1, "pending": 1, "review_required": 1},
            "timing": {"started_at": "2026-12-11T10:00:00", "finished_at": "2026-12-11T10:00:05"},
            "exceptions": [{"qid": "740199", "message": "示例异常"}],
        },
        repo=repo,
        out_dir=out_dir,
    )
    second = sync_report_service.generate_report(
        session,
        {"counts": {"added": 0, "modified": 0, "unchanged": 1, "archived": 0}},
        repo=repo,
        out_dir=out_dir,
    )
    assert first["markdown_path"].endswith(".md")
    assert first["markdown_path"] != second["markdown_path"]
    assert second["markdown_path"].endswith("-2.md")
    assert Path(second["json_path"]).name.endswith("-2.json")

    document = first["document"]
    assert document["repository"] == "task05/service"
    assert document["counts"]["added"] == 2
    assert document["distill"]["review_required"] == 1
    text = Path(first["markdown_path"]).read_text(encoding="utf-8")
    assert "新增" in text and "蒸馏" in text and "740199" in text

    session.expire_all()
    assert session.scalar(select(func.count()).select_from(UpdateReport)) == 2
    stored = session.scalar(select(UpdateReport).order_by(UpdateReport.id))
    assert stored.counts_json["added"] == 2
    assert stored.timing_json["sync_history_id"] is None


# --------------------------------------------------------------------------- #
# 8. 报告刷新：导入时蒸馏块必为 0，刷新后用实时任务状态覆盖同名产物
# --------------------------------------------------------------------------- #
def test_refresh_report_overwrites_artefacts_with_live_distill_stats(api, tmp_path, monkeypatch):
    from app.models import DistillTask

    client, session = api
    out_dir = tmp_path / "docs"
    monkeypatch.setenv("SYNC_REPORT_DIR", str(out_dir))
    headers = admin_headers(session)
    response = _sync(
        client,
        headers,
        name="task05/refresh",
        full_name="task05/refresh",
        url="https://github.com/task05/refresh.git",
        branch="main",
        source_dir=str(_corpus(tmp_path, "740301")),
        head_commit="abcdef0123456789",
        apply=True,
    )
    assert response.status_code == 200, response.text
    report = response.json()["report"]
    history_id = response.json()["sync_history_id"]
    assert int((report["document"].get("distill") or {}).get("success") or 0) == 0

    question = session.scalar(select(Question).where(Question.qid == "740301"))
    session.add_all(
        [
            DistillTask(question_id=int(question.id), status="success", model_name="mock"),
            DistillTask(question_id=int(question.id), status="review_required", model_name="mock"),
            DistillTask(question_id=int(question.id), status="pending", model_name="mock"),
        ]
    )
    session.flush()

    refreshed = sync_report_service.refresh_report(session, int(history_id))
    session.expire_all()

    distill = refreshed["document"]["distill"]
    assert distill["success"] == 1 and distill["review_required"] == 1 and distill["pending"] == 1
    markdown = Path(refreshed["markdown_path"]).read_text(encoding="utf-8")
    assert "review_required" in markdown or "待审核" in markdown
    stored = session.scalar(select(UpdateReport))
    assert stored.distill_json["success"] == 1
    assert stored.timing_json["refreshed_at"]
