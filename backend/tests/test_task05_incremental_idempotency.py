"""Task05: incremental sync is idempotent when one qid appears in several papers.

Regression coverage for three defects found while syncing the real corpus:

* a qid reused across papers (A/B 卷) must parse to the same hashes, otherwise
  every occurrence looks like a content change;
* importing the same corpus twice must not create new versions, and duplicate
  occurrences must not collide on ``question_versions.version_no``;
* shared-material variants must converge to the longest text instead of
  flip-flopping between papers on every import.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import func, select

from tests._task05_fixtures import pytestmark, task05_db  # noqa: F401 - dependency gate
from app.models import ExamPaper, PaperQuestion, Question, QuestionMaterial, QuestionVersion
from app.services.importer import import_corpus
from app.services.parser import parse_corpus

db = task05_db("task05_incremental_idempotency.sqlite3")

PAPER = """\
---
试卷: {title}
年份: 2025
模块: 05-判断推理
题数: 1
---

{material}## 第 1 题 <sub>qid 520101 · 逻辑判断</sub>

题干内容相同

- **A** 甲
- **B** 乙

**答案**：A

**官方解析**：解析相同。
"""

SHORT_MATERIAL = "## 材料 1\n\n短材料。\n\n"
LONG_MATERIAL = "## 材料 1\n\n长材料，包含更多文字，用来验证材料收敛到最长变体而不是来回翻转。\n\n"


def _write_corpus(tmp_path: Path, papers: dict[str, str]) -> Path:
    corpus = tmp_path / "corpus"
    module = corpus / "05-判断推理"
    module.mkdir(parents=True, exist_ok=True)
    for name, text in papers.items():
        (module / name).write_text(text, encoding="utf-8")
    return corpus


def _two_papers() -> dict[str, str]:
    return {
        "a卷.md": PAPER.format(title="A 卷", material=SHORT_MATERIAL),
        "b卷.md": PAPER.format(title="B 卷", material=LONG_MATERIAL),
    }


def test_same_qid_in_two_papers_parses_to_same_hashes(tmp_path):
    papers = parse_corpus(_write_corpus(tmp_path, _two_papers()))

    assert len(papers) == 2
    occurrences = [paper.questions[0] for paper in papers]
    assert {q.qid for q in occurrences} == {"520101"}
    assert occurrences[0].source_path != occurrences[1].source_path
    # Content is identical, so the hashes must be identical too.
    assert occurrences[0].normalized_hash == occurrences[1].normalized_hash
    assert occurrences[0].substantive_hash == occurrences[1].substantive_hash


def test_readme_files_are_not_parsed_as_papers(tmp_path):
    corpus = _write_corpus(tmp_path, _two_papers())
    (corpus / "05-判断推理" / "README.md").write_text("# 模块说明\n\n不是试卷。\n", encoding="utf-8")

    papers = parse_corpus(corpus)

    assert [paper.relative_path for paper in papers] == ["05-判断推理/a卷.md", "05-判断推理/b卷.md"]


def test_reimport_creates_no_extra_versions(tmp_path, db):
    corpus = _write_corpus(tmp_path, _two_papers())

    first = import_corpus(corpus, db=db)
    assert first["added"] == 1 and first["versions"] == 1
    assert db.scalar(select(func.count()).select_from(Question)) == 1
    assert db.scalar(select(func.count()).select_from(PaperQuestion)) == 2
    assert db.scalar(select(func.count()).select_from(QuestionVersion)) == 1

    second = import_corpus(corpus, db=db)
    assert second["added"] == 0 and second["modified"] == 0 and second["versions"] == 0
    assert db.scalar(select(func.count()).select_from(QuestionVersion)) == 1
    assert db.scalar(select(func.count()).select_from(Question)) == 1


def test_shared_material_converges_to_longest_variant(tmp_path, db):
    corpus = _write_corpus(tmp_path, _two_papers())
    import_corpus(corpus, db=db)
    import_corpus(corpus, db=db)

    materials = list(db.scalars(select(QuestionMaterial)))
    assert len(materials) == 1
    content = materials[0].content
    assert content.strip() == LONG_MATERIAL.split("\n\n")[1].strip()

    # A third import must be a no-op for the material row.
    import_corpus(corpus, db=db)
    db.refresh(materials[0])
    assert materials[0].content == content


def test_content_change_creates_one_version_per_change(tmp_path, db):
    corpus = _write_corpus(tmp_path, {"a卷.md": PAPER.format(title="A 卷", material=SHORT_MATERIAL)})
    import_corpus(corpus, db=db)

    changed = PAPER.format(title="A 卷", material=SHORT_MATERIAL).replace("**答案**：A", "**答案**：B")
    (corpus / "05-判断推理" / "a卷.md").write_text(changed, encoding="utf-8")

    report = import_corpus(corpus, db=db)
    assert report["modified"] == 1 and report["versions"] == 1
    assert db.scalar(select(func.count()).select_from(QuestionVersion)) == 2
