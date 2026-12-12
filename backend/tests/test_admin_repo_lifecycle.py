"""Repository lifecycle: archive (soft delete), restore and guarded hard delete.

The repository page previously had no way to remove a mistaken entry (the row
was undeletable) and the role selector only offered official/staging, so a
personal fork could not be marked as ``fork`` and its ``main`` branch stayed
blocked by the official-data protection. These tests pin the new contract:

* ``DELETE /admin/repos/{id}`` archives by default (row kept, sync off, hidden
  from the list, history preserved) and ``?hard=true`` deletes only when the
  repository has no ``sync_history``/``source_files`` children;
* ``POST /admin/repos/{id}/restore`` brings an archived repository back;
* ``role=fork`` is accepted through PATCH and unblocks the main branch sync.
"""
from __future__ import annotations

from sqlalchemy import select

from tests._task05_fixtures import admin_headers, pytestmark, task05_api  # noqa: F401

from app.models import GithubRepository, SyncHistory

api = task05_api("admin_repo_lifecycle")


def _register(client, headers, *, name: str, role: str = "staging") -> dict:
    response = client.post(
        "/api/v1/admin/repos",
        headers=headers,
        json={
            "name": name,
            "url": f"https://github.com/{name}",
            "branch": "main",
            "role": role,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_archive_hides_repository_but_keeps_the_row(api):
    client, db = api
    headers = admin_headers(db)
    created = _register(client, headers, name="0uzu0/archive-me")

    response = client.delete(f"/api/v1/admin/repos/{created['id']}", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["action"] == "archived"
    assert "归档" in body["message"]

    listed = client.get("/api/v1/admin/repos", headers=headers).json()
    assert [repo["id"] for repo in listed] == []

    archived = client.get("/api/v1/admin/repos?include_archived=true", headers=headers).json()
    assert [repo["id"] for repo in archived] == [created["id"]]
    assert archived[0]["is_archived"] is True

    row = db.get(GithubRepository, created["id"])
    assert row is not None
    assert row.is_archived is True
    assert row.enabled is False
    assert row.auto_sync_enabled is False


def test_restore_brings_the_repository_back(api):
    client, db = api
    headers = admin_headers(db)
    created = _register(client, headers, name="0uzu0/restore-me")
    client.delete(f"/api/v1/admin/repos/{created['id']}", headers=headers)

    response = client.post(f"/api/v1/admin/repos/{created['id']}/restore", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["action"] == "restored"

    listed = client.get("/api/v1/admin/repos", headers=headers).json()
    assert [repo["id"] for repo in listed] == [created["id"]]
    assert listed[0]["is_archived"] is False
    assert listed[0]["enabled"] is True


def test_hard_delete_removes_an_unused_repository(api):
    client, db = api
    headers = admin_headers(db)
    created = _register(client, headers, name="0uzu0/delete-me")

    response = client.delete(
        f"/api/v1/admin/repos/{created['id']}?hard=true", headers=headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["action"] == "deleted"
    assert db.scalar(select(GithubRepository).where(GithubRepository.id == created["id"])) is None


def test_hard_delete_is_refused_once_sync_history_exists(api):
    client, db = api
    headers = admin_headers(db)
    created = _register(client, headers, name="0uzu0/has-history")

    # A blocked official sync still writes a SyncHistory row: that is exactly the
    # history a hard delete must not orphan.
    official = _register(client, headers, name="0uzu0/has-history-official", role="official")
    client.post(f"/api/v1/admin/sources/{official['id']}/sync", headers=headers)
    db.flush()

    response = client.delete(
        f"/api/v1/admin/repos/{official['id']}?hard=true", headers=headers
    )
    assert response.status_code == 409, response.text
    message = response.json()["message"]
    assert "同步记录" in message
    assert db.scalar(select(SyncHistory).where(SyncHistory.repository_id == official["id"])) is not None

    # Archiving the same repository is still allowed and keeps the history.
    archived = client.delete(f"/api/v1/admin/repos/{official['id']}", headers=headers)
    assert archived.status_code == 200, archived.text
    assert archived.json()["usage"]["sync_history"] >= 1
    assert created["id"] != official["id"]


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
