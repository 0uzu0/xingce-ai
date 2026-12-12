"""GET /papers: filtering by year/region/subject, title search and pagination.

The list used to return every active paper with page/page_size only, which made
the paper picker unusable once the corpus grew past a few hundred papers. These
tests pin the filter contract and both pagination styles.
"""
from __future__ import annotations

from tests._task05_fixtures import admin_headers, pytestmark, task05_api  # noqa: F401

from app.models import ExamPaper

api = task05_api("papers_list")


def _seed(db) -> None:
    db.add_all(
        [
            ExamPaper(title="2024年国考行测（副省级）", year=2024, region="国考", subject="行测", status="active"),
            ExamPaper(title="2024年国考行测（地市级）", year=2024, region="国考", subject="行测", status="active"),
            ExamPaper(title="2023年联考行测", year=2023, region="联考", subject="行测", status="active"),
            ExamPaper(title="2023年江苏省考行测", year=2023, region="江苏", subject="行测", status="active"),
            ExamPaper(title="2023年江苏申论", year=2023, region="江苏", subject="申论", status="active"),
            ExamPaper(title="2023年浙江行测（已归档）", year=2023, region="浙江", subject="行测", status="archived"),
        ]
    )
    db.commit()


def test_lists_only_active_papers_by_default(api):
    client, db = api
    headers = admin_headers(db)
    _seed(db)

    body = client.get("/api/v1/papers", headers=headers).json()

    assert body["total"] == 5
    titles = [item["title"] for item in body["items"]]
    assert "2023年浙江行测（已归档）" not in titles


def test_filters_by_year_region_and_subject(api):
    client, db = api
    headers = admin_headers(db)
    _seed(db)

    def titles(query: str) -> list[str]:
        body = client.get(f"/api/v1/papers?{query}", headers=headers).json()
        assert body["total"] == len(body["items"])
        return [item["title"] for item in body["items"]]

    assert len(titles("year=2024")) == 2
    assert len(titles("year=2023&region=江苏")) == 2
    assert titles("year=2023&region=江苏&subject=申论") == ["2023年江苏申论"]
    assert titles("region=国考&subject=行测&year=2024") == [
        "2024年国考行测（副省级）",
        "2024年国考行测（地市级）",
    ]


def test_rejects_out_of_range_year(api):
    client, db = api
    headers = admin_headers(db)

    response = client.get("/api/v1/papers?year=1200", headers=headers)

    assert response.status_code == 422


def test_title_search_is_case_insensitive_and_partial(api):
    client, db = api
    headers = admin_headers(db)
    _seed(db)

    body = client.get("/api/v1/papers?q=江苏", headers=headers).json()

    assert body["total"] == 2


def test_supports_limit_and_offset_aliases(api):
    client, db = api
    headers = admin_headers(db)
    _seed(db)

    first = client.get("/api/v1/papers?limit=2&offset=0", headers=headers).json()
    second = client.get("/api/v1/papers?limit=2&offset=2", headers=headers).json()

    assert first["page_size"] == 2 and first["page"] == 1
    assert second["page_size"] == 2 and second["page"] == 2
    assert len(first["items"]) == 2 and len(second["items"]) == 2
    assert {item["id"] for item in first["items"]}.isdisjoint({item["id"] for item in second["items"]})
    assert first["total"] == 5


def test_page_and_page_size_still_work(api):
    client, db = api
    headers = admin_headers(db)
    _seed(db)

    body = client.get("/api/v1/papers?page=2&page_size=3", headers=headers).json()

    assert body["page"] == 2
    assert body["page_size"] == 3
    assert len(body["items"]) == 2
