"""Task05: repository/qid diff, incremental apply and failure retention."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from sqlalchemy import func, select

from tests._task05_fixtures import pytestmark, task05_db  # noqa: F401 - dependency gate
from app.models import GithubRepository, Question, QuestionVersion, UserAnswer
from app.services import sync_diff_service as svc

db = task05_db("task05_sync_diff.sqlite3")

QUESTION = """\
---
试卷: Task05 diff sample
年份: 2025
模块: 05-判断推理
题数: 1
---

## 第 1 题 <sub>qid 610001 · 逻辑判断</sub>

{suffix}下列说法符合原文的是？

- **A** 甲
- **B** 乙

**答案**：{answer}

**官方解析**：{explanation}
"""


def _git(root: Path, *args: str) -> str:
    env = {
        "GIT_AUTHOR_NAME": "Task05",
        "GIT_AUTHOR_EMAIL": "task05@example.test",
        "GIT_COMMITTER_NAME": "Task05",
        "GIT_COMMITTER_EMAIL": "task05@example.test",
    }
    completed = subprocess.run(
        ["git", *args], cwd=root, env={**dict(__import__("os").environ), **env},
        check=True, capture_output=True, text=True,
    )
    return completed.stdout.strip()


def _make_repo(tmp_path: Path, body: str):
    repo = tmp_path / "repo"
    module = repo / "05-判断推理"
    module.mkdir(parents=True)
    (module / "sample.md").write_text(body, encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    base = _git(repo, "rev-parse", "HEAD")
    return repo, base


def _commit(repo: Path, body: str | None = None, path: str | None = None):
    if body is not None:
        (repo / "05-判断推理" / "sample.md").write_text(body, encoding="utf-8")
    elif path:
        source = repo / "05-判断推理" / "sample.md"
        target = repo / path / "sample.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        source.rename(target)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "update")
    return _git(repo, "rev-parse", "HEAD")


def _repo_row(db):
    repo = GithubRepository(
        name="task05", full_name="local/task05", url="file:///unused",
        branch="develop", role="local",
    )
    db.add(repo)
    db.commit()
    return repo


def _original():
    return QUESTION.format(suffix="", answer="A", explanation="原始解析")


def test_snapshot_diff_detects_qid_added_modified_answer_explanation_image_dir(tmp_path):
    repo, base = _make_repo(tmp_path, _original())
    commit = _commit(repo, QUESTION.format(suffix="", answer="B", explanation="新解析"))
    diff = svc.diff_repository(None, _repo_row_stub(), base, commit, local_path=repo)

    assert diff["base_commit"] == base and diff["head_commit"] == commit
    by_qid = {item["qid"]: item for item in diff["questions"]}
    assert by_qid["610001"]["change_type"] in {"answer_changed", "explanation_changed", "modified"}
    assert "answer" in by_qid["610001"]["fields"] or by_qid["610001"]["change_type"] == "answer_changed"

    # Two distinct commits plus file hashes are both represented.
    assert diff["files"] and diff["files"][0]["change_type"] == "modified"
    assert base != commit

    # Added qid.
    added = _original() + "\n" + QUESTION.format(
        suffix="", answer="A", explanation="第二题解析"
    ).replace("qid 610001", "qid 610002").replace("## 第 1 题", "## 第 2 题")
    commit2 = _commit(repo, added)
    diff2 = svc.diff_repository(None, _repo_row_stub(), commit, commit2, local_path=repo)
    by_qid2 = {item["qid"]: item for item in diff2["questions"]}
    assert by_qid2["610002"]["change_type"] == "added"

    # Image change on the added qid (same text plus one Markdown image).
    head_parts = added.split("## 第 2 题")
    with_image = head_parts[0] + "## 第 2 题" + head_parts[1].replace(
        "**答案**：A", "**答案**：A\n\n![图](90-图片/x.png)"
    )
    commit3 = _commit(repo, with_image)
    diff3 = svc.diff_repository(None, _repo_row_stub(), commit2, commit3, local_path=repo)
    by_qid3 = {item["qid"]: item for item in diff3["questions"]}
    assert "images" in by_qid3["610002"]["fields"]
    assert by_qid3["610002"]["change_type"] in {"image_changed", "modified"}

    # Directory move only: the same qids are reported as dir_moved.
    commit4 = _commit(repo, path="06-旧目录")
    diff4 = svc.diff_repository(None, _repo_row_stub(), commit3, commit4, local_path=repo)
    by_qid4 = {item["qid"]: item for item in diff4["questions"]}
    assert by_qid4["610001"]["change_type"] == "dir_moved"
    assert "path" in by_qid4["610001"]["fields"]


def _repo_row_stub():
    """diff_repository only reads these fields and never touches db when None."""
    from types import SimpleNamespace

    return SimpleNamespace(branch="develop", role="local", full_name="local/task05", last_sync_commit=None)


def test_empty_commit_diff_has_no_changes(tmp_path):
    repo, base = _make_repo(tmp_path, _original())
    diff = svc.diff_repository(None, _repo_row_stub(), base, base, local_path=repo)
    assert not [item for item in diff["questions"] if item["change_type"] == "modified"]
    assert not [item for item in diff["questions"] if "answer" in item["fields"]]


def test_formatting_only_file_change_is_not_substantive(tmp_path):
    repo, base = _make_repo(tmp_path, _original())
    formatted = _original().replace("## 第 1 题", "### 第 1 题  ").replace("？", "？ ")
    head = _commit(repo, formatted)
    diff = svc.diff_repository(None, _repo_row_stub(), base, head, local_path=repo)
    assert diff["files"]  # file hash changed
    assert not any(item["change_type"] not in {"unchanged", "dir_moved"} for item in diff["questions"])


def test_apply_diff_creates_version_archives_deleted_and_preserves_history(tmp_path, db, monkeypatch):
    from app.services import distill_service

    monkeypatch.setattr(distill_service, "enqueue", lambda *a, **k: __import__("types").SimpleNamespace(id=1))
    repo, base = _make_repo(tmp_path, _original())
    head = _commit(repo, QUESTION.format(suffix="新增条件", answer="B", explanation="新解析"))
    diff = svc.diff_repository(None, _repo_row_stub(), base, head, local_path=repo)
    diff["head_snapshot"] = svc.snapshot_path(repo)

    from app.services.importer import import_corpus

    # The database reflects the BASE commit; the worktree holds HEAD.
    _git(repo, "checkout", "-q", base)
    import_corpus(repo, db=db)
    _git(repo, "checkout", "-q", head)
    question = db.scalar(select(Question).where(Question.qid == "610001"))
    db.add(UserAnswer(question_id=question.id, user_id=1, answer="A", is_correct=False))
    db.commit()
    old_versions = db.scalar(select(func.count()).select_from(QuestionVersion))

    report = svc.apply_diff(db, diff, enqueue=False)
    assert report["stats"]["modified"] >= 1
    assert db.scalar(select(func.count()).select_from(QuestionVersion)) > old_versions
    assert db.scalar(select(func.count()).select_from(UserAnswer)) == 1

    deleted_diff = {
        "questions": [{"qid": "610001", "change_type": "deleted"}],
        "head_snapshot": {"root": str(repo), "questions": {}},
    }
    svc.apply_diff(db, deleted_diff, enqueue=False)
    db.refresh(question)
    assert question.is_archived is True
    assert db.scalar(select(func.count()).select_from(UserAnswer)) == 1


def test_apply_diff_failure_keeps_old_version(db):
    # No head snapshot/corpus: apply_diff must not destroy existing rows.
    from app.services.importer import import_corpus

    corpus = db.info.get("corpus")
    if corpus is None:
        pytest.skip("corpus not prepared")
    import_corpus(corpus, db=db)
    before = db.scalar(select(func.count()).select_from(QuestionVersion))
    bad_diff = {
        "questions": [{"qid": "610001", "change_type": "modified"}],
        "head_snapshot": {"root": str(corpus / "missing"), "questions": {"610001": {}}},
    }
    with pytest.raises(Exception):
        svc.apply_diff(db, bad_diff, enqueue=False)
    db.rollback()
    assert db.scalar(select(func.count()).select_from(QuestionVersion)) == before
