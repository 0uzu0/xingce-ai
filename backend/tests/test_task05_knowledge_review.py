"""Task05 P1: 十段蒸馏校验、review_required 语义与知识卡待审核队列/审核端点。"""
from __future__ import annotations

import json
import threading
import time

import pytest
from sqlalchemy import select

from tests._task05_fixtures import (  # noqa: F401 - dependency gate
    admin_headers,
    pytestmark,
    task05_api,
    task05_db,
)
from app.models import DistillTask, KnowledgeCard, KnowledgeCardVersion, KnowledgePoint, Question, QuestionVersion
from app.services import distill_service, distill_worker
from app.services.knowledge_aggregation_service import (
    aggregate_task,
    evaluate_distillation,
    standard_point_code,
)

db = task05_db("task05_knowledge_review.sqlite3")
api = task05_api("task05_knowledge_review_api.sqlite3")

TEN_SECTIONS = {
    "考点定位": "削弱论证",
    "题目模型": "削弱型",
    "关键特征": "论据与结论之间存在跳跃",
    "推理链": "先找结论再找论据",
    "官方解法": "指出另有他因",
    "快速解法": "直接看选项是否切断联系",
    "易错点": "误选加强项",
    "母题抽象": "论证削弱母题",
    "适用边界": "只适用于单一论证",
    "关联知识": "因果倒置",
}

QUESTION_TEMPLATE = """\
---
试卷: Task05 review sample
年份: 2025
模块: {subject}
题数: 1
---

## 第 1 题 <sub>qid {qid} · 逻辑判断</sub>

下列说法正确？

- **A** 甲
- **B** 乙

**答案**：A

**官方解析**：测试解析。
"""


def _question(session, qid: str, tmp_path, subject: str = "05-判断推理"):
    """Import one throw-away corpus file and return the persisted question."""
    from app.services.importer import import_corpus

    corpus = tmp_path / f"corpus-{qid}"
    paper_dir = corpus / subject
    paper_dir.mkdir(parents=True, exist_ok=True)
    (paper_dir / "sample.md").write_text(
        QUESTION_TEMPLATE.format(qid=qid, subject=subject), encoding="utf-8"
    )
    import_corpus(corpus, db=session)
    question = session.scalar(select(Question).where(Question.qid == qid))
    assert question is not None
    return question


def _task(session, question, payload, *, status="success"):
    """Persist a finished distill task carrying ``payload``."""
    version = session.scalar(
        select(QuestionVersion).where(QuestionVersion.question_id == question.id)
    )
    row = DistillTask(
        question_id=question.id,
        question_version_id=version.id if version else None,
        question_version_no=getattr(version, "version_no", 1),
        task_type="distill",
        source_id=question.qid,
        status=status,
        output_json=json.dumps(payload, ensure_ascii=False),
        model_name="test-model",
        prompt_version_name="v1",
    )
    session.add(row)
    session.flush()
    return row


# --------------------------------------------------------------------------- #
# 1. 十段校验：空 / 缺段 / 完整 / 不确定标记
# --------------------------------------------------------------------------- #
def test_evaluate_empty_dict_requires_review():
    verdict = evaluate_distillation({})
    assert verdict["ok"] is False
    assert len(verdict["missing_sections"]) == 10
    assert verdict["reasons"]


def test_evaluate_missing_section_and_complete_document():
    incomplete = dict(TEN_SECTIONS)
    incomplete.pop("易错点")
    partial = evaluate_distillation(incomplete)
    assert partial["ok"] is False
    assert partial["missing_sections"] == ["易错点"]
    assert partial["section_count"] == 9

    complete = evaluate_distillation(dict(TEN_SECTIONS))
    assert complete["ok"] is True
    assert complete["missing_sections"] == []
    assert complete["flags"] == []


def test_evaluate_payload_uncertainty_flags_require_review():
    flagged = {**TEN_SECTIONS, "review_flags": ["needs_review: 图片缺失"]}
    verdict = evaluate_distillation(flagged)
    assert verdict["ok"] is False
    assert verdict["flags"]
    assert any("needs_review" in flag for flag in verdict["flags"])

    marker = {**TEN_SECTIONS, "官方解法": "解析疑似有误，待人工确认"}
    assert evaluate_distillation(marker)["ok"] is False

    blank = {**TEN_SECTIONS, "uncertainty": ""}  # 空标记不算标记
    assert evaluate_distillation(blank)["ok"] is True


def test_worker_marks_incomplete_or_flagging_payload_review_required(db, tmp_path):
    question = _question(db, "720101", tmp_path)

    def empty_client(spec):
        return {}

    distill_service.enqueue(db, question.id)
    db.commit()
    result = distill_worker.run_pending(db, limit=1, model_client=empty_client, allow_local=True)
    assert result["review_required"] >= 1
    task = db.scalar(select(DistillTask).where(DistillTask.question_id == question.id))
    assert task.status == "review_required"
    assert task.error_message and task.error_message.startswith("review_required:")
    stored = json.loads(task.output_json)
    assert stored.get("review_flags") == []  # 聚合层写回的标记字段
    assert "考点定位" not in stored

    def flagged_client(spec):
        return {**TEN_SECTIONS, "review_flags": ["needs_review"]}

    distill_worker.reprocess_by_qid(db, question.qid)
    db.commit()
    result = distill_worker.run_pending(db, limit=1, model_client=flagged_client, allow_local=True)
    assert result["review_required"] >= 1
    flagged = db.scalars(
        select(DistillTask)
        .where(DistillTask.question_id == question.id)
        .order_by(DistillTask.id.desc())
    ).first()
    assert flagged.status == "review_required"
    metadata = json.loads(flagged.output_json)
    assert metadata["review_flags"] == ["needs_review"]


