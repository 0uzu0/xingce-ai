"""Task05: data-source lineage, per-repository scheduled sync and review closure.

Covers the remaining Task-05 gaps:

* ``GithubRepository`` lineage (main / fork / upstream) and ``PATCH
  /admin/repos/{id}`` validation.
* Per-repository scheduled sync: ``GET /admin/sync/schedule`` and ``POST
  /admin/sync/run-due`` only touch repositories whose interval has elapsed.
* ``review_required`` distill tasks can be approved (card version created) or
  rejected (never aggregated), and only once.
* ``GET /admin/knowledge/impact`` returns the analysis plus a Markdown report.
"""
from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy import func, select

from tests._task05_fixtures import admin_headers, pytestmark, task05_api  # noqa: F401

from app.models import (
    DistillTask,
    GithubRepository,
    KnowledgeCard,
    KnowledgeCardVersion,
    Question,
    QuestionKnowledge,
    QuestionVersion,
)
from app.services.auto_sync_service import _now as auto_sync_now

client_db = task05_api("task05_sync_schedule.sqlite3")


def _corpus(tmp_path, qid: str, subject: str = "05-判断推理"):
    """Write a one-question Markdown corpus and return its directory."""
    corpus = tmp_path / f"corpus-{qid}"
    paper_dir = corpus / subject
    paper_dir.mkdir(parents=True, exist_ok=True)
    template = """\
---
试卷: Task05 schedule sample
年份: 2025
模块: {subject}
题数: 1
---

## 第 1 题 <sub>qid {qid} · 逻辑判断</sub>

. qid-{qid} 下列说法正确？

- **A** 甲
- **B** 乙

**答案**：A

**官方解析**：测试解析。
"""
    (paper_dir / "sample.md").write_text(
        template.format(qid=qid, subject=subject), encoding="utf-8"
    )
    return corpus


def _question(db, qid: str, tmp_path):
    from app.services.importer import import_corpus

    import_corpus(_corpus(tmp_path, qid), db=db)
    return db.scalar(select(Question).where(Question.qid == qid))


def _payload(name="削弱论证"):
    return {
        "考点定位": name,
        "题目模型": "前提-结论型",
        "关键特征": "结论前有因此",
        "推理链": "识别结论并削弱论据。",
        "官方解法": "选 A。",
        "快速解法": "直接看因果倒置。",
        "易错点": "把背景当结论",
        "母题抽象": "论证削弱",
        "适用边界": "仅适用于论证类",
        "关联知识": "加强论证",
    }


def _review_task(db, question, payload: dict | None = None):
    version = db.scalar(
        select(QuestionVersion).where(QuestionVersion.question_id == question.id)
    )
    row = DistillTask(
        question_id=question.id,
        question_version_id=version.id if version else None,
        question_version_no=getattr(version, "version_no", 1),
        task_type="distill",
        source_id=question.qid,
        status="review_required",
        output_json=json.dumps(payload or _payload(), ensure_ascii=False),
        error_message="review_required: missing_answer",
        model_name="test-model",
        prompt_version_name="v1",
    )
    db.add(row)
    db.flush()
    return row


