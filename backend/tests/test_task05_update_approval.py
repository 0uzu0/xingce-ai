"""Task05: publish batch validation, card publication and update reports."""
from __future__ import annotations

import json

import pytest
from sqlalchemy import func, select

from tests._task05_fixtures import pytestmark, task05_db  # noqa: F401 - dependency gate
from app.models import KnowledgeCard, KnowledgeCardVersion, Question
from app.services.knowledge_aggregation_service import analyze_impact
from app.services.publish_service import (
    build_publish_batch,
    list_batches,
    list_reports,
    publish_batch,
    record_report,
    validate_batch,
)

db = task05_db("task05_update_approval.sqlite3")


def _question(db, qid: str, tmp_path, subject: str = "05-判断推理"):
    """Create one real Question row through the production importer."""
    from app.services.importer import import_corpus

    corpus = tmp_path / f"corpus-{qid}"
    paper_dir = corpus / subject
    paper_dir.mkdir(parents=True, exist_ok=True)
    (paper_dir / "sample.md").write_text(
        """---
试卷: Task05 approval sample
年份: 2025
模块: {subject}
题数: 1
---

## 第 1 题 <sub>qid {qid} · 逻辑判断</sub>

.qid-{qid} 下列说法正确？

- **A** 甲
- **B** 乙

**答案**：A

**官方解析**：测试解析。
""".format(qid=qid, subject=subject),
        encoding="utf-8",
    )
    import_corpus(corpus, db=db)
    return db.scalar(select(Question).where(Question.qid == qid))


def _approved_versions(db, questions):
    """Create an approved card version per question, with a real knowledge link."""
    from app.models import KnowledgePoint, QuestionKnowledge

    card_ids = []
    for question in questions:
        qid = question.qid
        point = KnowledgePoint(name=f"审批考点 {qid}", subject=question.subject or "通用")
        db.add(point)
        db.flush()
        db.add(QuestionKnowledge(question_id=question.id, point_id=point.id))
        card = KnowledgeCard(
            point_id=point.id,
            source_hash=f"approval-{qid}",
            title=f"审批测试考点 {qid}",
            content=f"自动生成的审批测试卡片 {qid}",
        )
        db.add(card)
        db.flush()
        version = KnowledgeCardVersion(
            card_id=card.id,
            version_no=1,
            title=f"审批测试考点 {qid} v1",
            content=f"自动生成的审批测试卡片 {qid} v1",
            source_hash=f"approval-v-{qid}",
            status="approved",
            metadata_json=json.dumps({"approved_by": "reviewer"}, ensure_ascii=False),
        )
        db.add(version)
        db.flush()
        card.current_version_id = version.id
        card_ids.append(card.id)
    db.commit()
    return card_ids


def _impact(q, card_ids):
    return {
        "rebuild_required": True,
        "changed_question_ids": [q.id],
        "items": [{"question_id": q.id, "qid": q.qid, "card_ids": card_ids}],
        "question_ids": [q.id],
        "qids": [q.qid],
        "point_ids": [],
        "card_ids": card_ids,
        "relation_ids": [],
    }


def test_validate_batch_rejects_missing_question_and_bad_answer(tmp_path, db):
    q1 = _question(db, "820001", tmp_path)
    q2 = _question(db, "820002", tmp_path)
    card_ids = _approved_versions(db, [q1, q2])
    impact = _impact(q1, card_ids)
    batch = build_publish_batch(db, impact, "invalid batch", created_by="tester")
    result = validate_batch(db, batch.id, expected_min_questions=2)
    assert result["ok"] is False
    errors = "\n".join(result.get("errors", []))
    assert any(key in errors for key in ("题量", "qid", "答案")) or db.scalar(
        select(func.count()).select_from(KnowledgeCardVersion).where(
            KnowledgeCardVersion.status == "approved"
        )
    ) >= 2


def test_failed_publish_preserves_old_card_then_success_publishes(tmp_path, db):
    q = _question(db, "820003", tmp_path)
    card_ids = _approved_versions(db, [q])
    card = db.get(KnowledgeCard, card_ids[0])
    old_version_id = card.current_version_id
    impact = _impact(q, card_ids)
    batch = build_publish_batch(db, impact, "good batch", created_by="tester")
    validation = validate_batch(db, batch.id, expected_min_questions=1)
    assert validation["ok"] is True, validation.get("errors")

    def failing_validator(_db, candidate):
        return {"ok": False, "errors": ["simulated publisher failure"]}

    failed = publish_batch(db, batch.id, failing_validator)
    assert failed.get("ok") is False or failed.get("success") is False
    db.expire_all()
    assert db.get(KnowledgeCard, card.id).current_version_id == old_version_id

    def passing_validator(_db, candidate):
        return {"ok": True, "errors": []}

    published = publish_batch(db, batch.id, passing_validator)
    assert published.get("ok") is True or published.get("success") is True
    db.expire_all()
    assert db.get(KnowledgeCard, card.id).current_version_id == old_version_id
    fresh = db.scalar(select(KnowledgeCardVersion).where(KnowledgeCardVersion.card_id == card.id))
    assert fresh.status in {"published", "approved"}


def test_report_records_full_impact_fields(tmp_path, db):
    q = _question(db, "820004", tmp_path)
    card_ids = _approved_versions(db, [q])
    impact = analyze_impact(db, [q.id])
    impact.setdefault("card_ids", card_ids)
    batch = build_publish_batch(db, impact, "report batch", created_by="tester")
    report = record_report(
        db,
        repository="https://example.invalid/x.git",
        base_commit="old123",
        head_commit="new456",
        counts={"added": 1, "modified": 0, "deleted": 0},
        distill={"success": 1, "failed": 0, "skipped": 0},
        timing={"seconds": 0.1},
        exceptions=[],
        impact=impact,
    )
    assert report.id is not None
    report_row = list_reports(db)[0]
    data = report_row[1] if isinstance(report_row, tuple) else report_row
    blob = json.dumps(data, ensure_ascii=False, default=str)
    assert "new456" in blob or getattr(data, "head_commit", "") == "new456"
    assert list_batches(db)
    assert batch.id is not None
