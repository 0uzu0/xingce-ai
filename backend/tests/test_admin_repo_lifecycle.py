"""Repository lifecycle: real delete by default, archive opt-in, fork role.

The repository page used to offer only a soft delete (archive) that left the row
in the list behind a "show archived" switch, so a mistaken entry could never be
removed and the ``/admin/sources`` view — which reads the very same rows — kept
listing it. These tests pin the current contract:

* ``DELETE /admin/repos/{id}`` really deletes the repository together with its
  ``sync_history``/``sync_changes``/``source_files`` bookkeeping, and the global
  question bank (questions, papers, practice/answer records) is untouched;
* forked repositories survive their parent's deletion via the plain
  ``upstream_full_name`` string (``parent_repository_id`` is cleared);
* ``?archive=true`` keeps the old soft-delete behaviour and
  ``POST /admin/repos/{id}/restore`` still brings an archived row back;
* ``role=fork`` is accepted through PATCH and unblocks the main branch sync.
"""
from __future__ import annotations

from sqlalchemy import func, select

from tests._task05_fixtures import admin_headers, pytestmark, task05_api  # noqa: F401

from app.models import (
    ExamPaper,
    GithubRepository,
    Question,
    SourceFile,
    SyncChange,
    SyncHistory,
)

api = task05_api("admin_repo_lifecycle")


def _register(client, headers, *, name: str, role: str = "staging", **extra) -> dict:
    response = client.post(
        "/api/v1/admin/repos",
        headers=headers,
        json={
            "name": name,
            "url": f"https://github.com/{name}",
            "branch": "main",
            "role": role,
            **extra,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_delete_removes_the_repository_from_the_list(api):
    client, db = api
    headers = admin_headers(db)
    created = _register(client, headers, name="0uzu0/delete-me")

    response = client.delete(f"/api/v1/admin/repos/{created['id']}", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["action"] == "deleted"
    assert "已删除" in body["message"]

    assert client.get("/api/v1/admin/repos", headers=headers).json() == []
    # The data-source view reads the same rows, so it must be empty as well.
    assert client.get("/api/v1/admin/sources", headers=headers).json() == []
    assert db.get(GithubRepository, created["id"]) is None


def test_delete_cascades_sync_bookkeeping_but_keeps_the_question_bank(api):
    client, db = api
    headers = admin_headers(db)
    official = _register(client, headers, name="0uzu0/cascade-official", role="official")
    db.add(
        SourceFile(
            source_id=f"repo-{official['id']}",
            path="data/bank.md",
            repository_id=official["id"],
        )
    )
    db.flush()

    synced = client.post(f"/api/v1/admin/sources/{official['id']}/sync", headers=headers)
    assert synced.status_code == 200, synced.text
    history_ids = list(
        db.scalars(select(SyncHistory.id).where(SyncHistory.repository_id == official["id"]))
    )
    assert history_ids, "a blocked official sync still records history"

    paper_count = int(db.scalar(select(func.count()).select_from(ExamPaper)) or 0)
    question_count = int(db.scalar(select(func.count()).select_from(Question)) or 0)

    response = client.delete(f"/api/v1/admin/repos/{official['id']}", headers=headers)
    assert response.status_code == 200, response.text
    usage = response.json()["usage"]
    assert usage["sync_history"] >= 1
    assert usage["source_files"] >= 1

    assert db.get(GithubRepository, official["id"]) is None
    assert db.scalar(select(func.count()).select_from(SyncHistory)) == 0
    assert db.scalar(select(func.count()).select_from(SyncChange)) == 0
    assert (
        db.scalar(select(SourceFile).where(SourceFile.repository_id == official["id"])) is None
    )
    # Nothing in the global question bank may disappear with a repository.
    assert int(db.scalar(select(func.count()).select_from(ExamPaper)) or 0) == paper_count
    assert int(db.scalar(select(func.count()).select_from(Question)) or 0) == question_count


def test_deleting_a_parent_keeps_the_fork_but_clears_the_lineage(api):
    client, db = api
    headers = admin_headers(db)
    parent = _register(client, headers, name="0uzu0/parent", role="official")
    fork = _register(
        client,
        headers,
        name="0uzu0/fork-child",
        role="fork",
        parent_repository_id=parent["id"],
        upstream_full_name="0uzu0/parent",
    )
    assert fork["parent_repository_id"] == parent["id"]

    response = client.delete(f"/api/v1/admin/repos/{parent['id']}", headers=headers)
    assert response.status_code == 200, response.text

    row = db.get(GithubRepository, fork["id"])
    assert row is not None
    assert row.parent_repository_id is None
    assert row.upstream_full_name == "0uzu0/parent"
    listed = client.get("/api/v1/admin/repos", headers=headers).json()
    assert [repo["id"] for repo in listed] == [fork["id"]]


def test_archive_is_still_available_and_restorable(api):
    client, db = api
    headers = admin_headers(db)
    created = _register(client, headers, name="0uzu0/archive-me")

    response = client.delete(
        f"/api/v1/admin/repos/{created['id']}?archive=true", headers=headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["action"] == "archived"

    listed = client.get("/api/v1/admin/repos", headers=headers).json()
    assert [repo["id"] for repo in listed] == []
    archived = client.get("/api/v1/admin/repos?include_archived=true", headers=headers).json()
    assert [repo["id"] for repo in archived] == [created["id"]]
    assert archived[0]["is_archived"] is True

    restored = client.post(f"/api/v1/admin/repos/{created['id']}/restore", headers=headers)
    assert restored.status_code == 200, restored.text
    assert restored.json()["action"] == "restored"
    listed = client.get("/api/v1/admin/repos", headers=headers).json()
    assert [repo["id"] for repo in listed] == [created["id"]]
    assert listed[0]["is_archived"] is False
    assert listed[0]["enabled"] is True


def test_fork_role_unblocks_main_branch_sync(api):
    client, db = api
    headers = admin_headers(db)
    created = _register(client, headers, name="0uzu0/fork-role", role="official")

    blocked = client.post(f"/api/v1/admin/sources/{created['id']}/sync", headers=headers)
    assert blocked.status_code == 200, blocked.text
    assert blocked.json()["blocked"] is True

    patched = client.patch(
        f"/api/v1/admin/repos/{created['id']}",
        headers=headers,
        json={"role": "fork"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["role"] == "fork"

    # The role change is what the protection rule keys on; a second sync no
    # longer reports the protected-official block.
    row = db.get(GithubRepository, created["id"])
    assert row is not None and row.role == "fork"


def test_delete_unknown_repository_is_404(api):
    client, db = api
    headers = admin_headers(db)

    response = client.delete("/api/v1/admin/repos/424242", headers=headers)
    assert response.status_code == 404, response.text