def test_repo_lineage_and_schedule_patch(client_db, tmp_path):
    client, db = client_db
    headers = admin_headers(db)

    upstream = client.post(
        "/api/v1/admin/repos",
        json={"name": "owner/upstream", "url": str(tmp_path / "upstream"), "branch": "main"},
        headers=headers,
    ).json()
    fork = client.post(
        "/api/v1/admin/repos",
        json={
            "name": "me/fork",
            "url": str(tmp_path / "fork"),
            "branch": "dev",
            "parent_repository_id": upstream["id"],
            "upstream_full_name": "owner/upstream",
            "auto_sync_enabled": True,
            "sync_interval_minutes": 30,
        },
        headers=headers,
    ).json()

    assert fork["parent_repository_id"] == upstream["id"]
    assert fork["upstream_full_name"] == "owner/upstream"
    assert fork["auto_sync_enabled"] is True
    assert fork["sync_interval_minutes"] == 30

    patched = client.patch(
        f"/api/v1/admin/repos/{fork['id']}",
        json={"branch": "release", "sync_interval_minutes": 15, "upstream_full_name": "owner/renamed"},
        headers=headers,
    )
    assert patched.status_code == 200
    body = patched.json()
    assert body["branch"] == "release"
    assert body["sync_interval_minutes"] == 15
    assert body["upstream_full_name"] == "owner/renamed"

    # A repository may not be its own parent, and a missing parent is rejected.
    self_parent = client.patch(
        f"/api/v1/admin/repos/{fork['id']}",
        json={"parent_repository_id": fork["id"]},
        headers=headers,
    )
    assert self_parent.status_code == 400
    missing_parent = client.patch(
        f"/api/v1/admin/repos/{fork['id']}",
        json={"parent_repository_id": 999999},
        headers=headers,
    )
    assert missing_parent.status_code == 400
    bad_interval = client.patch(
        f"/api/v1/admin/repos/{fork['id']}",
        json={"sync_interval_minutes": 0},
        headers=headers,
    )
    assert bad_interval.status_code == 400

    # Explicit null detaches the fork from its parent.
    detached = client.patch(
        f"/api/v1/admin/repos/{fork['id']}",
        json={"parent_repository_id": None},
        headers=headers,
    ).json()
    assert detached["parent_repository_id"] is None


def test_run_due_syncs_only_due_repositories(client_db, tmp_path):
    client, db = client_db
    headers = admin_headers(db)
    corpus = _corpus(tmp_path, "830001")

    repo = client.post(
        "/api/v1/admin/repos",
        json={
            "name": "sched/corpus",
            "url": str(corpus),
            "role": "staging",
            "source_dir": str(corpus),
        },
        headers=headers,
    ).json()

    # Scheduling is off by default: nothing is due.
    assert client.post("/api/v1/admin/sync/run-due", headers=headers).json()["checked"] == 0

    client.patch(
        f"/api/v1/admin/repos/{repo['id']}",
        json={"auto_sync_enabled": True, "sync_interval_minutes": 5},
        headers=headers,
    )
    # Registration just happened, so the first run is five minutes out.
    schedule = client.get("/api/v1/admin/sync/schedule", headers=headers).json()
    entry = next(item for item in schedule if item["repository_id"] == repo["id"])
    assert entry["auto_sync_enabled"] is True
    assert entry["next_due_at"] is not None
    assert entry["is_due"] is False

    # Backdate the last automatic attempt so the repository is due now.
    row = db.get(GithubRepository, repo["id"])
    row.last_auto_sync_at = auto_sync_now() - timedelta(minutes=10)
    db.commit()

    schedule = client.get("/api/v1/admin/sync/schedule", headers=headers).json()
    entry = next(item for item in schedule if item["repository_id"] == repo["id"])
    assert entry["is_due"] is True

    result = client.post("/api/v1/admin/sync/run-due", headers=headers).json()
    assert result["checked"] == 1
    assert result["synced"] == 1
    assert result["failed"] == 0
    assert result["results"][0]["status"] == "success"

    question = db.scalar(select(Question).where(Question.qid == "830001"))
    assert question is not None

    # The attempt time was recorded, so an immediate second tick is a no-op.
    assert client.post("/api/v1/admin/sync/run-due", headers=headers).json()["checked"] == 0


