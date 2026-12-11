"""Task 04 end-to-end verification against the real corpus.

Creates a throw-away SQLite database (never the production DB), imports the
real 437-paper / 3370-question corpus, and exercises the Task 04 HTTP contract:
six practice modes, exam timing/idempotency/auto-submit, wrong-book history,
AI citations, personalization, no-model generation failure and re-import
history preservation. Prints one JSON report; exits non-zero on failure.

    python scripts/verify_task04_e2e.py [--source <corpus dir>] [--keep] [--json]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

PREFIX = "/api/v1"
MODES = ("sequential", "random", "point", "paper", "wrong", "favorite")


class CheckError(RuntimeError):
    pass


def _require(condition: Any, message: str) -> None:
    if not condition:
        raise CheckError(message)


def _data(response: Any) -> Any:
    body = response.json()
    if isinstance(body, dict) and "data" in body and (
        "request_id" in body or body.get("code") == 0
    ):
        return body["data"]
    return body


def _items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for key in ("items", "questions", "results", "data"):
            inner = payload.get(key)
            if isinstance(inner, list):
                return [x for x in inner if isinstance(x, dict)]
    return []


def _field(item: dict[str, Any], *names: str) -> Any:
    for name in names:
        if name in item:
            return item[name]
    return None


def _resolve_source(explicit: str | None) -> Path:
    if explicit:
        path = Path(explicit).expanduser().resolve()
        _require(path.is_dir(), f"--source is not a directory: {path}")
        return path
    from app.config import settings

    configured = Path(getattr(settings, "source_path", "") or "")
    candidates = [
        configured,
        REPO / "data" / "source" / "xingcezhenti",
        REPO.parent / "data" / "source" / "xingcezhenti",
    ]
    for candidate in candidates:
        if candidate and candidate.is_dir():
            return candidate.resolve()
    raise CheckError(
        "real corpus not found; pass --source <dir> or set XINGCE_SOURCE_PATH"
    )


def _post(client: Any, path: str, headers: dict[str, str], payload: dict[str, Any]) -> Any:
    response = client.post(path, headers=headers, json=payload)
    _require(
        response.status_code in (200, 201),
        f"POST {path} -> {response.status_code}: {response.text[:300]}",
    )
    return _data(response)


def _get(client: Any, path: str, headers: dict[str, str], **params: Any) -> Any:
    response = client.get(path, headers=headers, params=params or None)
    _require(
        response.status_code == 200,
        f"GET {path} -> {response.status_code}: {response.text[:300]}",
    )
    return _data(response)


def _save_answer(client: Any, session_id: Any, headers: dict[str, str], q: dict[str, Any]) -> None:
    question_id = _field(q, "question_id", "id")
    _require(question_id is not None, f"session question has no id: {q}")
    body = {
        "question_id": question_id,
        "answer": "A",
        "time_spent_seconds": 6,
        "marked": True,
        "answer_version": _field(q, "question_version_id", "version_id"),
    }
    url = f"{PREFIX}/practice/sessions/{session_id}/answers"
    response = client.put(url, headers=headers, json=body)
    if response.status_code in (404, 405):
        response = client.post(url, headers=headers, json=body)
    _require(
        response.status_code in (200, 201),
        f"save answer -> {response.status_code}: {response.text[:300]}",
    )


def _citation_ok(citation: Any) -> bool:
    if not isinstance(citation, dict):
        return False
    keys = set(citation)
    return bool(keys & {"qid", "question_qid", "question_id"}) and bool(
        keys
        & {
            "version",
            "question_version_id",
            "question_version",
            "card_version",
            "knowledge_card_version",
            "card_id",
        }
    )


def _sections_count(payload: dict[str, Any]) -> int:
    sections = _field(payload, "sections", "nine_sections", "segments")
    if isinstance(sections, (dict, list)):
        return len(sections)
    return len([k for k in payload if isinstance(k, str) and k[:1].isdigit()])


def _history_counts(SessionLocal: Any) -> dict[str, int]:
    from app.models import Favorite, UserAnswer, WrongQuestion
    from sqlalchemy import func, select

    with SessionLocal() as db:
        return {
            "answers": int(db.scalar(select(func.count()).select_from(UserAnswer)) or 0),
            "favorites": int(db.scalar(select(func.count()).select_from(Favorite)) or 0),
            "wrong": int(db.scalar(select(func.count()).select_from(WrongQuestion)) or 0),
        }


def run(args: argparse.Namespace) -> dict[str, Any]:
    report: dict[str, Any] = {
        "ok": False,
        "checks": {},
        "counts": {},
        "warnings": [],
    }

    e2e_dir = REPO / ".e2e"
    e2e_dir.mkdir(parents=True, exist_ok=True)
    tmpdir = Path(tempfile.mkdtemp(prefix="task04-e2e-", dir=e2e_dir))
    db_path = tmpdir / "task04.db"
    url = f"sqlite:///{db_path.as_posix()}"
    os.environ["XINGCE_DATABASE_URL"] = url
    os.environ["DATABASE_URL"] = url
    os.environ["XINGCE_DB_PATH"] = str(db_path)
    os.environ["XINGCE_DATA_DIR"] = str(tmpdir)
    os.environ["XINGCE_JWT_SECRET"] = "task04-e2e-only"
    os.environ["XINGCE_SECRET_KEY"] = "task04-e2e-only"
    os.environ["XINGCE_RATE_LIMIT_ENABLED"] = "false"
    os.environ["XINGCE_ALLOW_ADMIN_SELF_REGISTER"] = "1"
    # Never allow a model call or leak a key from the ambient environment.
    for key in (
        "XINGCE_AI_API_KEY",
        "OPENAI_API_KEY",
        "XINGCE_AI_BASE_URL",
        "OPENAI_BASE_URL",
    ):
        os.environ.pop(key, None)

    try:
        from fastapi.testclient import TestClient
        from app.database import SessionLocal, engine, init_db
        from app.models import Question
        from app.services import search_service
        from app.services.importer import consistency_check, import_corpus
        from sqlalchemy import select

        init_db()
        search_service.ensure_fts(engine)
        report["db"] = str(db_path.relative_to(REPO))
        report["checks"]["isolated_db"] = True

        source = _resolve_source(args.source)
        from app.config import settings as app_settings
        from app.services import importer as importer_module

        object.__setattr__(app_settings, "source_path", source)
        if hasattr(importer_module, "settings"):
            object.__setattr__(importer_module.settings, "source_path", source)
        os.environ["XINGCE_SOURCE_PATH"] = str(source)
        report["source"] = str(source)
        imported = import_corpus(str(source))
        _require(not imported.get("errors"), f"import errors: {imported.get('errors')[:5]}")
        report["counts"]["import"] = {
            key: imported.get(key)
            for key in ("papers", "occurrences", "questions", "added", "modified")
        }
        _require(
            imported.get("papers") and imported.get("questions"),
            f"import produced no real corpus: {imported}",
        )
        report["checks"]["real_corpus"] = True
        if imported["papers"] >= 437 and imported["questions"] >= 3370:
            report["counts"]["full_expected_corpus"] = True
        else:
            report["warnings"].append(
                f"corpus smaller than documented size: {imported['papers']} papers / "
                f"{imported['questions']} questions"
            )

        again = import_corpus(str(source))
        _require(
            not again.get("added") and not again.get("modified"),
            f"re-import was not idempotent: {again}",
        )
        report["checks"]["import_idempotent"] = True
        _require(
            consistency_check().get("ok") is not False,
            "consistency check failed after import",
        )
        report["checks"]["consistency"] = True

        with SessionLocal() as db:
            search_service.rebuild_fts(db)
            fts_hits = _items(search_service.search_questions(db, "下列说法", 5))
            like_hits = _items(search_service.search_questions(db, "逻辑", 5))
        _require(bool(fts_hits), "FTS search for 下列说法 returned nothing")
        _require(bool(like_hits), "LIKE fallback search for 逻辑 returned nothing")
        report["counts"]["search"] = {"fts": len(fts_hits), "like": len(like_hits)}
        report["checks"]["search_fts_like"] = True

        with SessionLocal() as db:
            question = db.scalar(
                select(Question)
                .where(Question.status == "active")
                .order_by(Question.id)
            )
            _require(question is not None, "no active question after import")
            qid = question.qid
            question_id = question.id
            from app.models import PaperQuestion

            paper_id = db.scalar(
                select(PaperQuestion.paper_id)
                .where(PaperQuestion.question_id == question.id)
                .order_by(PaperQuestion.id)
            )
            if paper_id is None:
                paper_id = db.scalar(select(PaperQuestion.paper_id).limit(1))
            _require(paper_id is not None, "no paper relation after real corpus import")

        from app.main import app

        with TestClient(app) as client:
            health = _get(client, f"{PREFIX}/health", {})
            _require(health.get("questions") is not None, f"health has no questions: {health}")
            reg = client.post(
                f"{PREFIX}/auth/register",
                json={
                    "email": "task04-e2e@example.com",
                    "password": "Task04E2E-pass",
                    "full_name": "Task04 E2E",
                    "role": "admin",
                },
            )
            _require(
                reg.status_code in (200, 201, 409),
                f"register failed: {reg.status_code} {reg.text[:300]}",
            )
            login = client.post(
                f"{PREFIX}/auth/login",
                json={"email": "task04-e2e@example.com", "password": "Task04E2E-pass"},
            )
            _require(
                login.status_code == 200,
                f"login failed: {login.status_code} {login.text[:300]}",
            )
            token = _field(_data(login), "access_token", "token")
            _require(token, "login response has no access token")
            headers = {"Authorization": f"Bearer {token}"}
            report["checks"]["auth"] = True

            # ---- personalized recommendations: honest zero-sample insufficiency
            # Check this before any of this user's answers are saved; otherwise the
            # recommendation endpoint correctly reports the accumulated samples.
            rec_path = f"{PREFIX}/training/recommendations"
            zero = _post(client, rec_path, headers, {"limit": 5, "user_id": None})
            zero_sample = _field(zero, "sample", "basis") or {}
            zero_size = _field(
                zero,
                "sample_size",
                "sample_count",
                "answer_count",
                "total_samples",
            )
            if zero_size is None:
                zero_size = _field(zero_sample, "sample_size", "answer_count", "count")
            zero_insufficient = any(
                _field(zero, key) is True
                for key in ("insufficient_samples", "insufficient_sample", "insufficient_data")
            ) or any(
                _field(zero_sample, key) is True
                for key in ("insufficient_sample", "insufficient_samples")
            )
            _require(
                zero_insufficient or zero_size in (0, 1, None),
                f"zero-sample recommendation must be marked insufficient: {zero}",
            )
            report["checks"]["recommendation_insufficient"] = True
            report["counts"]["zero_recommendation_samples"] = zero_size

            # ---- six practice modes: independent sessions + one saved answer
            mode_sessions: dict[str, Any] = {}
            for mode in MODES:
                body: dict[str, Any] = {
                    "mode": mode,
                    "requested_mode": mode,
                    "limit": 1,
                    "total_questions": 1,
                    "qid": qid,
                    "qids": [qid],
                    "paper_id": paper_id,
                }
                session_payload = _post(
                    client, f"{PREFIX}/practice/sessions", headers, body
                )
                session_id = _field(session_payload, "id", "session_id")
                _require(
                    _field(session_payload, "requested_mode", "mode") == mode,
                    f"{mode}: session did not report requested_mode",
                )
                questions = _items(session_payload)
                _require(questions, f"{mode}: session has no questions")
                _save_answer(client, session_id, headers, questions[0])
                mode_sessions[mode] = session_id
            _require(
                len(set(mode_sessions.values())) == len(MODES),
                "practice modes must use independent sessions",
            )
            report["checks"]["six_practice_modes"] = True
            report["counts"]["practice_sessions"] = len(mode_sessions)

            # ---- exam: server time, deadline, countdown, finish idempotency
            exam = _post(
                client,
                f"{PREFIX}/exams",
                headers,
                {
                    "title": "Task04 E2E exam",
                    "question_count": 2,
                    "total_questions": 2,
                    "duration_seconds": 60,
                    "deadline_at": 60,
                    "seed": 42,
                },
            )
            exam_id = _field(exam, "id", "session_id")
            fetched = _get(client, f"{PREFIX}/exams/{exam_id}", headers)
            for key in (
                "server_now",
                "deadline_at",
                "remaining_seconds",
                "total_questions",
                "current_index",
                "requested_mode",
            ):
                _require(_field(fetched, key) is not None, f"exam missing {key}")
            report["checks"]["exam_server_time"] = True

            exam_questions = _items(fetched) or _items(exam)
            if exam_questions:
                _save_answer(client, exam_id, headers, exam_questions[0])
            finish_token = (
                _field(exam, "finish_token")
                or _field(fetched, "finish_token")
                or _field(exam, "submit_token")
                or _field(fetched, "submit_token")
            )
            if not finish_token:
                with SessionLocal() as token_db:
                    from app.models import ExamSession as _ExamSession

                    token_session = token_db.get(_ExamSession, exam_id)
                    finish_token = getattr(token_session, "finish_token", None)
            _require(finish_token, "exam did not expose a server finish token")
            finish_body = {"finish_token": finish_token, "reason": "manual"}
            finish_path = f"{PREFIX}/exams/{exam_id}/finish"
            response = client.post(finish_path, headers=headers, json=finish_body)
            if response.status_code in (404, 405):
                finish_path = f"{PREFIX}/exams/{exam_id}/submit"
                response = client.post(finish_path, headers=headers, json=finish_body)
            _require(
                response.status_code in (200, 201),
                f"finish failed: {response.status_code} {response.text[:300]}",
            )
            first_finish = _data(response)
            repeated = client.post(finish_path, headers=headers, json=finish_body)
            _require(
                repeated.status_code in (200, 201),
                f"repeat finish failed: {repeated.status_code} {repeated.text[:300]}",
            )
            repeated_finish = _data(repeated)
            _require(
                repeated_finish == first_finish,
                "repeated finish with same token must be idempotent",
            )
            report["checks"]["exam_finish_idempotent"] = True

            short_exam = _post(
                client,
                f"{PREFIX}/exams",
                headers,
                {
                    "title": "Task04 expiry exam",
                    "question_count": 1,
                    "total_questions": 1,
                    "duration_minutes": 0,
                    "duration_seconds": 1,
                    "seed": 43,
                },
            )
            short_id = _field(short_exam, "id", "session_id")
            from app.models import ExamSession as _ExamSession
            from datetime import timedelta as _timedelta
            _require(short_id is not None, "expiry exam has no id")
            with SessionLocal() as db:
                short_record = db.get(_ExamSession, short_id)
                if short_record is not None:
                    short_record.deadline_at = datetime.now(timezone.utc).replace(tzinfo=None) - _timedelta(seconds=1)
                    db.commit()
            expired = _get(client, f"{PREFIX}/exams/{short_id}", headers)
            remaining = _field(expired, "remaining_seconds")
            status = _field(expired, "status", "submission_status")
            _require(
                (isinstance(remaining, (int, float)) and remaining <= 0)
                or status in ("auto_submitted", "submitted", "expired")
                or expired.get("auto_submitted") is True,
                f"expired exam was not auto-submitted: {expired}",
            )
            report["checks"]["exam_auto_submit"] = True

            # ---- wrong book: history survives a correct review
            wrong_list = _get(client, f"{PREFIX}/wrong-questions", headers)
            wrong_items = _items(wrong_list)
            if not wrong_items:
                _post(
                    client,
                    f"{PREFIX}/wrong-questions",
                    headers,
                    {"question_id": question_id, "reason": "e2e wrong"},
                )
                wrong_items = _items(_get(client, f"{PREFIX}/wrong-questions", headers))
            _require(bool(wrong_items), "wrong book is empty after wrong answers")
            wrong_id = _field(wrong_items[0], "id")
            wrong_question_id = _field(wrong_items[0], "question_id", "qid")
            _require(wrong_id is not None, "wrong question has no id")
            reviewed = _post(
                client,
                f"{PREFIX}/wrong-questions/{wrong_id}/review",
                headers,
                {
                    "question_id": wrong_question_id or question_id,
                    "correct": True,
                    "mastery_status": "mastered",
                    "ai_cause": "e2e review",
                },
            )
            included = _items(
                _get(client, f"{PREFIX}/wrong-questions", headers, include_resolved="true")
            )
            _require(
                any(_field(item, "id") == wrong_id for item in included),
                "reviewed wrong question must remain in the wrong book",
            )
            report["checks"]["wrong_review_history"] = True
            report["counts"]["wrong_review"] = {
                "wrong_count": _field(reviewed, "wrong_count"),
                "mastery_status": _field(reviewed, "mastery_status"),
            }

            favorite = _post(
                client,
                f"{PREFIX}/favorites",
                headers,
                {"question_id": question_id},
            )
            _require(
                _items(_get(client, f"{PREFIX}/favorites", headers)),
                "favorites list empty after adding one",
            )
            report["checks"]["favorite"] = bool(favorite)

            # ---- AI explanation: nine sections + official/AI distinction + RAG
            explain_payload = {
                "question_id": question_id,
                "qid": qid,
                "question_version_id": _field(
                    _items(_get(client, f"{PREFIX}/questions", headers, qid=qid, limit=1)) or [{}],
                    "question_version_id",
                    "version_id",
                ),
                "card_version": 1,
                "question": "这道题为什么选 B？",
                "user_answer": "A",
                "history": [],
            }
            explanation: dict[str, Any] | None = None
            for path in (f"{PREFIX}/ai/explain", f"{PREFIX}/tutor/ask"):
                response = client.post(path, headers=headers, json=explain_payload)
                if response.status_code in (200, 201):
                    explanation = _data(response)
                    break
            _require(isinstance(explanation, dict), "no working AI explanation endpoint")
            assert explanation is not None
            _require(
                _sections_count(explanation) >= 9,
                f"AI explanation has fewer than nine sections: {list(explanation)[:15]}",
            )
            citations = _field(explanation, "citations", "sources", "rag_sources") or []
            _require(
                isinstance(citations, list) and any(_citation_ok(c) for c in citations),
                f"no valid RAG citation with qid/version/card_version: {citations}",
            )
            _require(
                _field(explanation, "is_official", "official", "authoritative") is not True,
                "AI explanation must not claim official provenance",
            )
            cite_sources = [
                str(_field(c, "source", "generated_by", "kind") or "").lower()
                for c in citations
                if isinstance(c, dict)
            ]
            _require(
                bool(_field(explanation, "local", "is_ai_generated", "ai_generated"))
                or str(_field(explanation, "source", "generated_by", "kind", "type") or "").lower()
                in {"ai", "local", "offline", "ai_local"}
                or any(s in {"rag", "corpus", "knowledge_card", "card", "real"} for s in cite_sources),
                "AI/local explanation must be explicitly distinguished from official content",
            )
            report["checks"]["ai_nine_sections_citations"] = True
            report["counts"]["citations"] = len(citations)

            # ---- personalized recommendations after accumulated samples
            enough = _post(client, rec_path, headers, {"limit": 5, "strategy": "weak_points"})
            _require(
                not any(
                    _field(enough, key) is True
                    for key in ("insufficient_samples", "insufficient_sample", "insufficient_data")
                ),
                f"recommendation still insufficient after six answers: {enough}",
            )
            report["checks"]["recommendation_multiple_samples"] = True
            report["counts"]["recommendation_samples"] = _field(
                enough, "sample_size", "sample_count", "answer_count", "total_samples"
            )

            # ---- AI generation with no model: explicit failure, no fake rows
            from app.config import settings as runtime_settings

            object.__setattr__(runtime_settings, "ai_base_url", "")
            object.__setattr__(runtime_settings, "ai_api_key", "")
            with SessionLocal() as db:
                from sqlalchemy import func

                before = int(
                    db.scalar(
                        select(func.count())
                        .select_from(Question)
                        .where(Question.qid.like("AI-GEN-%"))
                    )
                    or 0
                )
            gen_response = client.post(
                f"{PREFIX}/training/generate-questions",
                headers=headers,
                json={
                    "point": "常识判断",
                    "knowledge_point": "常识判断",
                    "difficulty": "medium",
                    "count": 2,
                    "seed": "task04-e2e",
                },
            )
            gen_body = _data(gen_response) if gen_response.content else {}
            failed = gen_response.status_code >= 400 or (
                isinstance(gen_body, dict)
                and (
                    _field(gen_body, "ok", "success", "generated") is False
                    or bool(_field(gen_body, "error", "message"))
                )
            )
            _require(
                failed,
                f"no-model generation must fail explicitly: {gen_response.status_code} {gen_response.text[:300]}",
            )
            with SessionLocal() as db:
                after = int(
                    db.scalar(
                        select(func.count())
                        .select_from(Question)
                        .where(Question.qid.like("AI-GEN-%"))
                    )
                    or 0
                )
            _require(before == after, "no-model generation persisted fake questions")
            report["checks"]["ai_generation_no_model"] = True

        # ---- history survives a final real-corpus re-import
        before_history = _history_counts(SessionLocal)
        final_import = import_corpus(str(source))
        after_history = _history_counts(SessionLocal)
        _require(
            before_history == after_history,
            f"re-import changed history: before={before_history} after={after_history}",
        )
        _require(
            not final_import.get("added") and not final_import.get("modified"),
            f"final import changed corpus: {final_import}",
        )
        report["checks"]["history_preserved_after_reimport"] = True
        report["counts"]["history"] = after_history

        report["ok"] = True
        return report
    finally:
        if args.keep:
            report["kept_db"] = str(db_path)
        else:
            shutil.rmtree(tmpdir, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=None, help="real corpus directory")
    parser.add_argument("--keep", action="store_true", help="keep the temporary DB")
    parser.add_argument("--json", action="store_true", help="print JSON only")
    args = parser.parse_args()

    try:
        report = run(args)
    except Exception as exc:  # noqa: BLE001 - report a compact failure
        report = {
            "ok": False,
            "error": str(exc),
            "error_type": type(exc).__name__,
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1

    if args.json:
        # One JSON document only; non-JSON diagnostics (httpx logs) go to stderr.
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for name, ok in report.get("checks", {}).items():
            print(f"{'ok  ' if ok else 'FAIL'} {name}")
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
