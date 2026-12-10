"""Thin HTTP routers; each endpoint delegates to a service/repository."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.deps import AdminUser, CurrentUser, DbSession
from app.errors import BadRequestError, NotFoundError, UnauthorizedError
from app.models import GithubRepository, User
from app.repositories.question_repository import QuestionRepository
from app import serialization as serialize
from app.schemas import (
    AdminStatsOut,
    AnswerOut,
    AnswerRequest,
    CreateRequest,
    DistillEnqueueRequest,
    DistillTaskOut,
    ExamGenerateRequest,
    ExamOut,
    ExamReportOut,
    FavoriteOut,
    HealthOut,
    KnowledgeCardCreate,
    KnowledgeCardOut,
    KnowledgePointCreate,
    KnowledgePointOut,
    KnowledgeRelationCreate,
    KnowledgeRelationOut,
    LoginRequest,
    MessageOut,
    RegisterRequest,
    RepoOut,
    ReviewRequest,
    SyncReportOut,
    SyncRequest,
    TokenOut,
    TutorRequest,
    TutorOut,
    UserOut,
    WrongQuestionOut,
)
from app.services import auth_service, github_service, knowledge_service, practice_service
from app.services import review_service, search_service, stats_service
from app.services.ai_service import enqueue_task, process_pending, tutor_reply
from app.services.distill_service import list_tasks

router = APIRouter()

Db = DbSession
UserDep = CurrentUser
AdminDep = AdminUser


AnnotatedInt = int


@router.get("/health", response_model=HealthOut, tags=["system"])
def health(db: Db):
    counts = QuestionRepository(db).counts()
    return {"status": "ok", "questions": counts["questions"], "papers": counts["papers"]}


@router.post("/auth/register", response_model=UserOut, tags=["auth"])
def register(payload: RegisterRequest, db: Db):
    from app.errors import BadRequestError, ConflictError

    try:
        return auth_service.register_user(
            db, payload.email, payload.password, payload.full_name, payload.role
        )
    except auth_service.AuthError as exc:
        message = str(exc)
        if message == "Email already registered":
            raise ConflictError(message) from exc
        raise BadRequestError(message) from exc


@router.post("/auth/login", response_model=TokenOut, tags=["auth"])
def login(payload: LoginRequest, db: Db):
    try:
        user = auth_service.authenticate_user(db, payload.email, payload.password)
    except auth_service.AuthError as exc:
        raise UnauthorizedError(str(exc)) from exc
    return auth_service.make_token_response(user)


@router.get("/auth/me", response_model=UserOut, tags=["auth"])
def me(user: UserDep):
    return user


@router.get("/questions", tags=["questions"])
def questions(
    db: Db,
    q: str | None = None,
    module: str | None = None,
    second_level: str | None = None,
    qid: str | None = None,
    limit: AnnotatedInt = Query(20, ge=1, le=200),
    offset: AnnotatedInt = Query(0, ge=0),
):
    rows, total = QuestionRepository(db).list_questions(
        q, module, second_level, qid, limit, offset
    )
    return {
        "total": total,
        "items": [serialize.question_payload(row) for row in rows],
    }


@router.get("/search", tags=["search"])
def search(db: Db, q: str = "", limit: AnnotatedInt = Query(20, ge=1, le=200)):
    return search_service.search_questions(db, q, limit)


@router.post("/practice/sessions", response_model=ExamOut, tags=["practice"])
def start_practice(payload: CreateRequest, db: Db, user: UserDep):
    session = practice_service.start_practice(db, user.id, payload)
    return serialize.session_payload(db, session)


@router.get("/practice/sessions/{session_id}", response_model=ExamOut, tags=["practice"])
def get_practice_session(session_id: int, db: Db, user: UserDep):
    return serialize.session_payload(
        db, practice_service.get_session(db, session_id, user.id)
    )


@router.post("/practice/sessions/{session_id}/answers", response_model=AnswerOut, tags=["practice"])
def autosave(session_id: int, payload: AnswerRequest, db: Db, user: UserDep):
    return practice_service.autosave_answer(
        db, user.id, session_id, payload.question_id, payload.answer
    )


@router.post("/practice/sessions/{session_id}/finish", response_model=ExamOut, tags=["practice"])
def finish_practice(session_id: int, db: Db, user: UserDep):
    return serialize.session_payload(
        db, practice_service.finish_practice(db, user.id, session_id)
    )


@router.post("/exams", response_model=ExamOut, tags=["exams"])
def create_exam(payload: ExamGenerateRequest, db: Db, user: UserDep):
    session = practice_service.create_exam(db, user.id, payload)
    return serialize.session_payload(db, session)


@router.post("/exams/{session_id}/finish", response_model=ExamOut, tags=["exams"])
def finish_exam(session_id: int, db: Db, user: UserDep):
    return serialize.session_payload(
        db, practice_service.finish_practice(db, user.id, session_id)
    )


@router.get("/exams/{session_id}/report", response_model=ExamReportOut, tags=["exams"])
def exam_report(session_id: int, db: Db, user: UserDep):
    return practice_service.build_exam_report(db, user.id, session_id)


@router.get("/wrong-questions", tags=["review"])
def wrong_questions(db: Db, user: UserDep, include_resolved: bool = False):
    return serialize.wrong_payloads(review_service.list_wrong(db, user.id, include_resolved))


@router.post("/wrong-questions", tags=["review"])
def add_wrong(payload: ReviewRequest, db: Db, user: UserDep):
    row = review_service.record_wrong(db, user.id, payload.question_id, payload.reason)
    return serialize.wrong_payload(row)


@router.get("/wrong-questions/review", tags=["review"])
def review_queue(db: Db, user: UserDep, limit: int = 20):
    return review_service.review_queue(db, user.id, limit)


@router.post("/wrong-questions/{wrong_id}/review", tags=["review"])
def mark_reviewed(wrong_id: int, db: Db, user: UserDep):
    return serialize.wrong_payload(review_service.mark_reviewed(db, user.id, wrong_id))


@router.get("/favorites", tags=["favorites"])
def favorites(db: Db, user: UserDep):
    return serialize.favorite_payloads(review_service.list_favorites(db, user.id))


@router.post("/favorites", tags=["favorites"])
def add_favorite(payload: ReviewRequest, db: Db, user: UserDep):
    return serialize.favorite_payload(review_service.add_favorite(db, user.id, payload.question_id))


@router.delete("/favorites/{question_id}", response_model=MessageOut, tags=["favorites"])
def remove_favorite(question_id: int, db: Db, user: UserDep):
    removed = review_service.remove_favorite(db, user.id, question_id)
    return {"message": "removed" if removed else "not found"}


@router.get("/stats", tags=["stats"])
def stats(db: Db, user: UserDep, days: int | None = None):
    return stats_service.user_stats(db, user.id, days)


@router.get("/knowledge/points", tags=["knowledge"])
def knowledge_points(db: Db, admin: AdminDep):
    return [serialize.point_payload(point) for point in knowledge_service.list_points(db)]


@router.post("/knowledge/points", tags=["knowledge"])
def create_point(payload: KnowledgePointCreate, db: Db, admin: AdminDep):
    return serialize.point_payload(knowledge_service.create_point(db, payload))


@router.get("/knowledge/cards", tags=["knowledge"])
def knowledge_cards(db: Db, admin: AdminDep, point_id: int | None = None):
    return [serialize.card_payload(card) for card in knowledge_service.list_cards(db, point_id)]


@router.post("/knowledge/cards", tags=["knowledge"])
def create_card(payload: KnowledgeCardCreate, db: Db, admin: AdminDep):
    return serialize.card_payload(knowledge_service.create_card(db, payload))


@router.get("/knowledge/relations", tags=["knowledge"])
def knowledge_relations(db: Db, admin: AdminDep, question_id: int | None = None):
    return [serialize.relation_payload(rel) for rel in knowledge_service.list_relations(db, question_id)]


@router.post("/knowledge/relations", tags=["knowledge"])
def create_relation(payload: KnowledgeRelationCreate, db: Db, admin: AdminDep):
    return serialize.relation_payload(knowledge_service.create_relation(db, payload))


@router.post("/tutor/ask", tags=["ai"])
def tutor_ask(payload: TutorRequest, db: Db, user: UserDep):
    return tutor_reply(db, payload)


@router.get("/admin/stats", tags=["admin"])
def admin_stats(db: Db, admin: AdminDep):
    repo = QuestionRepository(db)
    counts = repo.counts()
    return {
        **counts,
        "users": int(db.scalar(select(func.count()).select_from(User)) or 0),
        "sessions": 0,
        "answers": 0,
        "logs": 0,
        "repositories": int(
            db.scalar(select(func.count()).select_from(GithubRepository)) or 0
        ),
        "distill_pending": len(list_tasks(db, "pending")),
    }


@router.post("/admin/search/rebuild", tags=["admin"])
def admin_rebuild_search(db: Db, admin: AdminDep):
    return search_service.rebuild_fts(db)


@router.get("/admin/repos", tags=["admin"])
def admin_repos(db: Db, admin: AdminDep):
    return [serialize.as_dict(repo) for repo in github_service.list_repositories(db)]


@router.post("/admin/repos", tags=["admin"])
def admin_register_repo(payload: SyncRequest, db: Db, admin: AdminDep):
    name = payload.name or payload.full_name or ""
    if not name or not payload.url:
        raise BadRequestError("name and url are required")
    repo = github_service.register_repository(
        db, name, payload.url, payload.branch, payload.role
    )
    return serialize.as_dict(repo)


@router.post("/admin/repos/{repo_id}/sync", tags=["admin"])
def admin_sync_repo(repo_id: int, db: Db, admin: AdminDep, dry_run: bool = False):
    repo = db.get(GithubRepository, repo_id)
    if repo is None:
        raise NotFoundError("repository not found")
    return github_service.sync_repository(db, repo, dry_run=dry_run).as_dict()


@router.get("/admin/syncs", tags=["admin"])
def admin_syncs(db: Db, admin: AdminDep):
    return github_service.list_syncs(db)


@router.get("/admin/distill", tags=["admin"])
def admin_distill_tasks(db: Db, admin: AdminDep, status: str = "pending"):
    return [serialize.as_dict(task) for task in list_tasks(db, status)]


@router.post("/admin/distill/enqueue", tags=["admin"])
def admin_distill_enqueue(payload: DistillEnqueueRequest, db: Db, admin: AdminDep):
    if payload.question_id is None and payload.qid:
        question = QuestionRepository(db).question_by_qid(payload.qid)
        if question is not None:
            payload.question_id = question.id
    if payload.question_id is None:
        raise BadRequestError("question_id or qid is required")
    return enqueue_task(
        db, payload.question_id, payload.priority, payload.prompt, payload.question_version_id
    )


@router.post("/admin/distill/process", tags=["admin"])
def admin_distill_process(db: Db, admin: AdminDep):
    return process_pending(db)

