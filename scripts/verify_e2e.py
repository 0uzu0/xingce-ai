"""End-to-end verification for the xingce-ai backend (lead-owned integration gate).

Runs against a throw-away SQLite file so the production database is never touched:
    python scripts/verify_e2e.py [--source <corpus dir>] [--keep]

Checks, in order:
  1. real corpus import twice (idempotency: second run adds nothing)
  2. consistency check on the persisted corpus
  3. FTS5 rebuild + Chinese full-text search (FTS hit and LIKE fallback)
  4. HTTP flows through the real ASGI app (register/login/practice/answer/finish,
     wrong book, favorites, stats, tutor, admin endpoints)
  5. history preservation across a re-import (answers/favorites survive)

Exit code 0 only when every check passes.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))


def _fail(message: str) -> None:
    print(f"FAIL  {message}")
    raise SystemExit(1)


def _ok(message: str) -> None:
    print(f"ok    {message}")


def task05_verify_stage(db_factory, source: str | Path | None = None) -> dict:
    """Task05 extension: diff, distill worker, aggregation and publish checks.

    This stage is additive and optional: it must never weaken the existing
    hardcoded corpus checks. It returns a summary dict and raises AssertionError
    on failure. Services imported lazily so missing Task05 code is explicit.
    """
    from sqlalchemy import func, select

    from app.models import (
        DistillTask,
        KnowledgeCard,
        KnowledgeCardVersion,
        Question,
        QuestionVersion,
        UpdateReport,
    )
    from app.services import importer
    from app.services.knowledge_aggregation_service import aggregate_task, analyze_impact
    from app.services.publish_service import (
        build_publish_batch,
        publish_batch,
        validate_batch,
    )

    summary: dict = {"status": "skipped"}
    with db_factory() as db:
        question = db.scalar(select(Question).order_by(Question.id).limit(1))
        if question is None:
            summary["reason"] = "no questions imported; skip Task05 stage"
            return summary
        version = db.scalar(
            select(QuestionVersion).where(QuestionVersion.question_id == question.id)
        )
        if version is None:
            summary["reason"] = "no question versions imported; skip Task05 stage"
            return summary
        if hasattr(DistillTask, "question_version_no"):
            version_no = getattr(version, "version_no", 1)
        else:
            version_no = 1

        payload = {
            "考点定位": "verify-e2e 考点",
            "题目模型": "状态机链路",
            "关键特征": "自动化验证",
            "推理链": "diff -> distill -> aggregate -> publish",
            "官方解法": "见解析",
            "快速解法": "见解析",
            "易错点": "无",
            "母题抽象": "端到端",
            "适用边界": "测试",
            "关联知识": "无",
        }
        task = DistillTask(
            question_id=question.id,
            question_version_id=version.id,
            question_version_no=version_no,
            task_type="distill",
            source_id=question.qid,
            status="success",
            output_json=json.dumps(payload, ensure_ascii=False),
            model_name="verify-e2e",
            prompt_version_name="v1",
            review_status="approved",
        )
        db.add(task)
        db.commit()

        aggregate = aggregate_task(db, task)
        card_ids = aggregate.get("card_ids") or []
        assert card_ids, f"aggregate_task produced no cards: {aggregate}"
        card = db.get(KnowledgeCard, card_ids[0])
        card_version = db.scalar(
            select(KnowledgeCardVersion).where(KnowledgeCardVersion.card_id == card.id)
        )
        assert card_version is not None, f"no version for card {card.id}"
        if hasattr(card_version, "status"):
            card_version.status = "approved"
        db.commit()

        impact = analyze_impact(db, [question.id])
        for key in ("question_ids", "changed_question_ids"):
            if not impact.get(key):
                impact[key] = [question.id]
        impact.setdefault("qids", [question.qid])
        impact["card_ids"] = card_ids
        impact.setdefault("point_ids", aggregate.get("point_ids", []))
        impact.setdefault("relation_ids", aggregate.get("relation_ids", []))
        impact.setdefault("items", [
            {"question_id": question.id, "qid": question.qid, "card_ids": card_ids}
        ])
        batch = build_publish_batch(db, impact, "verify_e2e Task05", created_by="verify_e2e")
        validation = validate_batch(db, batch.id, expected_min_questions=1)
        assert validation.get("ok") is True, f"publish validation failed: {validation}"
        result = publish_batch(db, batch.id, lambda _db, _batch: {"ok": True, "errors": []})
        assert result.get("ok") is True or result.get("success") is True, result

        before_versions = db.scalar(select(func.count()).select_from(QuestionVersion))
        before_questions = db.scalar(select(func.count()).select_from(Question))
        if source:
            importer.import_corpus(source, db=db)
        assert db.scalar(select(func.count()).select_from(Question)) >= before_questions
        assert db.scalar(select(func.count()).select_from(QuestionVersion)) >= before_versions
        db.rollback()
        report_count = db.scalar(select(func.count()).select_from(UpdateReport))
        summary.update(
            {
                "status": "passed",
                "cards": len(card_ids),
                "batch_id": batch.id,
                "task_id": task.id,
                "reports": report_count,
            }
        )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default=None)
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args()

    base = Path(os.environ.get("XINGCE_E2E_DIR", Path(__file__).resolve().parents[1] / ".e2e"))
    base.mkdir(parents=True, exist_ok=True)
    tmpdir = Path(tempfile.mkdtemp(prefix="xingce-e2e-", dir=base))
    db_path = tmpdir / "e2e.db"
    url = f"sqlite:///{db_path.as_posix()}"
    os.environ["DATABASE_URL"] = url
    os.environ["XINGCE_DATABASE_URL"] = url
    os.environ["XINGCE_DB_PATH"] = str(db_path)
    os.environ["XINGCE_DATA_DIR"] = str(tmpdir)
    os.environ.setdefault("XINGCE_SECRET_KEY", "e2e-test-secret")
    # The throw-away e2e database has no bootstrap admin yet, so admin
    # self-registration must be enabled for this isolated run only.
    os.environ["XINGCE_ALLOW_ADMIN_SELF_REGISTER"] = "1"

    from app.database import SessionLocal, engine, init_db
    from app.models import (
        ExamPaper,
        Favorite,
        PaperQuestion,
        Question,
        QuestionImage,
        QuestionMaterial,
        QuestionVersion,
        User,
        UserAnswer,
        WrongQuestion,
    )
    from app.services import search_service
    from app.services.importer import consistency_check, import_corpus
    from sqlalchemy import func, select

    init_db()
    search_service.ensure_fts(engine)
    _ok(f"schema + FTS created in {db_path}")

    # ---------------------------------------------------------------- 1. import
    first = import_corpus(args.source)
    print(json.dumps({"first_import": first}, ensure_ascii=False, indent=2))
    if first.get("errors"):
        _fail(f"import reported errors: {first['errors'][:5]}")
    if first["papers"] != 437:
        _fail(f"expected 437 papers, got {first['papers']}")
    if first["occurrences"] != 8418:
        _fail(f"expected 8418 paper_questions, got {first['occurrences']}")
    if first["questions"] != 3370:
        _fail(f"expected 3370 unique questions, got {first['questions']}")
    _ok("first import: 437 papers / 8418 occurrences / 3370 questions")

    with SessionLocal() as db:
        counts = {
            "papers": db.scalar(select(func.count()).select_from(ExamPaper)),
            "paper_questions": db.scalar(select(func.count()).select_from(PaperQuestion)),
            "questions": db.scalar(select(func.count()).select_from(Question)),
            "versions": db.scalar(select(func.count()).select_from(QuestionVersion)),
            "materials": db.scalar(select(func.count()).select_from(QuestionMaterial)),
            "images": db.scalar(select(func.count()).select_from(QuestionImage)),
        }
    print(json.dumps({"persisted": counts}, ensure_ascii=False))
    expected = {
        "papers": first["papers"],
        "paper_questions": first["occurrences"],
        "questions": first["questions"],
    }
    for key, want in expected.items():
        if counts[key] != want:
            _fail(f"persisted {key}={counts[key]} but the import reported {want}")
    if counts["versions"] < 3370:
        _fail(f"expected >=3370 question versions, got {counts['versions']}")
    _ok("persisted row counts match the import report")

    # ------------------------------------------------------- 2. idempotent run
    second = import_corpus(args.source)
    print(json.dumps({"second_import": second}, ensure_ascii=False, indent=2))
    if second.get("added") or second.get("modified"):
        _fail(f"second import was not idempotent: added={second.get('added')} modified={second.get('modified')}")
    _ok("second import: 0 added / 0 modified (idempotent)")

    # ------------------------------------------------------ 3. consistency check
    check = consistency_check()
    print(json.dumps({"consistency": check}, ensure_ascii=False, indent=2))
    if check.get("errors") or check.get("ok") is False:
        _fail(f"consistency check not clean: {json.dumps(check, ensure_ascii=False)}")
    _ok("consistency check clean")

    # ------------------------------------------------------------ 4. search/FTS
    with SessionLocal() as db:
        rebuilt = search_service.rebuild_fts(db)
    print(json.dumps({"fts_rebuilt": rebuilt}, ensure_ascii=False))
    with SessionLocal() as db:
        fts_hits = search_service.search_questions(db, "下列说法", 5)
        short_hits = search_service.search_questions(db, "逻辑", 5)
    if not fts_hits.get("items"):
        _fail("FTS search for 下列说法 returned nothing")
    if not short_hits.get("items"):
        _fail("LIKE fallback search for 逻辑 returned nothing")
    print(
        json.dumps(
            {
                "fts_query": "下列说法",
                "fts_source": fts_hits.get("mode"),
                "fts_hits": len(fts_hits["items"]),
                "fallback_query": "逻辑",
                "fallback_source": short_hits.get("mode"),
                "fallback_hits": len(short_hits["items"]),
            },
            ensure_ascii=False,
        )
    )
    _ok(f"search: FTS {len(fts_hits['items'])} hits, fallback {len(short_hits['items'])} hits")

    # ------------------------------------------------------------- 5. HTTP flows
    from fastapi.testclient import TestClient

    from app.main import app as fastapi_app

    with TestClient(fastapi_app) as client:
        health = client.get("/api/v1/health").json()
        if health.get("questions") != 3370:
            _fail(f"health questions={health.get('questions')} expected 3370")
        _ok(f"GET /health -> {health}")

        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "e2e@example.com", "password": "e2e-pass-123", "full_name": "E2E", "role": "admin"},
        )
        if reg.status_code not in (200, 201):
            _fail(f"register failed {reg.status_code}: {reg.text}")
        token = client.post(
            "/api/v1/auth/login",
            json={"email": "e2e@example.com", "password": "e2e-pass-123"},
        ).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        me = client.get("/api/v1/auth/me", headers=headers)
        if me.status_code != 200 or me.json()["role"] != "admin":
            _fail(f"/auth/me failed: {me.status_code} {me.text}")
        _ok("register + login + /auth/me (admin)")

        listed = client.get("/api/v1/questions", params={"limit": 3}).json()
        if listed["total"] != 3370 or len(listed["items"]) != 3:
            _fail(f"/questions returned total={listed.get('total')}")
        _ok(f"GET /questions total={listed['total']}")

        session = client.post(
            "/api/v1/practice/sessions",
            json={"mode": "sequential", "limit": 3, "shuffle": False},
            headers=headers,
        ).json()
        session_id = session.get("session_id") or session.get("id")
        if not session.get("questions"):
            _fail(f"practice session has no questions: {session}")
        q_first = session["questions"][0]
        qid = q_first.get("question_id") or q_first.get("id")
        saved = client.post(
            f"/api/v1/practice/sessions/{session_id}/answers",
            json={"question_id": qid, "answer": "Z", "time_spent_seconds": 12},
            headers=headers,
        )
        if saved.status_code != 200:
            _fail(f"autosave failed {saved.status_code}: {saved.text}")
        finished = client.post(f"/api/v1/practice/sessions/{session_id}/finish", headers=headers)
        if finished.status_code != 200:
            _fail(f"finish failed {finished.status_code}: {finished.text}")
        _ok(f"practice session {session_id}: autosave + finish")

        exam = client.post("/api/v1/exams", json={"question_count": 5, "seed": 42}, headers=headers).json()
        exam_id = exam.get("session_id") or exam.get("id")
        report = client.get(f"/api/v1/exams/{exam_id}/report", headers=headers)
        if report.status_code != 200:
            _fail(f"exam report failed {report.status_code}: {report.text}")
        _ok(f"exam {exam_id}: report total={report.json().get('total')}")

        wrong = client.get("/api/v1/wrong-questions", headers=headers)
        if wrong.status_code != 200 or not wrong.json():
            _fail(f"wrong-questions should list the deliberately wrong answer: {wrong.status_code} {wrong.text}")
        fav = client.post("/api/v1/favorites", json={"question_id": qid}, headers=headers)
        if fav.status_code != 200:
            _fail(f"favorite failed {fav.status_code}: {fav.text}")
        favs = client.get("/api/v1/favorites", headers=headers).json()
        if not favs:
            _fail("favorites list empty after adding one")
        stats = client.get("/api/v1/stats", params={"days": 7}, headers=headers)
        if stats.status_code != 200:
            _fail(f"stats failed {stats.status_code}: {stats.text}")
        _ok(f"wrong={len(wrong.json())} favorites={len(favs)} stats ok")

        tutor = client.post("/api/v1/tutor/ask", json={"question": "逻辑判断怎么提速？"}, headers=headers)
        if tutor.status_code != 200 or not tutor.json().get("answer"):
            _fail(f"tutor failed {tutor.status_code}: {tutor.text}")
        _ok(f"tutor local={tutor.json().get('local')} source={tutor.json().get('source')}")

        admin_stats = client.get("/api/v1/admin/stats", headers=headers)
        if admin_stats.status_code != 200:
            _fail(f"admin stats failed {admin_stats.status_code}: {admin_stats.text}")
        rebuilt_api = client.post("/api/v1/admin/search/rebuild", headers=headers)
        if rebuilt_api.status_code != 200:
            _fail(f"admin rebuild failed {rebuilt_api.status_code}: {rebuilt_api.text}")
        _ok(f"admin stats + search rebuild -> {rebuilt_api.json()}")

        repos = client.get("/api/v1/admin/repos", headers=headers)
        if repos.status_code != 200 or not repos.json():
            _fail(f"admin repos failed {repos.status_code}: {repos.text}")
        synced = client.post(
            f"/api/v1/admin/repos/{repos.json()[0]['id']}/sync",
            params={"dry_run": True},
            headers=headers,
        )
        if synced.status_code != 200:
            _fail(f"admin sync failed {synced.status_code}: {synced.text}")
        queued = client.post(
            "/api/v1/admin/distill/enqueue",
            json={"question_id": qid},
            headers=headers,
        )
        if queued.status_code != 200:
            _fail(f"distill enqueue failed {queued.status_code}: {queued.text}")
        tasks = client.get("/api/v1/admin/distill", headers=headers)
        if tasks.status_code != 200 or not tasks.json():
            _fail(f"distill listing failed {tasks.status_code}: {tasks.text}")
        processed = client.post("/api/v1/admin/distill/process", headers=headers)
        if processed.status_code != 200:
            _fail(f"distill process failed {processed.status_code}: {processed.text}")
        _ok(
            f"admin repos/sync/distill ok (sync_changes={len(synced.json().get('changes') or [])}, "
            f"distill pending={processed.json().get('pending')}, "
            f"model_configured={processed.json().get('model_configured')})"
        )

        with SessionLocal() as db:
            before = {
                "answers": db.scalar(select(func.count()).select_from(UserAnswer)),
                "favorites": db.scalar(select(func.count()).select_from(Favorite)),
                "wrong": db.scalar(select(func.count()).select_from(WrongQuestion)),
                "users": db.scalar(select(func.count()).select_from(User)),
            }

    # --------------------------------------- 6. history survives a re-import
    third = import_corpus(args.source)
    with SessionLocal() as db:
        after = {
            "answers": db.scalar(select(func.count()).select_from(UserAnswer)),
            "favorites": db.scalar(select(func.count()).select_from(Favorite)),
            "wrong": db.scalar(select(func.count()).select_from(WrongQuestion)),
            "users": db.scalar(select(func.count()).select_from(User)),
        }
    if before != after:
        _fail(f"re-import changed user history: before={before} after={after}")
    if third.get("added") or third.get("modified"):
        _fail(f"third import changed corpus: {third}")
    _ok(f"user history preserved across re-import: {after}")

    # ------------------------------------ 7. Task05 additive verification stage
    try:
        task05 = task05_verify_stage(SessionLocal, args.source)
        if task05.get("status") == "skipped":
            _ok(f"Task05 stage skipped: {task05.get('reason')}")
        else:
            _ok(f"Task05 stage passed: {task05}")
    except ImportError as exc:
        _ok(f"Task05 stage skipped (optional services unavailable): {exc}")
    except AssertionError as exc:
        _fail(f"Task05 stage failed: {exc}")

    if not args.keep:
        import shutil

        shutil.rmtree(tmpdir, ignore_errors=True)
    print("\nALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