def test_run_due_keeps_going_when_one_repository_fails(client_db, tmp_path, monkeypatch):
    client, db = client_db
    headers = admin_headers(db)
    corpus = _corpus(tmp_path, "830002")
    repo = client.post(
        "/api/v1/admin/repos",
        json={
            "name": "sched/broken",
            "url": str(corpus),
            "role": "staging",
            "source_dir": str(corpus),
        },
        headers=headers,
    ).json()
    client.patch(
        f"/api/v1/admin/repos/{repo['id']}",
        json={"auto_sync_enabled": True, "sync_interval_minutes": 5},
        headers=headers,
    )
    row = db.get(GithubRepository, repo["id"])
    row.last_auto_sync_at = auto_sync_now() - timedelta(minutes=10)
    db.commit()

    from app.services import github_service

    def boom(*_args, **_kwargs):
        raise github_service.SyncError("remote unavailable")

    monkeypatch.setattr(github_service, "sync_repository", boom)
    result = client.post("/api/v1/admin/sync/run-due", headers=headers).json()
    assert result["checked"] == 1
    assert result["failed"] == 1
    assert "remote unavailable" in result["results"][0]["error"]
    # The failed attempt still records the attempt time (no hot loop).
    db.expire_all()
    assert db.get(GithubRepository, repo["id"]).last_auto_sync_at is not None


def test_review_required_task_approve_creates_card_version(client_db, tmp_path):
    client, db = client_db
    headers = admin_headers(db)
    question = _question(db, "840001", tmp_path)
    task = _review_task(db, question)
    db.commit()

    listed = client.get("/api/v1/admin/distill?status=review_required", headers=headers).json()
    assert any(item["task_id"] == task.id for item in listed)
    assert listed[0]["review_flags"] == []

    response = client.post(
        f"/api/v1/admin/distill/tasks/{task.id}/approve",
        json={"note": "人工核对：解析正确"},
        headers=headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "success"
    assert body["review_status"] == "approved"

    db.expire_all()
    refreshed = db.get(DistillTask, task.id)
    assert refreshed.status == "success"
    assert refreshed.review_status == "approved"
    assert refreshed.reviewed_by == "admin@example.com"
    assert json.loads(refreshed.output_json)["review_note"] == "人工核对：解析正确"

    versions = list(db.scalars(select(KnowledgeCardVersion)))
    assert versions, "approval must aggregate a knowledge card version"
    assert db.scalar(select(func.count()).select_from(KnowledgeCard)) >= 1

    # A task can only be reviewed once.
    again = client.post(
        f"/api/v1/admin/distill/tasks/{task.id}/approve", headers=headers
    )
    assert again.status_code == 400


def test_review_required_task_reject_never_aggregates(client_db, tmp_path):
    client, db = client_db
    headers = admin_headers(db)
    question = _question(db, "840002", tmp_path)
    task = _review_task(db, question)
    db.commit()

    response = client.post(
        f"/api/v1/admin/distill/tasks/{task.id}/reject",
        json={"note": "解析与官方答案矛盾"},
        headers=headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "failed"
    assert body["review_status"] == "rejected"

    db.expire_all()
    refreshed = db.get(DistillTask, task.id)
    assert refreshed.status == "failed"
    assert "review rejected" in (refreshed.error_message or "")
    assert (
        db.scalar(
            select(func.count())
            .select_from(QuestionKnowledge)
            .where(QuestionKnowledge.question_id == question.id)
        )
        == 0
    )


def test_impact_report_endpoint_returns_markdown(client_db, tmp_path):
    client, db = client_db
    headers = admin_headers(db)
    question = _question(db, "840003", tmp_path)
    task = _review_task(db, question)
    db.commit()
    client.post(f"/api/v1/admin/distill/tasks/{task.id}/approve", headers=headers)

    response = client.get(
        "/api/v1/admin/knowledge/impact", params={"qids": "840003"}, headers=headers
    )
    assert response.status_code == 200
    body = response.json()
    assert body["qids"] == ["840003"]
    assert body["rebuild_required"] is True
    assert body["card_ids"]
    assert "# 知识变更影响分析报告" in body["markdown"]
    assert "840003" in body["markdown"]

    empty = client.get("/api/v1/admin/knowledge/impact", headers=headers)
    assert empty.status_code == 400
