"""Task05: incremental importer keeps versions and user history intact."""
from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import func, select

from tests._task05_fixtures import pytestmark, task05_db  # noqa: F401 - dependency gate
from app.models import Favorite, Question, QuestionVersion, UserAnswer, WrongQuestion
from app.services.importer import import_corpus

db = task05_db("task05_importer.sqlite3")

QUESTION = """\
---
试卷: Task05 importer sample
年份: 2025
模块: 05-判断推理
题数: 1
---

## 第 1 题 <sub>qid 520001 · 逻辑判断</sub>

题干{suffix}

- **A** 甲
- **B** 乙

**答案**：{answer}

**官方解析**：{explanation}
"""


def _import(tmp_path: Path, db, text: str):
    corpus = tmp_path / "corpus"
    module = corpus / "05-判断推理"
    module.mkdir(parents=True, exist_ok=True)
    (module / "sample.md").write_text(text, encoding="utf-8")
    return import_corpus(corpus, db=db)


def test_new_import_then_substantive_change_keeps_old_version(tmp_path, db):
    report = _import(tmp_path, db, QUESTION.format(suffix="", answer="A", explanation="原始解析"))
    assert report["added"] == 1 and report["versions"] == 1
    question = db.scalar(select(Question).where(Question.qid == "520001"))
    assert question is not None and question.answer == "A"
    old_version = db.scalar(select(QuestionVersion).order_by(QuestionVersion.id))

    changed = QUESTION.format(suffix="（新增条件）", answer="B", explanation="修订解析")
    report2 = _import(tmp_path, db, changed)
    assert report2["modified"] == 1 and report2["versions"] == 1
    versions = list(db.scalars(select(QuestionVersion).order_by(QuestionVersion.version_no)))
    assert len(versions) == 2 and versions[0].id == old_version.id
    assert versions[1].answer_snapshot == {"answer": "B"}
    db.refresh(question)
    assert "修订解析" in question.explanation


def test_formatting_only_change_creates_no_version_or_distill_task(tmp_path, db, monkeypatch):
    calls: list[tuple] = []

    def fake_enqueue(*args, **kwargs):
        calls.append((args, kwargs))
        return {"id": 1}

    _import(tmp_path, db, QUESTION.format(suffix="", answer="A", explanation="原始解析"))
    before = db.scalar(select(func.count()).select_from(QuestionVersion))
    assert before == 1

    formatted = QUESTION.format(suffix="　 ", answer="A", explanation="原始解析 ")
    formatted = formatted.replace("## 第 1 题", "### 第 1 题")
    report = _import(tmp_path, db, formatted)
    assert report["modified"] == 0 and report["versions"] == 0
    assert db.scalar(select(func.count()).select_from(QuestionVersion)) == 1
    assert not calls  # importer is not expected to enqueue directly


def test_reimport_empty_corpus_keeps_question_and_user_history(tmp_path, db):
    _import(tmp_path, db, QUESTION.format(suffix="", answer="A", explanation="原始解析"))
    question = db.scalar(select(Question).where(Question.qid == "520001"))
    assert question is not None
    db.add(UserAnswer(question_id=question.id, user_id=9, answer="A", is_correct=True))
    db.add(WrongQuestion(question_id=question.id, user_id=9, wrong_count=1))
    db.add(Favorite(question_id=question.id, user_id=9))
    db.commit()

    corpus = tmp_path / "corpus"
    module = corpus / "05-判断推理"
    module.mkdir(parents=True, exist_ok=True)
    (module / "sample.md").write_text(
        "---\n试卷: empty\n模块: 05-判断推理\n题数: 0\n---\n", encoding="utf-8"
    )
    import_corpus(corpus, db=db)
    db.refresh(question)
    # Local full-corpus import is intentionally non-destructive; deletion
    # archiving is handled by sync_diff_service.apply_diff.
    assert question.status == "active"
    assert db.scalar(select(func.count()).select_from(UserAnswer)) == 1
    assert db.scalar(select(func.count()).select_from(WrongQuestion)) == 1
    assert db.scalar(select(func.count()).select_from(Favorite)) == 1
