"""API flow coverage: auth guards, review/favorites, exams, search modes, knowledge cards."""
from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import func, select

from test_backend import _admin, client, db_session, isolated_db  # noqa: F401  (pytest fixtures)

from app.config import settings
from app.models import ExamPaper, PaperQuestion, Question, UserAnswer
from app.services.importer import import_corpus
from app.services.search_service import rebuild_fts, search_questions


def _seed(db, qid="FLOW-001", stem="下列说法正确的是哪一项？", module="判断推理"):
    question = Question(
        qid=qid,
        stem=stem,
        options_json={"A": "甲", "B": "乙", "C": "丙", "D": "丁"},
        answer="A",
        explanation="解析：选 A。",
        module=module,
        status="active",
    )
    db.add(question)
    db.flush()
    return question


def _headers(db):
    return {"Authorization": f"Bearer {_admin(db)}"}


def test_public_and_protected_endpoints(client):  # noqa: F811
    # Question browsing is public; personal data is not.
    assert client.get("/api/v1/questions").status_code == 200
    assert client.get("/api/v1/stats").status_code == 401
    assert client.get("/api/v1/favorites").status_code == 401


def test_admin_endpoints_reject_students(client, isolated_db):  # noqa: F811
    client.post(
        "/api/v1/auth/register",
        json={"email": "student@example.com", "password": "secret123", "full_name": "Student"},
    )
    token = client.post(
        "/api/v1/auth/login",
        json={"email": "student@example.com", "password": "secret123"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/admin/stats", headers=headers).status_code == 403
    # Knowledge read endpoints are open to every logged-in user (learner view).
    assert client.get("/api/v1/knowledge/points", headers=headers).status_code == 200


def test_favorites_toggle_and_listing(client, isolated_db):  # noqa: F811
    headers = _headers(isolated_db)
    question = _seed(isolated_db)
    added = client.post("/api/v1/favorites", headers=headers, json={"question_id": question.id})
    assert added.status_code == 200, added.text
    listing = client.get("/api/v1/favorites", headers=headers).json()
    assert [row["question_id"] for row in listing] == [question.id]
    removed = client.delete(f"/api/v1/favorites/{question.id}", headers=headers)
    assert removed.status_code == 200, removed.text
    assert client.get("/api/v1/favorites", headers=headers).json() == []


def test_wrong_question_review_flow(client, isolated_db):  # noqa: F811
    headers = _headers(isolated_db)
    _seed(isolated_db)
    session = client.post("/api/v1/practice/sessions", headers=headers, json={"limit": 1})
    assert session.status_code == 200, session.text
    session_id = session.json()["id"]
    question_id = session.json()["questions"][0]["question_id"]
    answered = client.post(
        f"/api/v1/practice/sessions/{session_id}/answers",
        headers=headers,
        json={"question_id": question_id, "answer": "D"},
    )
    assert answered.status_code == 200, answered.text
    client.post(f"/api/v1/practice/sessions/{session_id}/finish", headers=headers)
    wrong = client.get("/api/v1/wrong-questions", headers=headers).json()
    rows = wrong["items"] if isinstance(wrong, dict) else wrong
    assert [row["question_id"] for row in rows] == [question_id]
    recorded = client.post(
        "/api/v1/wrong-questions",
        headers=headers,
        json={"question_id": question_id, "reason": "审题失误"},
    )
    assert recorded.status_code == 200, recorded.text
    wrong_id = recorded.json()["id"]
    reviewed = client.post(f"/api/v1/wrong-questions/{wrong_id}/review", headers=headers)
    assert reviewed.status_code == 200, reviewed.text
    assert client.get("/api/v1/wrong-questions/review", headers=headers).status_code == 200


def test_exam_report_and_stats(client, isolated_db):  # noqa: F811
    headers = _headers(isolated_db)
    paper = ExamPaper(title="流程测试卷", question_count=3, status="active")
    isolated_db.add(paper)
    isolated_db.flush()
    for index in range(3):
        question = _seed(isolated_db, qid=f"EXAM-{index}", stem=f"第 {index} 题：下列说法正确的是？")
        isolated_db.add(
            PaperQuestion(paper_id=paper.id, question_id=question.id, seq=index + 1, question_no=str(index + 1))
        )
    isolated_db.flush()
    exam = client.post("/api/v1/exams", headers=headers, json={"question_count": 3, "paper_id": paper.id})
    assert exam.status_code == 200, exam.text
    exam_id = exam.json()["id"]
    report = client.get(f"/api/v1/exams/{exam_id}/report", headers=headers)
    assert report.status_code == 200, report.text
    assert "total" in report.json()
    stats = client.get("/api/v1/stats", headers=headers)
    assert stats.status_code == 200, stats.text


def test_search_modes_fts_and_like(client, isolated_db):  # noqa: F811
    headers = _headers(isolated_db)
    _seed(isolated_db, qid="FTS-001", stem="下列说法正确的是哪一项？")
    rebuild_fts(isolated_db)
    fts = search_questions(isolated_db, "下列说法")
    assert fts["mode"] == "fts", fts
    assert fts["total"] >= 1
    short = search_questions(isolated_db, "逻辑")
    assert short["mode"] == "like", short
    http = client.get("/api/v1/search", headers=headers, params={"q": "下列说法"})
    assert http.status_code == 200, http.text


def test_knowledge_cards_and_relations(client, isolated_db):  # noqa: F811
    headers = _headers(isolated_db)
    point = client.post(
        "/api/v1/knowledge/points",
        headers=headers,
        json={"name": "削弱型", "subject": "判断推理", "level": 2},
    )
    assert point.status_code in (200, 201), point.text
    point_id = point.json()["id"]
    card = client.post(
        "/api/v1/knowledge/cards",
        headers=headers,
        json={"point_id": point_id, "title": "削弱型速记", "content": "先找论点，再看论据是否成立。"},
    )
    assert card.status_code in (200, 201), card.text
    assert client.get("/api/v1/knowledge/cards", headers=headers).json()
    assert client.get("/api/v1/knowledge/relations", headers=headers).status_code == 200


def test_reimport_preserves_user_history(client, isolated_db):  # noqa: F811
    source = Path(settings.source_path)
    if not source.is_dir():
        pytest.skip("real source corpus not available")
    import_corpus(source, db=isolated_db)
    headers = _headers(isolated_db)
    session = client.post("/api/v1/practice/sessions", headers=headers, json={"limit": 1})
    session_id = session.json()["id"]
    question_id = session.json()["questions"][0]["question_id"]
    client.post(
        f"/api/v1/practice/sessions/{session_id}/answers",
        headers=headers,
        json={"question_id": question_id, "answer": "Z"},
    )
    client.post(f"/api/v1/practice/sessions/{session_id}/finish", headers=headers)
    before = isolated_db.scalar(select(func.count()).select_from(UserAnswer))
    assert before >= 1
    second = import_corpus(source, db=isolated_db)
    assert second["added"] == 0
    assert isolated_db.scalar(select(func.count()).select_from(UserAnswer)) == before
    assert isolated_db.scalar(select(func.count()).select_from(Question)) >= 3000


def test_distill_queue_and_process_without_model(client, isolated_db):  # noqa: F811
    headers = _headers(isolated_db)
    question = _seed(isolated_db, qid="DISTILL-001")
    queued = client.post(
        "/api/v1/admin/distill/enqueue", headers=headers, json={"question_id": question.id}
    )
    assert queued.status_code == 200, queued.text
    listed = client.get("/api/v1/admin/distill", headers=headers, params={"status": "pending"})
    assert listed.status_code == 200, listed.text
    assert listed.json()
    # Task-06: processing must be scheduled, never run synchronously on the
    # request path. The TestClient executes background tasks before returning,
    # so by the time this call returns the background job has completed.
    processed = client.post("/api/v1/admin/distill/process", headers=headers)
    assert processed.status_code == 200, processed.text
    payload = processed.json()
    assert payload["scheduled"] is True
    # Without a configured model the background worker is a safe no-op: the
    # queued task must still be pending afterwards.
    after = client.get("/api/v1/admin/distill", headers=headers, params={"status": "pending"})
    assert after.status_code == 200, after.text
    assert [row["qid"] for row in after.json()] == ["DISTILL-001"]


def test_tutor_falls_back_to_local_knowledge(client, isolated_db):  # noqa: F811
    headers = _headers(isolated_db)
    question = _seed(isolated_db, qid="TUTOR-001")
    reply = client.post(
        "/api/v1/tutor/ask",
        headers=headers,
        json={"question": "这道题怎么想？", "question_id": question.id},
    )
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert body["answer"]
    assert body["local"] is True

def test_distill_enqueue_is_idempotent(client, isolated_db):  # noqa: F811
    headers = _headers(isolated_db)
    question = _seed(isolated_db, qid="DISTILL-002")
    first = client.post(
        "/api/v1/admin/distill/enqueue", headers=headers, json={"question_id": question.id}
    )
    assert first.status_code == 200, first.text
    second = client.post(
        "/api/v1/admin/distill/enqueue", headers=headers, json={"question_id": question.id}
    )
    assert second.status_code == 200, second.text
    assert second.json()["id"] == first.json()["id"]
    listed = client.get("/api/v1/admin/distill", headers=headers, params={"status": "pending"})
    assert [task["id"] for task in listed.json()].count(first.json()["id"]) == 1
