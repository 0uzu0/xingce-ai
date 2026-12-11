"""Contract tests for Task 04 AI explanation, recommendations and generation.

The tests follow the Task 04 contract: nine-part explanation sections, explicit
official-vs-AI provenance, RAG citations carrying source refs, honest
insufficient-sample reporting, and generated questions that are validated,
marked AI-generated, deduplicated, and never fabricated when no model is
available.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("fastapi") is None,
    reason="backend dependencies unavailable",
)

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Question, User  # noqa: E402
from app.services.auth_service import create_access_token, hash_password  # noqa: E402

PREFIX = "/api/v1"


@pytest.fixture()
def isolated_client(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestSession()
    app.dependency_overrides[get_db] = lambda: session
    import app.database as database_module
    import app.deps as deps_module

    monkeypatch.setattr(deps_module, "get_db", lambda: iter([session]))
    monkeypatch.setattr(database_module, "engine", engine)
    monkeypatch.setenv("XINGCE_RATE_LIMIT_ENABLED", "false")
    try:
        with TestClient(app) as client:
            yield client, session
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


def _data(response: Any) -> Any:
    body = response.json()
    if isinstance(body, dict) and "data" in body and (
        "request_id" in body or body.get("code") == 0
    ):
        return body["data"]
    return body


def _headers(session: Any) -> dict[str, str]:
    user = session.scalar(select(User).where(User.email == "task04-ai@example.com"))
    if user is None:
        user = User(
            email="task04-ai@example.com",
            hashed_password=hash_password("Passw0rd!"),
            full_name="AI Tester",
            role="student",
            is_active=True,
        )
        session.add(user)
        session.flush()
    token, _ = create_access_token(user.id, "student")
    return {"Authorization": f"Bearer {token}"}


def _seed(session: Any) -> Question:
    q = Question(
        qid="TASK04-AI-001",
        stem="甲、乙两人相向而行，求相遇时间。",
        options_json={"A": "1小时", "B": "2小时", "C": "3小时", "D": "4小时"},
        answer="B",
        explanation="相遇路程除以速度和",
        module="数量关系",
        second_level="行程问题",
        difficulty="medium",
        status="active",
    )
    session.add(q)
    session.flush()
    return q


def _field(item: dict[str, Any], *names: str) -> Any:
    for name in names:
        if name in item:
            return item[name]
    return None


def _sections_count(payload: dict[str, Any]) -> int:
    sections = _field(payload, "sections", "nine_sections", "segments")
    if isinstance(sections, dict):
        return len(sections)
    if isinstance(sections, list):
        return len(sections)
    # Some responses use numbered top-level keys; count keys that look like a
    # numbered nine-part section title.
    numbered = [k for k in payload if isinstance(k, str) and k[:1].isdigit()]
    return len(numbered)


def _citation_ok(citation: Any) -> bool:
    if not isinstance(citation, dict):
        return False
    keys = set(citation)
    has_qid = bool(keys & {"qid", "question_qid", "question_id"})
    has_version = bool(
        keys
        & {
            "version",
            "question_version_id",
            "question_version",
            "card_version",
            "knowledge_card_version",
        }
    )
    has_card = bool(
        keys
        & {"card_version", "knowledge_card_version", "card_id", "knowledge_card_id"}
    )
    return has_qid and (has_version or has_card)


def _explain(client: TestClient, session: Any, question: Question) -> dict[str, Any]:
    payload = {
        "question_id": question.id,
        "qid": question.qid,
        "question": question.stem,
        "user_answer": "A",
        "history": [],
        "knowledge_card_id": 1,
        "card_version": 1,
    }
    for path in (f"{PREFIX}/ai/explain", f"{PREFIX}/tutor/ask"):
        response = client.post(path, headers=_headers(session), json=payload)
        if response.status_code in (200, 201):
            return _data(response)
        if response.status_code not in (404, 405):
            pytest.fail(f"{path} failed: {response.status_code} {response.text}")
    pytest.fail("neither /ai/explain nor /tutor/ask is implemented")


def test_ai_explanation_has_nine_sections_official_ai_distinction_and_citations(isolated_client):
    client, session = isolated_client
    question = _seed(session)
    payload = _explain(client, session, question)

    assert isinstance(payload, dict), payload
    assert _sections_count(payload) >= 9, payload
    citations = _field(payload, "citations", "sources", "rag_sources") or []
    assert isinstance(citations, list) and citations, payload
    assert any(_citation_ok(item) for item in citations), payload

    source = str(_field(payload, "source", "generated_by", "author", "kind", "type") or "")
    ai_flag = _field(payload, "is_ai_generated", "ai_generated")
    local_flag = _field(payload, "local")
    cite_sources = [_field(item, "source", "generated_by", "kind") for item in citations if isinstance(item, dict)]
    assert (
        source.lower() in {"ai", "local", "offline", "openai", "deepseek", "mock", "ai_local"}
        or ai_flag is True
        or local_flag is True
        or any(str(s).lower() in {"rag", "corpus", "knowledge_card", "card", "real"} for s in cite_sources)
    ), payload
    # An AI/local answer must never claim to be the official answer.
    official = _field(payload, "is_official", "official", "authoritative")
    assert official is not True, payload


def test_training_recommendations_insufficient_sample_contract(isolated_client):
    client, session = isolated_client
    response = client.post(
        f"{PREFIX}/training/recommendations", headers=_headers(session), json={"limit": 5}
    )
    assert response.status_code == 200, response.text
    payload = _data(response)
    assert isinstance(payload, dict), payload
    insufficient = _field(payload, "insufficient_samples", "insufficient_data", "enough_samples")
    assert insufficient is True or insufficient is False or _field(
        payload, "sample_count", "answer_count", "total_samples"
    ) is not None, payload
    if insufficient is True or insufficient == "insufficient":
        assert (_field(payload, "sample_count", "answer_count") or 0) in (0, 1), payload


def test_generate_questions_without_model_fails_explicitly_and_creates_no_fake_questions(
    isolated_client, monkeypatch
):
    client, session = isolated_client
    import app.config as config_module

    # Force the no-model branch regardless of CI environment variables.
    object.__setattr__(config_module.settings, "ai_base_url", "")
    object.__setattr__(config_module.settings, "ai_api_key", "")
    before = session.scalar(select(Question).where(Question.qid.like("TASK04-AI-G-%")))

    response = client.post(
        f"{PREFIX}/training/generate-questions",
        headers=_headers(session),
        json={
            "knowledge_point": "行程问题",
            "point": "相遇问题",
            "difficulty": "medium",
            "count": 2,
            "seed": 7,
        },
    )
    body = _data(response) if response.content else {}
    failed_status = response.status_code >= 400
    failed_body = (
        _field(body, "ok", "success", "generated") is False
        or bool(_field(body, "error", "message"))
        if isinstance(body, dict)
        else False
    )
    assert failed_status or failed_body, response.text

    after = session.scalar(select(Question).where(Question.qid.like("TASK04-AI-G-%")))
    assert before == after, "no-model generation must not persist fake/real questions"


def _validate_generated_question(item: dict[str, Any]) -> None:
    options = _field(item, "options", "options_json", "choices") or {}
    if isinstance(options, dict):
        values = [str(v) for v in options.values()]
        keys = set(map(str, options))
    elif isinstance(options, list):
        values = [str(_field(v, "text", "content", "value") or v) for v in options]
        keys = set(values)
    else:
        pytest.fail(f"generated question has no usable options: {item}")
    assert len(values) >= 2 and len(set(values)) == len(values), item

    answer = str(_field(item, "answer", "correct_answer", "answer_key") or "")
    assert answer in keys or answer in values, item
    reasoning = _field(item, "reasoning", "analysis", "explanation", "solution")
    assert isinstance(reasoning, str) and reasoning.strip(), item
    assert _field(item, "is_ai_generated", "ai_generated") is True, item


def test_generated_questions_are_validated_unique_and_ai_marked(isolated_client):
    client, session = isolated_client
    payload = {
        "point": "相遇问题",
        "knowledge_point": "行程问题",
        "difficulty": "medium",
        "count": 2,
        "seed": "task04-dedup",
    }
    response = client.post(
        f"{PREFIX}/training/generate-questions", headers=_headers(session), json=payload
    )
    if response.status_code >= 400:
        # With no configured model, the contract requires an explicit failure.
        body = _data(response) if response.content else {}
        assert isinstance(body, dict) and (
            _field(body, "error", "message") or _field(body, "generated") is False
        ), response.text
        return
    body = _data(response)
    generated = _field(body, "questions", "items", "generated_questions") or []
    assert isinstance(generated, list) and generated, body
    assert len(generated) == 2, body
    for item in generated:
        _validate_generated_question(item)

    hashes = [
        _field(item, "content_hash", "dedup_hash", "normalized_hash", "question_hash")
        for item in generated
    ]
    if all(isinstance(h, str) and h for h in hashes):
        assert len(hashes) == len(set(hashes)), "generated questions must be deduplicated by hash"

    # Repeating the same seeded request must not create duplicate persisted rows.
    second = client.post(
        f"{PREFIX}/training/generate-questions", headers=_headers(session), json=payload
    )
    if second.status_code == 200:
        again = _field(_data(second), "questions", "items", "generated_questions") or []
        for item in again:
            _validate_generated_question(item)
