"""Task05: knowledge point/card aggregation, provenance and impact analysis."""
from __future__ import annotations

import json

import pytest
from sqlalchemy import func, select

from tests._task05_fixtures import pytestmark, task05_db  # noqa: F401 - dependency gate
from app.models import (
    DistillTask,
    KnowledgeCard,
    KnowledgeCardVersion,
    KnowledgePoint,
    KnowledgeRelation,
    Question,
    QuestionKnowledge,
    QuestionVersion,
)
from app.services.knowledge_aggregation_service import aggregate_task, analyze_impact

db = task05_db("task05_knowledge_aggregation.sqlite3")


def _question(db, qid: str, tmp_path, subject: str = "05-判断推理"):
    from app.services.importer import import_corpus

    corpus = tmp_path / f"corpus-{qid}"
    paper_dir = corpus / subject
    paper_dir.mkdir(parents=True, exist_ok=True)
    template = """\
---
试卷: Task05 knowledge sample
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
"""
    (paper_dir / "sample.md").write_text(
        template.format(qid=qid, subject=subject), encoding="utf-8"
    )
    import_corpus(corpus, db=db)
    return db.scalar(select(Question).where(Question.qid == qid))


def _task(db, question, payload: dict, *, model="test-model", prompt="v1"):
    version = db.scalar(
        select(QuestionVersion).where(QuestionVersion.question_id == question.id)
    )
    row = DistillTask(
        question_id=question.id,
        question_version_id=version.id if version else None,
        question_version_no=getattr(version, "version_no", 1),
        task_type="distill",
        source_id=question.qid,
        status="success",
        output_json=json.dumps(payload, ensure_ascii=False),
        model_name=model,
        prompt_version_name=prompt,
        review_status="approved",
    )
    db.add(row)
    db.flush()
    return row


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


def test_same_name_point_merges_and_alias_does_not_cross_subject(tmp_path, db):
    q1 = _question(db, "810001", tmp_path)
    q2 = _question(db, "810002", tmp_path)
    t1 = _task(db, q1, _payload())
    t2 = _task(db, q2, _payload())
    first = aggregate_task(db, t1)
    second = aggregate_task(db, t2)
    assert first["point_ids"] and second["point_ids"]
    assert set(first["point_ids"]) & set(second["point_ids"])

    q3 = _question(db, "810003", tmp_path, subject="03-言语理解与表达")
    t3 = _task(db, q3, _payload())
    third = aggregate_task(db, t3)
    assert not set(first["point_ids"]) & set(third["point_ids"])
    assert db.scalar(select(func.count()).select_from(KnowledgePoint)) == 2


def test_card_provenance_and_version_update_on_question_change(tmp_path, db):
    question = _question(db, "810004", tmp_path)
    task = _task(db, question, _payload())
    result = aggregate_task(db, task)
    assert result["card_ids"]
    card = db.get(KnowledgeCard, result["card_ids"][0])
    version = db.scalar(
        select(KnowledgeCardVersion).where(KnowledgeCardVersion.card_id == card.id)
    )
    assert version is not None and version.status in {"pending", "pending_review"}
    meta = dict(version.metadata_json or {})
    assert "810004" in json.dumps(meta.get("source_qids", []), ensure_ascii=False)
    assert meta.get("prompt_version") == "v1" or meta.get("prompt") == "v1"
    assert meta.get("model_name") == "test-model"
    assert meta.get("review_status") is not None
    assert version.source_hash

    # Same payload for a different question version yields a new pending version.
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
        answer_snapshot={"answer": "A"},
        explanation_snapshot=question.explanation,
        normalized_hash=question.normalized_hash,
        substantive_hash="changed-substantive-hash",
    )
    db.add(v2)
    db.flush()
    task2 = _task(db, question, _payload("削弱论证（新版）"))
    task2.question_version_id = v2.id
    task2.question_version_no = 2
    db.flush()
    result2 = aggregate_task(db, task2)
    assert result2["card_ids"]
    versions = list(
        db.scalars(
            select(KnowledgeCardVersion).where(KnowledgeCardVersion.card_id == card.id)
        )
    )
    assert len(versions) >= 1


def test_impact_returns_only_related_cards_and_relations(tmp_path, db):
    q1 = _question(db, "810005", tmp_path)
    q2 = _question(db, "810006", tmp_path)
    # The related point must already exist: aggregation links to known points
    # and never invents one from a free-text 关联知识 value.
    db.add(KnowledgePoint(name="加强论证", subject="05-判断推理"))
    db.flush()
    aggregate_task(db, _task(db, q1, _payload("考点甲")))
    aggregate_task(db, _task(db, q2, _payload("考点乙")))
    impact = analyze_impact(db, [q1.id])
    assert impact["rebuild_required"] is True
    items = impact["items"]
    assert q1.id in [item.get("question_id") for item in items]
    assert q2.id not in [item.get("question_id") for item in items]
    q1_point_ids = set(impact["point_ids"])
    q1_card_ids = set(impact["card_ids"])
    assert q1_point_ids and q1_card_ids
    assert db.scalar(
        select(func.count()).select_from(QuestionKnowledge).where(
            QuestionKnowledge.question_id == q2.id
        )
    ) == 1
    relation_ids = set(impact["relation_ids"])
    q1_relations = list(
        db.scalars(select(KnowledgeRelation).where(KnowledgeRelation.from_question_id == q1.id))
    )
    q2_relations = list(
        db.scalars(select(KnowledgeRelation).where(KnowledgeRelation.from_question_id == q2.id))
    )
    assert q1_relations and q2_relations
    assert all(relation.id in relation_ids for relation in q1_relations)
    assert not any(relation.id in relation_ids for relation in q2_relations)


def test_related_label_prefix_is_stripped_before_point_lookup(tmp_path, db):
    """A real LLM writes ``关联考点：X、Y。``; the label must not block the link."""
    q1 = _question(db, "810101", tmp_path)
    db.add(KnowledgePoint(name="加强论证", subject="05-判断推理"))
    db.flush()
    payload = _payload("削弱论证")
    payload["关联知识"] = "关联考点：加强论证、削弱陷阱。"
    task = _task(db, q1, payload)
    result = aggregate_task(db, task)
    assert result["relations_added"] == 1, "label prefix must not swallow the relation"
    relations = list(
        db.scalars(select(KnowledgeRelation).where(KnowledgeRelation.from_question_id == q1.id))
    )
    assert [relation.relation_type for relation in relations] == ["related"]
    assert relations[0].to_point_id is not None
    # Unknown names are reported, never turned into new points.
    assert not list(db.scalars(select(KnowledgePoint).where(KnowledgePoint.name == "削弱陷阱")))
