"""Git-backed repository sync: clone/fetch staging copy, then import additively."""
from __future__ import annotations

import dataclasses
import subprocess

import pytest

from test_backend import _admin, client, db_session, isolated_db  # noqa: F401  (pytest fixtures)

from app.config import settings
from app.models import Question, SyncHistory
from app.services import github_service

PAPER = """---
类型: "真题"
试卷: "{title}"
地区: "测试"
年份: "2025"
模块: "常识判断"
题数: "1"
---

# {title}

## 材料 1

<p>测试材料</p>

### 第 1 题　<sub>qid {qid} · 综合</sub>

测试题干 {qid}？

- **A**. 甲
- **B**. 乙　✅
- **C**. 丙
- **D**. 丁

**答案**：B

**官方解析**

<p>测试解析。</p>

---
"""


def _git(cwd, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args], cwd=str(cwd), check=True, capture_output=True, text=True
    )
    return completed.stdout.strip()


def _commit_paper(repo_dir, title: str, qid: str) -> str:
    folder = repo_dir / "01-常识判断"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{title}.md").write_text(PAPER.format(title=title, qid=qid), encoding="utf-8")
    _git(repo_dir, "add", "-A")
    _git(repo_dir, "commit", "-m", f"add {title}")
    return _git(repo_dir, "rev-parse", "HEAD")


@pytest.fixture()
def remote_repo(tmp_path):
    repo_dir = tmp_path / "remote"
    repo_dir.mkdir()
    _git(repo_dir, "init", "-b", "main")
    _git(repo_dir, "config", "user.email", "test@example.com")
    _git(repo_dir, "config", "user.name", "Test")
    _commit_paper(repo_dir, "2025年测试省考A", "99990001")
    return repo_dir


def test_refresh_from_remote_clones_and_fast_forwards(remote_repo, tmp_path, monkeypatch):
    monkeypatch.setattr(
        github_service,
        "settings",
        dataclasses.replace(settings, github_staging_path=tmp_path / "staging"),
    )
    repo = github_service.GithubRepository(
        name="0uzu0/xingcezhenti-test",
        full_name="0uzu0/xingcezhenti-test",
        url=remote_repo.as_uri(),
        branch="main",
        role="staging",
    )

    first = github_service.refresh_from_remote(repo)
    staging = github_service.staging_dir_for(repo)
    assert first and len(first) == 40
    assert (staging / "01-常识判断").is_dir()
    assert first == _git(remote_repo, "rev-parse", "HEAD")

    second = _commit_paper(remote_repo, "2025年测试省考B", "99990002")
    refreshed = github_service.refresh_from_remote(repo)
    assert refreshed == second
    assert len(list((staging / "01-常识判断").glob("*.md"))) == 2


def test_sync_repository_imports_staged_corpus_and_records_commit(
    remote_repo, tmp_path, monkeypatch, isolated_db  # noqa: F811
):
    monkeypatch.setattr(
        github_service,
        "settings",
        dataclasses.replace(settings, github_staging_path=tmp_path / "staging"),
    )
    repo = github_service.register_repository(
        isolated_db, name="0uzu0/xingcezhenti-test", url=remote_repo.as_uri(), branch="main"
    )
    dry = github_service.sync_repository(isolated_db, repo, dry_run=True)
    head = _git(remote_repo, "rev-parse", "HEAD")
    assert dry.commit == head
    assert dry.changes[0]["change_type"] == "fetch"
    assert isolated_db.query(Question).count() == 0

    report = github_service.sync_repository(isolated_db, repo)
    assert report.commit == head
    assert report.official_overwritten is False
    assert isolated_db.query(Question).count() == 1
    imported = report.changes[-1]
    assert imported["change_type"] == "staging_import"
    assert imported["details"]["added"] == 1

    _commit_paper(remote_repo, "2025年测试省考C", "99990003")
    report2 = github_service.sync_repository(isolated_db, repo)
    assert report2.commit == _git(remote_repo, "rev-parse", "HEAD")
    assert report2.changes[-1]["details"]["added"] == 1
    assert isolated_db.query(Question).count() == 2


def test_sync_repository_releases_the_write_lock_before_git_work(
    isolated_db, monkeypatch  # noqa: F811
):
    """The "running" row is committed before the (slow) git step.

    SQLite permits one writer: keeping the SyncHistory insert inside the open
    transaction would hold the write lock across a clone/fetch, and any other
    writer - the background worker, the scheduler, a second admin request -
    would fail with "database is locked" once its busy timeout expired.
    """
    repo = github_service.register_repository(
        isolated_db,
        name="0uzu0/xingcezhenti-lock",
        url="https://example.invalid/xingce.git",
        branch="main",
    )
    isolated_db.commit()
    observed: dict[str, object] = {}

    def fake_refresh(_repo, _source):
        observed["in_transaction"] = isolated_db.in_transaction()
        observed["statuses"] = [row.status for row in isolated_db.query(SyncHistory).all()]
        raise RuntimeError("git unavailable")

    monkeypatch.setattr(github_service, "refresh_from_remote", fake_refresh)

    with pytest.raises(RuntimeError, match="git unavailable"):
        github_service.sync_repository(isolated_db, repo)

    assert observed["in_transaction"] is False
    assert observed["statuses"] == ["running"]
    isolated_db.expire_all()
    rows = isolated_db.query(SyncHistory).all()
    assert [row.status for row in rows] == ["failed"]
    assert "git unavailable" in (rows[0].error or "")
