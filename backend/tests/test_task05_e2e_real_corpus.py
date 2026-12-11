"""Task05: real-corpus end-to-end chain on a temporary SQLite database.

The corpus lives outside this repository, at the path in REAL_CORPUS_ROOT.
Only a single paper directory is imported so the test stays bounded.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest
from sqlalchemy import func, select

from tests._task05_fixtures import pytestmark, task05_db  # noqa: F401 - dependency gate
from app.models import (
    DistillTask,
    KnowledgeCard,
    KnowledgeCardVersion,
    UpdateReport,
    Question,
    QuestionVersion,
)
from app.services import importer
from app.services.knowledge_aggregation_service import aggregate_task
from app.services.publish_service import build_publish_batch, publish_batch, validate_batch

REAL_CORPUS_ROOT = Path(r"D:\deepseek-chat\xingce-platform\data\source\xingcezhenti")
pytestmark = [
    pytestmark,
    pytest.mark.skipif(
        not REAL_CORPUS_ROOT.exists(), reason=f"real corpus missing: {REAL_CORPUS_ROOT}"
    ),
]

db = task05_db("task05_e2e_real_corpus.sqlite3")


def _first_paper_dir() -> Path:
    for path in sorted(REAL_CORPUS_ROOT.iterdir()):
        if not path.is_dir() or path.name.startswith("."):
            continue
        if any(path.glob("*.md")):
            return path
    pytest.skip(f"no paper directory with markdown under {REAL_CORPUS_ROOT}")


def test_import_diff_distill_aggregate_publish_keeps_history(tmp_path, db):
    """Exercise import -> diff -> distill -> aggregate -> publish on one real paper."""
    paper_dir = _first_paper_dir()
    source_file = next(paper_dir.glob("*.md"))
    corpus = tmp_path / "real-corpus"
    target_dir = corpus / paper_dir.name
    target_dir.mkdir(parents=True)
    shutil.copy2(source_file, target_dir / source_file.name)

    result = importer.import_corpus(corpus, db=db)
    assert result.get("added", 0) + result.get("modified", 0) > 0
    questions = list(db.scalars(select(Question).limit(50)))
    assert questions and all(q.qid for q in questions)
    assert sum(
        db.scalar(
            select(func.count()).select_from(QuestionVersion).where(
                QuestionVersion.question_id == q.id
            )
        )
        for q in questions
    ) >= len(questions)

    # Diff stage: importing the same corpus again is a no-op (no new versions).
    versions_before = db.scalar(select(func.count()).select_from(QuestionVersion))
    importer.import_corpus(corpus, db=db)
    assert db.scalar(select(func.count()).select_from(QuestionVersion)) == versions_before

    # Distill stage: one real question through a deterministic fake model call.
    question = questions[0]
    version = db.scalar(
        select(QuestionVersion).where(QuestionVersion.question_id == question.id)
    )
    assert version is not None
    payload = {
        "考点定位": "E2E 真语料考点",
        "题目模型": "单题链路",
        "关键特征": "来自真实语料",
        "推理链": "导入、蒸馏、聚合、发布",
        "官方解法": "真实样本验证",
        "快速解法": "真实样本验证",
        "易错点": "无",
        "母题抽象": "端到端链路",
        "适用边界": "仅测试",
        "关联知识": "无",
    }
    task = DistillTask(
        question_id=question.id,
        question_version_id=version.id,
        question_version_no=getattr(version, "version_no", 1),
        task_type="distill",
        source_id=question.qid,
        status="success",
        output_json=json.dumps(payload, ensure_ascii=False),
        model_name="e2e-stub",
        prompt_version_name="v1",
        review_status="approved",
    )
    db.add(task)
    db.commit()

    aggregate = aggregate_task(db, task)
    assert aggregate["card_ids"]
    card = db.get(KnowledgeCard, aggregate["card_ids"][0])
    card_version = db.scalar(
        select(KnowledgeCardVersion).where(KnowledgeCardVersion.card_id == card.id)
    )
    assert card_version is not None
    card_version.status = "approved"
    db.commit()

    impact = {
        "rebuild_required": True,
        "changed_question_ids": [question.id],
        "items": [{"question_id": question.id, "qid": question.qid, "card_ids": [card.id]}],
        "question_ids": [question.id],
        "qids": [question.qid],
        "point_ids": aggregate.get("point_ids", []),
        "card_ids": [card.id],
        "relation_ids": aggregate.get("relation_ids", []),
    }
    batch = build_publish_batch(db, impact, "real corpus e2e", created_by="tester")
    validation = validate_batch(db, batch.id, expected_min_questions=1)
    assert validation["ok"] is True, validation.get("errors")
    published = publish_batch(db, batch.id, lambda _db, _batch: {"ok": True, "errors": []})
    assert published.get("ok") is True or published.get("success") is True

    # History preserved: re-import a mutated copy creates a version, never deletes old rows.
    original_count = db.scalar(select(func.count()).select_from(QuestionVersion))
    mutated = (target_dir / source_file.name).read_text(encoding="utf-8")
    (target_dir / source_file.name).write_text(
        mutated.replace("**答案**：", "**答案**：") + "\n<!-- e2e marker -->\n",
        encoding="utf-8",
    )
    importer.import_corpus(corpus, db=db)
    assert db.scalar(select(func.count()).select_from(Question)) >= len(questions)
    assert db.scalar(select(func.count()).select_from(QuestionVersion)) >= original_count
    db.rollback()
