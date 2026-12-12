"""Admin data-source endpoints: ``/admin/sources`` alias over ``/admin/repos``.

The repository page calls ``GET /admin/sources`` and ``POST
/admin/sources/{id}/sync``; both used to 404 because only the ``/admin/repos``
routes existed, which logged an error on every page load. These tests pin the
alias contract plus the human-readable reason returned for a protected
(official + main branch) repository.
"""
from __future__ import annotations

from sqlalchemy import select

from tests._task05_fixtures import admin_headers, pytestmark, task05_api  # noqa: F401

from app.models import GithubRepository, SyncHistory

api = task05_api("admin_sources")


def _register(client, headers, *, name: str, url: str, branch: str = "main", role: str = "fork"):
    response = client.post(
        "/api/v1/admin/repos",
        headers=headers,
        json={"name": name, "url": url, "branch": branch, "role": role},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_sources_projects_repository_rows(api):
    client, db = api
    headers = admin_headers(db)
    created = _register(
        client, headers, name="0uzu0/xingcezhenti", url="https://github.com/0uzu0/xingcezhenti"
    )

    response = client.get("/api/v1/admin/sources", headers=headers)
    assert response.status_code == 200, response.text
    sources = response.json()
    assert len(sources) == 1
    source = sources[0]
    assert source["id"] == created["id"]
    assert source["name"] == "0uzu0/xingcezhenti"
    assert source["full_name"] == "0uzu0/xingcezhenti"
    assert source["repo_url"] == "https://github.com/0uzu0/xingcezhenti"
    assert source["is_fork"] is True
    assert source["is_enabled"] is True
    assert source["branch"] == "main"
    assert source["base_commit"] is None


def test_sources_sync_alias_blocks_official_main_branch(api):
    client, db = api
    headers = admin_headers(db)
    created = _register(
        client,
        headers,
        name="0uzu0/official-corpus",
        url="https://github.com/0uzu0/official-corpus",
        role="official",
    )

    response = client.post(f"/api/v1/admin/sources/{created['id']}/sync", headers=headers)
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["blocked"] is True
    assert report["protected"] is True
    assert "受保护" in (report["reason"] or "")
    assert "fork" in (report["reason"] or "")

    history = db.scalar(select(SyncHistory).where(SyncHistory.repository_id == created["id"]))
    assert history is not None
    assert history.status == "blocked"


def test_sources_sync_alias_404_for_unknown_source(api):
    client, db = api
    headers = admin_headers(db)

    response = client.post("/api/v1/admin/sources/424242/sync", headers=headers)
    assert response.status_code == 404, response.text


def test_sources_list_is_empty_without_repositories(api):
    client, db = api
    headers = admin_headers(db)

    response = client.get("/api/v1/admin/sources", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json() == []
    assert db.scalar(select(GithubRepository)) is None