def test_worker_complete_payload_succeeds_and_commits_output(db, tmp_path):
    question = _question(db, "720102", tmp_path)

    def client(spec):
        return dict(TEN_SECTIONS)

    distill_service.enqueue(db, question.id)
    db.commit()
    result = distill_worker.run_pending(db, limit=1, model_client=client, allow_local=True)
    assert result["success"] >= 1
    task = db.scalar(select(DistillTask).where(DistillTask.question_id == question.id))
    assert task.status == "success"
    assert json.loads(task.output_json)["考点定位"] == "削弱论证"
    assert task.completed_at is not None
    card_version = db.scalar(select(KnowledgeCardVersion).join(KnowledgeCard))
    assert card_version is not None and card_version.status == "pending_review"


def test_missing_answer_question_is_flagged(db, tmp_path):
    question = _question(db, "720103", tmp_path)
    question.answer = ""
    db.flush()
    verdict = evaluate_distillation(dict(TEN_SECTIONS), question=question)
    assert verdict["ok"] is False
    assert any("missing_answer" in flag for flag in verdict["flags"])


# --------------------------------------------------------------------------- #
# 2. concurrency 形参真正生效
# --------------------------------------------------------------------------- #
def test_run_pending_concurrency_uses_parallel_mode(db, tmp_path):
    seed = _question(db, "720201", tmp_path)
    for qid in ("720202", "720203"):
        _question(db, qid, tmp_path / f"k{qid}")
    questions = list(
        db.scalars(
            select(Question).where(Question.qid.in_(["720201", "720202", "720203"]))
        )
    )
    assert len(questions) == 3
    for question in questions:
        distill_service.enqueue(db, question.id)
    db.commit()

    threads: list[str] = []

    def slow_client(spec):
        threads.append(threading.current_thread().name)
        time.sleep(0.05)
        return dict(TEN_SECTIONS)

    result = distill_worker.run_pending(
        db, limit=3, concurrency=3, model_client=slow_client, allow_local=True
    )
    assert result["concurrency"] == 3
    assert result["mode"] == "parallel"
    assert result["success"] == 3
    assert len(threads) == 3
    # 串行执行时所有调用落在同一线程；并行时互不相同。
    assert len(set(threads)) > 1
    assert seed is not None


# --------------------------------------------------------------------------- #
# 3. 标准考点编码
# --------------------------------------------------------------------------- #
def test_standard_point_code_is_stable_and_uses_subject_prefix(db, tmp_path):
    question = _question(db, "720301", tmp_path, subject="01-数量关系")
    task = _task(db, question, dict(TEN_SECTIONS))
    aggregate_task(db, task)
    point = db.scalar(select(KnowledgePoint))
    assert point is not None
    first = standard_point_code(db, subject="01-数量关系", point=point)
    second = standard_point_code(db, subject="01-数量关系", point=point)
    assert first == second
    assert first.endswith(f".KP{point.id:03d}")
    assert "数量关系" in first and "." in first
    card = db.scalar(select(KnowledgeCard))
    assert card is not None
    assert card.standard_point_id == first
    assert card.standard_point_id != point.name


# --------------------------------------------------------------------------- #
# 4. 待审核队列 + 审核端点（前端契约）
# --------------------------------------------------------------------------- #
PENDING_KEYS = {
    "version_id",
    "card_id",
    "point_name",
    "card_title",
    "version_no",
    "status",
    "source_qid",
    "model",
    "prompt_version",
    "created_at",
    "content_preview",
}


def test_pending_endpoint_lists_review_queue(api, tmp_path):
    client, session = api
    headers = admin_headers(session)
    question = _question(session, "720401", tmp_path)
    aggregate_task(session, _task(session, question, dict(TEN_SECTIONS)))

    response = client.get("/api/v1/admin/knowledge/pending?limit=50&status=pending_review", headers=headers)
    assert response.status_code == 200, response.text
    items = response.json()
    assert isinstance(items, list) and items
    element = items[0]
    assert PENDING_KEYS.issubset(element.keys())
    assert element["status"] == "pending_review"
    assert element["source_qid"] == "720401"
    assert element["model"] == "test-model"
    assert len(element["content_preview"]) <= 120


def test_review_endpoint_approve_and_reject(api, tmp_path):
    client, session = api
    headers = admin_headers(session)
    first = _question(session, "720402", tmp_path)
    aggregate_task(session, _task(session, first, dict(TEN_SECTIONS)))
    version = session.scalar(select(KnowledgeCardVersion))
    assert version is not None

    approved = client.post(
        f"/api/v1/admin/knowledge/{version.id}/review",
        json={"action": "approve", "note": None},
        headers=headers,
    )
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["version_id"] == version.id
    assert body["status"] == "approved"
    assert body["reviewed_by"] == "admin@example.com"
    assert "content_preview" in body

    rejected = client.post(
        f"/api/v1/admin/knowledge/{version.id}/review",
        json={"action": "reject", "note": "解析有误"},
        headers=headers,
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"

    pending = client.get(
        "/api/v1/admin/knowledge/pending?limit=10&status=pending_review", headers=headers
    )
    assert pending.status_code == 200
    assert pending.json() == []


def test_review_endpoint_rejects_invalid_action_and_missing_version(api):
    client, session = api
    headers = admin_headers(session)
    invalid = client.post(
        "/api/v1/admin/knowledge/1/review", json={"action": "maybe", "note": None}, headers=headers
    )
    assert invalid.status_code == 400, invalid.text
    missing = client.post(
        "/api/v1/admin/knowledge/9999/review", json={"action": "approve"}, headers=headers
    )
    assert missing.status_code == 404, missing.text


def test_pending_requires_admin(api):
    client, session = api
    response = client.get("/api/v1/admin/knowledge/pending")
    assert response.status_code == 401, response.text
