"""Task05: parser qid stability and substantive/formatting hash coverage."""
from __future__ import annotations

import pytest

from tests._task05_fixtures import pytestmark  # noqa: F401 - dependency gate
from app.services.parser import norm_text, parse_corpus, parse_paper

QUESTION_TEMPLATE = """\
---
试卷: Task05 稳定 qid 样本
地区: 测试省
年份: 2025
模块: 05-判断推理
类型: 真题
题数: 1
---

## 第 1 题 <sub>qid 420017 · 逻辑判断</sub>

下列说法符合原文的是：{blank}

- **A** 选项甲
- **B** 选项乙

**答案**：B

**官方解析**：由题干可知乙正确。
"""


def _write(tmp_path, text: str):
    root = tmp_path / "corpus"
    paper_dir = root / "05-判断推理"
    paper_dir.mkdir(parents=True, exist_ok=True)
    path = paper_dir / "2025-sample.md"
    path.write_text(text, encoding="utf-8")
    return root, path


def test_stable_qid_and_hashes_with_whitespace_and_heading_layout(tmp_path):
    base = QUESTION_TEMPLATE.format(blank="下列哪一项正确？")
    root, path = _write(tmp_path, base)
    first = parse_paper(path, root).questions[0]

    assert first.qid == "420017"
    assert first.normalized_hash and first.substantive_hash
    assert first.substantive_hash != first.normalized_hash  # image list is appended

    # Only whitespace/full-width spaces and heading level change: no substantive change.
    formatted = base.replace("## 第 1 题", "### 第 1 题  ").replace(
        "下列哪一项正确？", "下列哪一项正确？　  "
    )
    path.write_text(formatted, encoding="utf-8")
    second = parse_paper(path, root).questions[0]
    assert second.qid == first.qid == "420017"
    assert norm_text(second.stem) == norm_text(first.stem)
    assert second.normalized_hash == first.normalized_hash
    assert second.substantive_hash == first.substantive_hash


def test_answer_change_changes_substantive_hash(tmp_path):
    root, path = _write(tmp_path, QUESTION_TEMPLATE.format(blank="下列哪一项正确？"))
    first = parse_paper(path, root).questions[0]
    path.write_text(
        QUESTION_TEMPLATE.format(blank="下列哪一项正确？").replace("**答案**：B", "**答案**：A"),
        encoding="utf-8",
    )
    changed = parse_paper(path, root).questions[0]
    assert changed.qid == first.qid
    assert changed.answer == "A"
    assert changed.substantive_hash != first.substantive_hash


def test_image_change_is_detected_in_substantive_hash(tmp_path):
    root, path = _write(tmp_path, QUESTION_TEMPLATE.format(blank="见下图 ![旧图](90-图片/old.png)"))
    first = parse_paper(path, root).questions[0]
    assert first.images == ["90-图片/old.png"]

    path.write_text(
        QUESTION_TEMPLATE.format(blank="见下图 ![新图](90-图片/new.png)"), encoding="utf-8"
    )
    changed = parse_paper(path, root).questions[0]
    assert changed.qid == first.qid
    assert changed.images == ["90-图片/new.png"]
    assert changed.substantive_hash != first.substantive_hash


def test_directory_move_keeps_qid_and_hashes(tmp_path):
    """A move must not look like a content change.

    Hashes cover content only (stem/options/answer/explanation + images), so a
    directory move leaves them untouched; the move itself is detected by
    ``sync_diff_service`` comparing snapshot paths, not by hashing.
    """
    root, path = _write(tmp_path, QUESTION_TEMPLATE.format(blank="下列哪一项正确？"))
    first = parse_paper(path, root).questions[0]
    moved_dir = tmp_path / "corpus" / "06-旧目录"
    moved_dir.mkdir(parents=True, exist_ok=True)
    moved = moved_dir / "2025-sample.md"
    moved.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    path.unlink()

    papers = parse_corpus(tmp_path / "corpus")
    assert len(papers) == 1
    changed = papers[0].questions[0]
    assert changed.qid == first.qid
    assert changed.source_path != first.source_path
    assert changed.normalized_hash == first.normalized_hash
    assert changed.substantive_hash == first.substantive_hash


def test_shared_material_image_is_attached_to_question(tmp_path):
    text = """\
---
试卷: 材料题
年份: 2025
模块: 05-判断推理
题数: 1
---

## 材料 1

材料正文见 ![资料图](90-图片/material.png)

## 第 1 题 <sub>qid 420018 · 资料分析</sub>

根据材料回答？

- **A** 甲
- **B** 乙

**答案**：A
"""
    root, path = _write(tmp_path, text)
    question = parse_paper(path, root).questions[0]
    assert question.qid == "420018"
    assert question.material_key == "材料 1"
    assert "90-图片/material.png" in question.images
    assert question.substantive_hash
