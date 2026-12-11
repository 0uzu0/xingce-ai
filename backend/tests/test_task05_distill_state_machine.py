"""Task05: distillation worker state machine, retry, pause/resume/cancel, resume."""
from __future__ import annotations

import pytest
from sqlalchemy import func, select

from tests._task05_fixtures import pytestmark, task05_db  # noqa: F401 - dependency gate
from app.models import DistillTask, Question, QuestionVersion
from app.services import distill_service, distill_worker

db = task05_db("task05_distill_state.sqlite3")

QUESTION = """\
---
试卷: Task05 distill sample
年份: 2025
模块: 05-判断推理
题数: 1
---

## 第 1 题 <sub>qid 710001 · 判断推理</sub>

下列说法正确？

- **A** 甲
- **B** 乙

**答案**：A

**官方解析**：测试解析。
"""


def _seed_question(db, tmp_path):
    from app.services.importer import import_corpus

    corpus = tmp_path / "corpus"
    paper_dir = corpus / "05-判断推理"
    paper_dir.mkdir(parents=True, exist_ok=True)
    (paper_dir / "sample.md").write_text(QUESTION, encoding="utf-8")
    import_corpus(corpus, db=db)
    question = db.scalar(select(Question).where(Question.qid == "710001"))
    assert question is not None
    return question


TEN_SECTIONS = {
    "考点定位": "样本考点",
    "题目模型": "识别题",
    "关键特征": "题干给出两个陈述",
    "推理链": "按题干判断",
    "官方解法": "逐项排除",
    "快速解法": "直接代入",
    "易错点": "忽略否定词",
    "母题抽象": "真假推理",
    "适用边界": "只适用于单句判断",
    "关联知识": "命题逻辑",
}


def _fake_client(payload=None):
    def client(spec):
        return payload if payload is not None else dict(TEN_SECTIONS)
    return client


def test_enqueue_dedupes_pending_and_retry_count(tmp_path, db):
    question = _seed_question(db, tmp_path)
    version = db.scalar(select(QuestionVersion).where(QuestionVersion.question_id == question.id))
    first = distill_service.enqueue(db, question.id, 0, None, version.id)
    second = distill_service.enqueue(db, question.id, 0, None, version.id)
    assert first.id == second.id
    assert db.scalar(select(func.count()).select_from(DistillTask)) == 1
    assert first.status == "pending" and first.retry_count == 0

    distill_worker.retry_task(db, first.id)
    db.refresh(first)
    assert first.status == "pending" and first.retry_count == 0


def test_run_pending_success_then_failed_and_retry(db, tmp_path, monkeypatch):
    question = _seed_question(db, tmp_path)
    task = distill_service.enqueue(db, question.id)
    db.commit()

    def failing(spec):
        raise RuntimeError("boom")

    result = distill_worker.run_pending(db, limit=1, model_client=failing, allow_local=True)
    assert result["failed"] >= 1
    db.refresh(task)
    assert task.status == "failed" and task.retry_count == 1 and task.error_message

    task.status = "pending"
    db.commit()
    result2 = distill_worker.run_pending(db, limit=1, model_client=_fake_client(), allow_local=True)
    assert result2["processed"] >= 1
    db.refresh(task)
    assert task.status == "success" and task.output_json and task.completed_at


def test_pause_resume_cancel_and_reprocess_by_qid(db, tmp_path):
    question = _seed_question(db, tmp_path)
    task = distill_service.enqueue(db, question.id)
    db.commit()

    distill_worker.pause_task(db, task.id)
    db.refresh(task)
    assert task.status == "paused"
    distill_worker.resume_task(db, task.id)
    db.refresh(task)
    assert task.status == "pending"
    distill_worker.cancel_task(db, task.id)
    db.refresh(task)
    assert task.status == "cancelled"

    items = distill_worker.reprocess_by_qid(db, question.qid)
    assert items and items[0]["status"] == "pending"
    assert db.scalar(select(func.count()).select_from(DistillTask)) == 2


def test_recover_interrupted_requeues_running_and_due_failed(db, tmp_path):
    question = _seed_question(db, tmp_path)
    running = distill_service.enqueue(db, question.id)
    running.status = "running"
    running.locked_by = "worker-dead"
    import json

    v2 = QuestionVersion(
        question_id=question.id,
        version_no=2,
        content_json=json.dumps(
            {
                "qid": question.qid,
                "stem": question.stem,
                "options": {"A": "甲", "B": "乙"},
                "answer": question.answer,
                "explanation": question.explanation,
            },
            ensure_ascii=False,
        ),
        answer_snapshot={"answer": question.answer},
        explanation_snapshot=question.explanation,
        normalized_hash=question.normalized_hash,
    )
    db.add(v2)
    db.flush()
    failed = distill_service.enqueue(db, question.id, prompt="retry", question_version_id=v2.id)
    assert failed.id != running.id
    failed.status = "failed"
    failed.retry_count = 1
    db.commit()
    ids = [running.id, failed.id]

    result = distill_worker.recover_interrupted(db)
    assert result["requeued"] >= 1  # failed task requeued from crash recovery
    rows = {task.id: task for task in db.scalars(select(DistillTask).where(DistillTask.id.in_(ids)))}
    recovered = [row for row in rows.values() if row.status == "pending"]
    assert len(recovered) >= 2  # running (locked) and failed both requeued
    assert all(row.locked_by is None for row in recovered)
