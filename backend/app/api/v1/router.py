"""Thin HTTP routers; each endpoint delegates to a service/repository."""
from __future__ import annotations

from typing import Annotated, Any
from types import SimpleNamespace

from fastapi import APIRouter, BackgroundTasks, Path, Query
from sqlalchemy import case, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.deps import AdminUser, CurrentUser, DbSession, SessionMakerDep
from app.errors import BadRequestError, ConflictError, NotFoundError, UnauthorizedError
from app.models import ExamPaper, GithubRepository, KnowledgeCard, PaperQuestion, Question, SyncHistory, User
from app.repositories.question_repository import QuestionRepository
from app import serialization as serialize
from app.schemas import (
    AdminLogListOut,
    AdminLogSummaryOut,
    AdminModelCreate,
    AdminModelOut,
    AdminModelTestOut,
    AdminModelUpdate,
    AdminPromptCreate,
    AdminPromptDetailOut,
    AdminPromptGroupOut,
    AdminPromptPreviewOut,
    AdminPromptPreviewRequest,
    AdminSettingsOut,
    AdminSettingsUpdate,
    AdminStatsOut,
    AnswerOut,
    AnswerRequest,
    CreateRequest,
    DistillEnqueueRequest,
    DistillReviewRequest,
    DistillTaskOut,
    ExamGenerateRequest,
    ExamOut,
    ExamReportOut,
    FavoriteOut,
    FinishRequest,
    HealthOut,
    KnowledgeCardCreate,
    KnowledgeCardOut,
    KnowledgePointCreate,
    KnowledgePointOut,
    KnowledgeRelationCreate,
    KnowledgeRelationOut,
    KnowledgeReviewRequest,
    LoginRequest,
    LogoutRequest,
    MessageOut,
    PageOut,
    PaperOut,
    PublishBuildRequest,
    RefreshRequest,
    RegisterRequest,
    RepoOut,
    RepoSettingsUpdate,
    ReviewRequest,
    RefreshRequest,
    SyncReportOut,
    SyncRequest,
    TokenOut,
    TutorRequest,
    TutorOut,
    UserOut,
    WrongQuestionOut,
)
from app.services import (
    admin_config_service,
    auth_service,
    github_service,
    knowledge_service,
    practice_service,
    review_service,
    search_service,
    stats_service,
)
from app.services import sync_facade as sync_service
from app.services.ai_service import enqueue_task, process_pending, tutor_reply
from app.services.distill_service import list_tasks
from app.services import grading_service

router = APIRouter()

Db = DbSession
UserDep = CurrentUser
AdminDep = AdminUser


AnnotatedInt = int


@router.get("/health", response_model=HealthOut, tags=["system"])
def health(db: Db):
    from app.database import database_writability

    writable, _reason = database_writability()
    try:
        counts = QuestionRepository(db).counts()
        questions, papers = counts["questions"], counts["papers"]
    except OperationalError:
        # A read-only database can fail even to read (WAL recovery needs the
        # sidecars). Health must still answer, otherwise the container looks
        # dead and operators lose the one endpoint that explains why.
        questions = papers = None
        writable = False
    return {
        "status": "ok" if writable else "degraded",
        "questions": questions,
        "papers": papers,
        "database": "ok" if writable else "read-only",
    }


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


def _register_refresh(tokens: dict[str, Any], user: User) -> None:
    refresh = tokens.get("refresh_token")
    if refresh:
        _refresh_users[refresh] = {"id": user.id, "role": user.role}


def _token_subject(token: str) -> int | None:
    """Decode a JWT payload without verifying the signature (metadata only)."""
    import base64
    import json as _json

    try:
        segment = token.split(".")[1]
        segment += "=" * (-len(segment) % 4)
        claims = _json.loads(base64.urlsafe_b64decode(segment).decode("utf-8"))
        return int(claims["sub"])
    except Exception:
        return None


@router.post("/auth/login", response_model=TokenOut, tags=["auth"])
def login(payload: LoginRequest, db: Db):
    try:
        user = auth_service.authenticate_user(db, payload.email, payload.password)
    except auth_service.AuthError as exc:
        raise UnauthorizedError(str(exc)) from exc
    tokens = auth_service.make_token_response(user)
    _register_refresh(tokens, user)
    return tokens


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
    page: AnnotatedInt | None = Query(None, ge=1),
    page_size: AnnotatedInt | None = Query(None, ge=1, le=200),
):
    if page is not None:
        offset = (page - 1) * (page_size or limit)
    if page_size is not None:
        limit = page_size
    rows, total = QuestionRepository(db).list_questions(
        q, module, second_level, qid, limit, offset
    )
    return {
        "total": total,
        "items": [serialize.question_payload(row) for row in rows],
        "page": page or 1,
        "page_size": page_size or 20,
    }


@router.get("/search", tags=["search"])
def search(db: Db, q: str = "", limit: AnnotatedInt = Query(20, ge=1, le=200)):
    return search_service.search_questions(db, q, limit)


def _request_data(payload: Any) -> dict[str, Any]:
    """Turn a typed schema or loose test payload into a plain data dict."""
    if isinstance(payload, dict):
        data = dict(payload)
    elif hasattr(payload, "model_dump"):
        data = dict(payload.model_dump(exclude_none=False))
    elif hasattr(payload, "dict"):
        data = dict(payload.dict(exclude_none=False))
    else:
        data = dict(getattr(payload, "__dict__", {}))
    data.update(getattr(payload, "__dict__", {}))
    return data


def _value(data: dict[str, Any], *names: str, default: Any = None) -> Any:
    for name in names:
        if name in data and data[name] is not None:
            return data[name]
    return default


def _has_field(payload: Any, *names: str) -> bool:
    fields = getattr(payload, "model_fields_set", None)
    if fields is not None:
        return bool(set(names) & set(fields))
    if isinstance(payload, dict):
        return any(name in payload for name in names)
    return any(hasattr(payload, name) for name in names)


def flexible_payload(payload: Any, schema: type[Any] | None = None) -> Any:
    """Return a loose namespace preserving every explicitly supplied field.

    The service layer reads request attributes via ``getattr`` and tolerates
    new schema fields, so we deliberately avoid strict Pydantic assignment for
    fields (e.g. ``requested_mode``, ``duration_minutes``) that may not yet
    exist in ``app/schemas.py`` during parallel schema work.
    """
    data = _request_data(payload)
    obj = SimpleNamespace(**data)
    obj.model_fields_set = set(data)
    return obj


def _from_extras(payload: Any, name: str, default: Any = None) -> Any:
    return getattr(getattr(payload, "_extras", None), name, default)


def _session_payload(db: Db, user: Any, session_id: int) -> dict[str, Any]:
    """Canonical detailed session payload for all Task04 entry points."""
    session = practice_service.get_session(db, session_id, user.id)
    if session.status in ("graded", "submitted"):
        return practice_service.build_exam_report(db, user.id, session_id, include_finish=True)
    return practice_service.session_detail(db, user.id, session_id, include_finish=True)


@router.post("/practice/sessions", tags=["practice"])
def start_practice(payload: CreateRequest, db: Db, user: UserDep):
    data = _request_data(payload)
    mode = _value(data, "requested_mode", "mode", default="sequential")
    loose = flexible_payload(payload, CreateRequest)
    if "paper_id" in data and data["paper_id"] is not None:
        loose.paper_id = data["paper_id"]
    for field in ("question_id", "qid"):
        if field in data:
            setattr(loose, field, data[field])
    setattr(loose, "requested_mode", mode)
    session = practice_service.start_practice(db, user.id, loose)
    return practice_service.session_detail(db, user.id, session.id)


@router.get("/practice/sessions/{session_id}", tags=["practice"])
def get_practice_session(session_id: int, db: Db, user: UserDep):
    return practice_service.session_detail(db, user.id, session_id)


@router.post("/practice/sessions/{session_id}/answers", tags=["practice"])
def autosave(session_id: int, payload: AnswerRequest, db: Db, user: UserDep):
    data = _request_data(payload)
    return practice_service.autosave_answer(
        db,
        user.id,
        session_id,
        _value(data, "question_id", "qid", default=None),
        _value(data, "answer", "user_answer", default=None),
        _value(data, "time_spent_seconds", "duration_seconds", default=None),
        marked=_value(data, "marked", default=None),
        answer_version=_value(data, "answer_version", "version", default=None),
        idempotency_key=_value(data, "idempotency_key", default=None),
    )


@router.post("/practice/sessions/{session_id}/finish", tags=["practice"])
def finish_practice(
    session_id: int,
    db: Db,
    user: UserDep,
    payload: FinishRequest | None = None,
):
    token = _request_data(payload).get("finish_token") if payload is not None else None
    return practice_service.submit_session(
        db, user.id, session_id, finish_token=token, reason=_request_data(payload).get("reason") if payload else None
    )


@router.post("/exams", tags=["exams"])
def create_exam(payload: ExamGenerateRequest, db: Db, user: UserDep):
    data = _request_data(payload)
    loose = flexible_payload(payload, ExamGenerateRequest)
    # ExamGenerateRequest does not yet declare Task04 timing fields, so pass
    # every explicitly supplied duration/override through the loose namespace.
    for field in (
        "duration_minutes",
        "duration_seconds",
        "exam_duration_seconds",
        "deadline_at",
    ):
        if field in data:
            setattr(loose, field, data[field])
    session = practice_service.create_exam(db, user.id, loose)
    return practice_service.session_detail(db, user.id, session.id, include_finish=True)


@router.get("/exams/{session_id}", tags=["exams"])
def exam_detail(session_id: int, db: Db, user: UserDep):
    return _session_payload(db, user, session_id)


@router.post("/exams/{session_id}/finish", tags=["exams"])
def finish_exam(
    session_id: int,
    db: Db,
    user: UserDep,
    payload: FinishRequest | None = None,
):
    data = _request_data(payload) if payload is not None else {}
    return practice_service.submit_session(
        db, user.id, session_id, finish_token=data.get("finish_token"), reason=data.get("reason")
    )


@router.post("/exams/{session_id}/submit", tags=["exams"])
def submit_exam(session_id: int, db: Db, user: UserDep, payload: FinishRequest | None = None):
    data = _request_data(payload) if payload is not None else {}
    return practice_service.submit_session(
        db, user.id, session_id, finish_token=data.get("finish_token"), reason=data.get("reason")
    )


@router.post("/exams/{id}/submit", tags=["exams"])
def submit_exam_alias(id: int, db: Db, user: UserDep, payload: FinishRequest | None = None):
    return submit_exam(id, db, user, payload)


@router.get("/exams/{id}", tags=["exams"])
def exam_detail_alias(id: int, db: Db, user: UserDep):
    return exam_detail(id, db, user)


@router.get("/exams/{session_id}/report", tags=["exams"])
def exam_report(session_id: int, db: Db, user: UserDep):
    return practice_service.build_exam_report(db, user.id, session_id)


@router.get("/wrong-questions", tags=["review"])
def wrong_questions(
    db: Db,
    user: UserDep,
    include_resolved: bool = False,
    page: AnnotatedInt = Query(1, ge=1),
    page_size: AnnotatedInt = Query(20, ge=1, le=200),
):
    rows = serialize.wrong_payloads(review_service.list_wrong(db, user.id, include_resolved))
    return {
        "items": rows,
        "total": len(rows),
        "page": page,
        "page_size": page_size,
    }


@router.post("/wrong-questions", tags=["review"])
def add_wrong(payload: ReviewRequest, db: Db, user: UserDep):
    data = _request_data(payload)
    row = review_service.record_wrong(
        db,
        user.id,
        _value(data, "question_id", "qid", default=None),
        reason=_value(data, "reason", "cause", default=None),
        correct=_value(data, "correct", default=None),
        resolved=bool(_value(data, "resolved", default=False)),
        ai_cause=_value(data, "ai_cause", default=None),
        wrong_again=_value(data, "wrong_again", default=None),
    )
    return review_service.wrong_detail(db, user.id, row.id)


@router.get("/wrong-questions/review", tags=["review"])
def review_queue(db: Db, user: UserDep, limit: int = 20):
    return review_service.review_queue(db, user.id, limit)


@router.post("/wrong-questions/{wrong_id}/review", tags=["review"])
def review_wrong(wrong_id: int, db: Db, user: UserDep, payload: ReviewRequest | None = None):
    data = _request_data(payload) if payload is not None else {}
    row = review_service.mark_reviewed(
        db,
        user.id,
        wrong_id,
        correct=_value(data, "correct", default=None) if "correct" in data else _value(data, "is_correct", "user_correct", default=None),
        reason=_value(data, "reason", "cause", default=None),
        note=_value(data, "note", "review_note", default=None),
        wrong_again=_value(data, "wrong_again", default=None),
        mastery_score=_value(data, "mastery_score", default=None),
    )
    return review_service.wrong_detail(db, user.id, row.id)


@router.post("/wrong-questions/{id}/review", tags=["review"])
def review_wrong_alias(id: int, payload: ReviewRequest, db: Db, user: UserDep):
    return review_wrong(id, payload, db, user)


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
def knowledge_points(db: Db, user: UserDep):
    return [serialize.point_payload(point) for point in knowledge_service.list_points(db)]


@router.post("/knowledge/points", tags=["knowledge"])
def create_point(payload: KnowledgePointCreate, db: Db, admin: AdminDep):
    return serialize.point_payload(knowledge_service.create_point(db, payload))


@router.get("/knowledge/cards", tags=["knowledge"])
def knowledge_cards(db: Db, user: UserDep, point_id: int | None = None):
    return [serialize.card_payload(card) for card in knowledge_service.list_cards(db, point_id)]


@router.post("/knowledge/cards", tags=["knowledge"])
def create_card(payload: KnowledgeCardCreate, db: Db, admin: AdminDep):
    return serialize.card_payload(knowledge_service.create_card(db, payload))


@router.get("/knowledge/relations", tags=["knowledge"])
def knowledge_relations(db: Db, user: UserDep, question_id: int | None = None):
    return [serialize.relation_payload(rel) for rel in knowledge_service.list_relations(db, question_id)]


@router.post("/knowledge/relations", tags=["knowledge"])
def create_relation(payload: KnowledgeRelationCreate, db: Db, admin: AdminDep):
    return serialize.relation_payload(knowledge_service.create_relation(db, payload))


@router.post("/tutor/ask", tags=["ai"])
def tutor_ask(payload: dict[str, Any], db: Db, user: UserDep):
    return tutor_reply(db, SimpleNamespace(**{**payload, "question_version_id": payload.get("question_version_id") or payload.get("version_id")}))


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
def admin_repos(db: Db, admin: AdminDep, include_archived: bool = False):
    return [
        serialize.as_dict(repo)
        for repo in github_service.list_repositories(db, include_archived=include_archived)
    ]


@router.post("/admin/repos", tags=["admin"])
def admin_register_repo(payload: SyncRequest, db: Db, admin: AdminDep):
    name = payload.name or payload.full_name or ""
    if not name or not payload.url:
        raise BadRequestError("name and url are required")
    repo = github_service.register_repository(
        db,
        name,
        payload.url,
        payload.branch,
        payload.role,
        parent_repository_id=payload.parent_repository_id,
        upstream_full_name=payload.upstream_full_name,
        auto_sync_enabled=payload.auto_sync_enabled,
        sync_interval_minutes=payload.sync_interval_minutes,
        source_dir=payload.source_dir,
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


def _source_payload(repo: GithubRepository) -> dict[str, Any]:
    """Project a repository row onto the ``SourceInfo`` shape the UI expects."""
    data = serialize.as_dict(repo)
    role = (repo.role or "").lower()
    data.update(
        {
            "name": repo.name or repo.full_name,
            "repo_url": repo.url,
            "is_fork": role == "fork",
            "is_enabled": bool(repo.enabled),
            "upstream": repo.upstream_full_name,
            "fork_of": repo.upstream_full_name,
            "base_commit": repo.last_sync_commit,
            "priority": None,
            "last_synced_at": None,
        }
    )
    return data


@router.get("/admin/sources", tags=["admin"])
def admin_sources(db: Db, admin: AdminDep, include_archived: bool = False):
    """Data-source list consumed by the repository page.

    Sources and repositories are the same rows today; the endpoint exists so the
    frontend stops probing a missing route (and logging a 404 for every load).
    """
    return [
        _source_payload(repo)
        for repo in github_service.list_repositories(db, include_archived=include_archived)
    ]


@router.post("/admin/sources/{source_id}/sync", tags=["admin"])
def admin_sync_source(source_id: int, db: Db, admin: AdminDep, dry_run: bool = False):
    return admin_sync_repo(source_id, db=db, admin=admin, dry_run=dry_run)


@router.delete("/admin/sources/{source_id}", tags=["admin"])
def admin_delete_source(source_id: int, db: Db, admin: AdminDep, archive: bool = False):
    """Same contract as ``DELETE /admin/repos/{id}`` (kept for older callers)."""
    return admin_delete_repo(source_id, db=db, admin=admin, archive=archive)


@router.post("/admin/sources/{source_id}/restore", tags=["admin"])
def admin_restore_source(source_id: int, db: Db, admin: AdminDep):
    return admin_restore_repo(source_id, db=db, admin=admin)


@router.delete("/admin/repos/{repo_id}", tags=["admin"])
def admin_delete_repo(repo_id: int, db: Db, admin: AdminDep, archive: bool = False):
    """Delete a repository from the list for good.

    The default is a real delete: the repository row goes away together with its
    sync history, sync changes and source-file links, so the list (and the data
    source view, which reads the same rows) stops showing it. Imported questions,
    papers, practice records and wrong-answer/favourite entries are untouched —
    they live in the global question bank.

    ``archive=true`` keeps the old soft-delete behaviour for callers that would
    rather keep the bookkeeping around; it is no longer what the UI uses.
    """
    repo = db.get(GithubRepository, repo_id)
    if repo is None:
        raise NotFoundError("repository not found")
    if archive:
        usage = github_service.repository_usage(db, repo)
        github_service.archive_repository(db, repo)
        return {
            "id": repo.id,
            "action": "archived",
            "usage": usage,
            "message": "已归档：仓库不再出现在列表中，定时同步已关闭。",
        }
    usage = github_service.delete_repository(db, repo)
    return {
        "id": repo_id,
        "action": "deleted",
        "usage": usage,
        "message": (
            f"仓库已删除，同时清理 {usage['sync_history']} 条同步记录、"
            f"{usage['source_files']} 个来源文件；题库题目与答题记录不受影响。"
        ),
    }


@router.post("/admin/repos/{repo_id}/restore", tags=["admin"])
def admin_restore_repo(repo_id: int, db: Db, admin: AdminDep):
    repo = db.get(GithubRepository, repo_id)
    if repo is None:
        raise NotFoundError("repository not found")
    github_service.restore_repository(db, repo)
    return {
        "id": repo.id,
        "action": "restored",
        "message": "仓库已恢复（定时同步保持关闭，需要时在列表中重新开启）。",
    }


@router.patch("/admin/repos/{repo_id}", tags=["admin"])
def admin_update_repo(repo_id: int, payload: RepoSettingsUpdate, db: Db, admin: AdminDep):
    """Update branch, data-source lineage or the scheduled-sync policy.

    An explicit ``parent_repository_id: null`` detaches the repository from its
    parent; any other ``null`` field is treated as "leave unchanged".
    """
    repo = db.get(GithubRepository, repo_id)
    if repo is None:
        raise NotFoundError("repository not found")
    data = payload.model_dump(exclude_unset=True)
    detach_parent = "parent_repository_id" in data and data["parent_repository_id"] is None
    updates = {key: value for key, value in data.items() if value is not None}
    repo = github_service.update_repository(db, repo, **updates)
    if detach_parent:
        repo.parent_repository_id = None
        db.flush()
    return serialize.as_dict(repo)


@router.get("/admin/sync/schedule", tags=["admin"])
def admin_sync_schedule(db: Db, admin: AdminDep):
    """Per-repository scheduled-sync state: interval, last run, next due."""
    from app.services import auto_sync_service

    return auto_sync_service.schedule_overview(db)


@router.post("/admin/sync/run-due", tags=["admin"])
def admin_sync_run_due(db: Db, admin: AdminDep, limit: int | None = None):
    """Run the scheduled sync for every repository that is currently due."""
    from app.services import auto_sync_service

    return auto_sync_service.run_due(db, limit=limit)


# --------------------------------------------------------------------------- #
# admin: knowledge review queue (frontend contract: api/admin.ts pendingKnowledge)
# --------------------------------------------------------------------------- #
@router.get("/admin/knowledge/pending", tags=["admin"])
def admin_knowledge_pending(
    db: Db,
    admin: AdminDep,
    limit: int = Query(50, ge=1, le=200),
    status: str = "pending_review",
):
    """List knowledge-card versions waiting for review.

    Args:
        db: Session dependency.
        admin: Admin guard.
        limit: Page size, clamped to 1..200.
        status: ``pending_review`` (default), ``approved``, ``rejected`` or ``all``.

    Returns:
        List of pending-card elements, newest first.
    """
    from app.services.knowledge_aggregation_service import list_pending_cards

    return list_pending_cards(db, limit=limit, status=status)


@router.post("/admin/knowledge/{version_id}/review", tags=["admin"])
def admin_knowledge_review(
    version_id: int, payload: KnowledgeReviewRequest, db: Db, admin: AdminDep
):
    """Approve or reject one knowledge-card version.

    Returns the same element shape as ``GET /admin/knowledge/pending`` so the
    review UI can patch its list entry in place.

    Raises:
        BadRequestError: when ``action`` is neither ``approve`` nor ``reject``.
        NotFoundError: when the version does not exist.
    """
    from app.services.knowledge_aggregation_service import (
        card_version_payload,
        review_card_version,
    )

    action = str(payload.action or "").strip().lower()
    if action not in ("approve", "reject"):
        raise BadRequestError("action must be 'approve' or 'reject'")
    reviewer = str(getattr(admin, "email", None) or "admin")
    row = review_card_version(db, version_id, action == "approve", reviewer)
    payload_out = card_version_payload(db, int(row["version_id"]))
    payload_out["reviewed_by"] = row["reviewed_by"]
    payload_out["action"] = action
    if payload.note:
        payload_out["note"] = payload.note
    return payload_out


@router.get("/admin/distill", tags=["admin"])
def admin_distill_tasks(db: Db, admin: AdminDep, status: str | None = None, qid: str | None = None, limit: int = 100):
    from app.services.distill_worker import list_tasks as worker_list_tasks

    return worker_list_tasks(db, status=status, qid=qid, limit=limit)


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
def admin_distill_process(background_tasks: BackgroundTasks, admin: AdminDep, session_factory: SessionMakerDep):
    """Schedule distillation instead of running it inside the request (Task-06).

    The old implementation called ``recover_interrupted`` + ``run_pending`` on
    the request path, so the HTTP call blocked until up to 20 model calls
    finished. The work now runs as a FastAPI background task on its own
    session; the response returns immediately.
    """
    from app.services.distill_worker import recover_interrupted, run_pending

    def _process() -> None:
        db = session_factory()
        try:
            recover = recover_interrupted(db)
            result = run_pending(db, limit=20, allow_local=True)
            result["recovered"] = recover
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    background_tasks.add_task(_process)
    return {"scheduled": True, "message": "distill processing scheduled in background"}


@router.get("/admin/sync/diff", tags=["admin"])
def admin_sync_diff(
    db: Db,
    admin: AdminDep,
    repo_id: int | None = None,
    base_commit: str | None = None,
    head_commit: str | None = None,
):
    from app.services.sync_diff_service import diff_repository

    repo = db.get(GithubRepository, repo_id) if repo_id else db.scalar(
        select(GithubRepository).order_by(GithubRepository.id)
    )
    if repo is None:
        raise NotFoundError("repository not found")
    return diff_repository(db, repo, base_commit=base_commit, head_commit=head_commit)


@router.post("/admin/sync/apply", tags=["admin"])
def admin_sync_apply(
    db: Db,
    admin: AdminDep,
    repo_id: int | None = None,
    base_commit: str | None = None,
    head_commit: str | None = None,
    enqueue: bool = True,
    archive_missing: bool = True,
):
    from app.services import sync_report_service
    from app.services.publish_service import build_publish_batch
    from app.services.sync_diff_service import apply_diff, diff_repository, record_sync_history

    repo = db.get(GithubRepository, repo_id) if repo_id else db.scalar(
        select(GithubRepository).order_by(GithubRepository.id)
    )
    if repo is None:
        raise NotFoundError("repository not found")
    diff = diff_repository(db, repo, base_commit=base_commit, head_commit=head_commit)
    report = apply_diff(db, diff, enqueue=enqueue, archive_missing=archive_missing)
    batch = build_publish_batch(db, report.get("impact"), note=f"sync diff {repo.full_name}")
    sync_history = record_sync_history(db, repo, diff, report)
    report["sync_history_id"] = int(sync_history.id)
    report["batch_id"] = int(batch.id)
    report["report"] = sync_report_service.generate_report(
        db,
        {
            **report,
            "counts": dict(report.get("stats") or {}),
            "repository": repo.full_name,
            "branch": repo.branch,
            "base_commit": diff.get("base_commit"),
            "head_commit": diff.get("head_commit"),
            "history_id": int(sync_history.id),
            "consistency": report.get("consistency") or diff.get("consistency"),
            "exceptions": report.get("exceptions"),
            "timing": {"enqueue": enqueue, "archive_missing": archive_missing},
        },
        repo=repo,
    )
    return report


@router.get("/admin/update-reports", tags=["admin"])
def admin_update_reports(db: Db, admin: AdminDep, limit: int = 50):
    from app.services.publish_service import list_reports

    return _page(list_reports(db, limit))


@router.get("/admin/publish/batches", tags=["admin"])
def admin_publish_batches(db: Db, admin: AdminDep, limit: int = 50):
    from app.services.publish_service import list_batches

    return _page(list_batches(db, limit))


@router.post("/admin/publish/validate", tags=["admin"])
def admin_publish_validate(db: Db, admin: AdminDep, batch_id: int | None = None):
    from app.services.publish_service import validate_batch

    return validate_batch(db, batch_id)


@router.post("/admin/publish/build", tags=["admin"])
def admin_publish_build(payload: PublishBuildRequest, db: Db, admin: AdminDep):
    """Build a publish batch from explicit question ids or the pending set.

    When ``question_ids`` is empty the set of questions whose card versions are
    already approved but not yet published is used; when that set is empty too the
    request fails with an explicit 400 instead of creating an empty batch.
    """
    from app.services.knowledge_aggregation_service import analyze_impact
    from app.services.publish_service import (
        approved_pending_question_ids,
        build_publish_batch,
    )

    question_ids = [int(item) for item in (payload.question_ids or [])]
    if not question_ids:
        question_ids = approved_pending_question_ids(db)
        if not question_ids:
            raise BadRequestError(
                "no approved knowledge cards waiting for publish; pass question_ids explicitly"
            )
    impact = analyze_impact(db, question_ids)
    batch = build_publish_batch(
        db, impact, note=payload.note, created_by=getattr(admin, "email", None)
    )
    return {
        "batch_id": int(batch.id),
        "batch_no": batch.batch_no,
        "status": batch.status,
        "note": batch.note,
        "created_by": batch.created_by,
        "question_ids": question_ids,
        "affected_question_count": int(impact.get("affected_question_count") or len(question_ids)),
        "impact": impact,
    }


@router.get("/admin/publish/{batch_id}/validate", tags=["admin"])
def admin_publish_batch_validate(batch_id: int, db: Db, admin: AdminDep):
    """Validate one batch and persist the result into ``batch.validation_json``."""
    from app.services.publish_service import validate_batch

    return validate_batch(db, batch_id)


@router.post("/admin/publish/{batch_id}/publish", tags=["admin"])
def admin_publish_batch(batch_id: int, db: Db, admin: AdminDep):
    """Publish one batch; the admin e-mail is recorded as the validator."""
    from app.services.publish_service import publish_batch

    return publish_batch(db, batch_id, validator=str(getattr(admin, "email", None) or "admin"))


@router.post("/admin/publish", tags=["admin"])
def admin_publish(db: Db, admin: AdminDep, batch_id: int, validator: str | None = None):
    from app.services.publish_service import publish_batch

    return publish_batch(db, batch_id, validator or getattr(admin, "email", "admin"))


@router.post("/admin/distill/tasks/{task_id}/retry", tags=["admin"])
def admin_distill_retry(task_id: int, db: Db, admin: AdminDep):
    from app.services.distill_worker import retry_task

    return retry_task(db, task_id)


@router.post("/admin/distill/tasks/{task_id}/pause", tags=["admin"])
def admin_distill_pause(task_id: int, db: Db, admin: AdminDep):
    from app.services.distill_worker import pause_task

    return pause_task(db, task_id)


@router.post("/admin/distill/tasks/{task_id}/resume", tags=["admin"])
def admin_distill_resume(task_id: int, db: Db, admin: AdminDep):
    from app.services.distill_worker import resume_task

    return resume_task(db, task_id)


@router.post("/admin/distill/tasks/{task_id}/cancel", tags=["admin"])
def admin_distill_cancel(task_id: int, db: Db, admin: AdminDep):
    from app.services.distill_worker import cancel_task

    return cancel_task(db, task_id)


@router.post("/admin/distill/tasks/{task_id}/approve", tags=["admin"])
def admin_distill_approve(
    task_id: int, db: Db, admin: AdminDep, payload: DistillReviewRequest | None = None
):
    """Approve a ``review_required`` distill task and aggregate its card."""
    from app.services.distill_worker import approve_task

    reviewer = str(getattr(admin, "email", None) or "admin")
    note = payload.note if payload else None
    return approve_task(db, task_id, reviewer, note=note)


@router.post("/admin/distill/tasks/{task_id}/reject", tags=["admin"])
def admin_distill_reject(
    task_id: int, db: Db, admin: AdminDep, payload: DistillReviewRequest | None = None
):
    """Reject a ``review_required`` task; its payload is never aggregated."""
    from app.services.distill_worker import reject_task

    reviewer = str(getattr(admin, "email", None) or "admin")
    note = payload.note if payload else None
    return reject_task(db, task_id, reviewer, reason=note)


@router.get("/admin/knowledge/impact", tags=["admin"])
def admin_knowledge_impact(
    db: Db,
    admin: AdminDep,
    qids: str | None = None,
    question_ids: str | None = None,
):
    """Knowledge-change impact analysis plus a Markdown report.

    ``qids`` and ``question_ids`` are comma-separated; either may be supplied.
    """
    from app.services.knowledge_aggregation_service import impact_report

    ids: list[int] = []
    for raw in (question_ids or "").replace(" ", "").split(","):
        if raw:
            try:
                ids.append(int(raw))
            except ValueError as exc:
                raise BadRequestError(f"invalid question_id: {raw}") from exc
    names = [item for item in (qids or "").replace(" ", "").split(",") if item]
    if names:
        ids.extend(int(item) for item in db.scalars(select(Question.id).where(Question.qid.in_(names))))
    ids = list(dict.fromkeys(ids))
    if not ids:
        raise BadRequestError("qids or question_ids is required")
    return impact_report(db, ids)


@router.post("/admin/distill/reprocess", tags=["admin"])
def admin_distill_reprocess(payload: DistillEnqueueRequest, db: Db, admin: AdminDep):
    from app.services.distill_worker import reprocess_by_qid

    if not payload.qid:
        raise BadRequestError("qid is required")
    return reprocess_by_qid(db, payload.qid, payload.question_version_id)


# --------------------------------------------------------------------------- #
# admin: model configs
# --------------------------------------------------------------------------- #
@router.get("/admin/models", response_model=list[AdminModelOut], tags=["admin"])
def admin_models(db: Db, admin: AdminDep):
    return [
        admin_config_service.model_payload(config)
        for config in admin_config_service.list_model_configs(db)
    ]


@router.post("/admin/models", response_model=AdminModelOut, tags=["admin"])
def admin_create_model(payload: AdminModelCreate, db: Db, admin: AdminDep):
    config = admin_config_service.create_model_config(db, payload)
    return admin_config_service.model_payload(config)


@router.patch("/admin/models/{model_id}", response_model=AdminModelOut, tags=["admin"])
def admin_update_model(model_id: int, payload: AdminModelUpdate, db: Db, admin: AdminDep):
    config = admin_config_service.update_model_config(db, model_id, payload)
    return admin_config_service.model_payload(config)


@router.delete("/admin/models/{model_id}", tags=["admin"])
def admin_delete_model(model_id: int, db: Db, admin: AdminDep):
    admin_config_service.delete_model_config(db, model_id)
    return {"ok": True, "id": model_id}


@router.post("/admin/models/{model_id}/test", response_model=AdminModelTestOut, tags=["admin"])
def admin_test_model(model_id: int, db: Db, admin: AdminDep):
    return admin_config_service.test_model_config(db, model_id)


# --------------------------------------------------------------------------- #
# admin: prompt versions
# --------------------------------------------------------------------------- #
@router.get("/admin/prompts", response_model=list[AdminPromptGroupOut], tags=["admin"])
def admin_prompts(db: Db, admin: AdminDep):
    return admin_config_service.list_prompt_groups(db)


@router.get("/admin/prompts/{name}", response_model=list[AdminPromptDetailOut], tags=["admin"])
def admin_prompt_versions(name: str, db: Db, admin: AdminDep):
    return admin_config_service.list_prompt_versions(db, name)


@router.post("/admin/prompts", response_model=AdminPromptDetailOut, tags=["admin"])
def admin_create_prompt(payload: AdminPromptCreate, db: Db, admin: AdminDep):
    return admin_config_service.create_prompt_version(db, payload)


@router.delete("/admin/prompts/{prompt_id}", tags=["admin"])
def admin_delete_prompt(prompt_id: int, db: Db, admin: AdminDep):
    admin_config_service.delete_prompt_version(db, prompt_id)
    return {"ok": True, "id": prompt_id}


@router.post(
    "/admin/prompts/{name}/preview", response_model=AdminPromptPreviewOut, tags=["admin"]
)
def admin_preview_prompt(name: str, payload: AdminPromptPreviewRequest, db: Db, admin: AdminDep):
    return admin_config_service.preview_prompt(db, name, payload.qid)


# --------------------------------------------------------------------------- #
# admin: system logs
# --------------------------------------------------------------------------- #
@router.get("/admin/logs", response_model=AdminLogListOut, tags=["admin"])
def admin_logs(
    db: Db,
    admin: AdminDep,
    level: str | None = None,
    q: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    return admin_config_service.list_system_logs(
        db, level=level, q=q, limit=limit, offset=offset
    )


@router.get("/admin/logs/summary", response_model=AdminLogSummaryOut, tags=["admin"])
def admin_logs_summary(db: Db, admin: AdminDep):
    return admin_config_service.summarize_system_logs(db)


# --------------------------------------------------------------------------- #
# admin: settings
# --------------------------------------------------------------------------- #
@router.get("/admin/settings", response_model=AdminSettingsOut, tags=["admin"])
def admin_settings(db: Db, admin: AdminDep):
    return admin_config_service.build_settings_payload(db)


@router.patch("/admin/settings", response_model=AdminSettingsOut, tags=["admin"])
def admin_update_settings(payload: AdminSettingsUpdate, db: Db, admin: AdminDep):
    return admin_config_service.update_settings(db, payload, updated_by=getattr(admin, "id", None))


# --------------------------------------------------------------------------- #
# Task 03 specification routes (legacy aliases above stay)
# --------------------------------------------------------------------------- #
def _page(items: list[Any], total: int | None = None, page: int = 1, page_size: int = 20) -> PageOut[Any]:
    return PageOut[Any](
        items=items,
        total=len(items) if total is None else total,
        page=page,
        page_size=page_size,
    )


# Refresh token ownership for in-process token rotation. Production deployments
# persist this mapping in Redis / the session store.
_refresh_users: dict[str, dict[str, Any]] = {}


@router.post("/auth/refresh", response_model=TokenOut, tags=["auth"])
def auth_refresh(payload: RefreshRequest, db: Db):
    try:
        claims = auth_service.decode_refresh_token(payload.refresh_token)
    except Exception as exc:
        raise UnauthorizedError("invalid or expired refresh token") from exc
    owner = _refresh_users.get(payload.refresh_token)
    subject = owner["id"] if owner else _token_subject(payload.refresh_token)
    if subject is None:
        raise UnauthorizedError("refresh token has no owner in this process")
    user = db.get(User, int(subject))
    if user is None or not user.is_active:
        raise UnauthorizedError("refresh token subject is inactive")
    tokens = auth_service.make_token_response(user)
    _register_refresh(tokens, user)
    return tokens


@router.post("/auth/logout", tags=["auth"])
def auth_logout(payload: LogoutRequest | None = None, user: UserDep = None):
    token = None
    if payload is not None:
        token = payload.refresh_token
    if token:
        auth_service.revoke_refresh_token(token)
    for candidate, owner in list(_refresh_users.items()):
        if int(owner["id"]) == user.id:
            # Revoke any refresh token that was issued to this user in-process.
            try:
                auth_service.revoke_refresh_token(candidate)
            except Exception:
                pass
    return {"message": "logged out", "success": True}


@router.get("/questions/{id}", tags=["questions"])
@router.get("/questions/{question_id:int}", tags=["questions"])
def question_detail(question_id: int, db: Db, user: UserDep, id: int | None = None):
    question = QuestionRepository(db).get(question_id if id is None else id)
    if question is None:
        raise NotFoundError("question not found")
    return serialize.question_payload(question)


@router.get("/papers", tags=["questions"])
def list_papers(
    db: Db,
    user: UserDep,
    page: AnnotatedInt = Query(1, ge=1),
    page_size: AnnotatedInt = Query(20, ge=1, le=200),
    year: int | None = Query(None, ge=1900, le=2999),
    region: str | None = Query(None, min_length=1, max_length=64),
    subject: str | None = Query(None, min_length=1, max_length=64),
    q: str | None = Query(None, min_length=1, max_length=100),
    limit: int | None = Query(None, ge=1, le=200),
    offset: int | None = Query(None, ge=0),
):
    """Filterable paper list.

    ``year`` / ``region`` / ``subject`` narrow the list, ``q`` matches the title
    case-insensitively. Both pagination styles are accepted: ``page`` +
    ``page_size`` (the original contract) or ``limit`` + ``offset``; when the
    latter is given it wins, so existing clients keep working unchanged.
    """
    if limit is not None:
        page_size = limit
    if offset is not None:
        page = offset // page_size + 1
    filters = [ExamPaper.status == "active"]
    if year is not None:
        filters.append(ExamPaper.year == year)
    if region:
        filters.append(ExamPaper.region == region.strip())
    if subject:
        filters.append(ExamPaper.subject == subject.strip())
    if q:
        filters.append(func.lower(ExamPaper.title).contains(q.strip().lower()))
    total = int(db.scalar(select(func.count()).select_from(ExamPaper).where(*filters)) or 0)
    rows = list(
        db.scalars(
            select(ExamPaper)
            .where(*filters)
            .order_by(ExamPaper.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return _page([serialize.as_dict(row) for row in rows], total, page, page_size)



@router.get("/subjects", tags=["questions"])
def list_subjects(db: Db, user: UserDep):
    rows = db.execute(
        select(Question.subject, func.count().label("count"))
        .where(Question.status == "active", Question.subject.is_not(None))
        .group_by(Question.subject)
        .order_by(Question.subject)
    ).all()
    return {"items": [{"name": row.subject, "count": row.count} for row in rows]}


@router.put("/practice/sessions/{session_id}/answers", tags=["practice"])
def save_answer_put(session_id: int, payload: AnswerRequest, db: Db, user: UserDep):
    data = _request_data(payload)
    return practice_service.autosave_answer(
        db, user.id, session_id,
        _value(data, "question_id", "qid", default=None),
        _value(data, "answer", "user_answer", default=None),
        _value(data, "time_spent_seconds", "duration_seconds", default=None),
        marked=_value(data, "marked", default=None),
        answer_version=_value(data, "answer_version", "version", default=None),
        idempotency_key=_value(data, "idempotency_key", default=None),
    )


@router.put("/practice/sessions/{id}/answers", tags=["practice"])
def save_answer_put_alias(id: int, payload: AnswerRequest, db: Db, user: UserDep):
    return save_answer_put(id, payload, db, user)


@router.post("/practice/sessions/{session_id}/submit", tags=["practice"])
def submit_practice(
    session_id: int,
    db: Db,
    user: UserDep,
    payload: FinishRequest | None = None,
):
    data = _request_data(payload) if payload is not None else {}
    return practice_service.submit_session(
        db, user.id, session_id,
        finish_token=data.get("finish_token"), reason=data.get("reason")
    )


@router.post("/practice/sessions/{id}/submit", tags=["practice"])
def submit_practice_alias(id: int, db: Db, user: UserDep, payload: FinishRequest | None = None):
    return submit_practice(id, db, user, payload)


@router.post("/practice/sessions/{session_id}/submit", response_model=ExamReportOut, tags=["practice-legacy"])
def submit_practice_legacy(session_id: int, db: Db, user: UserDep):
    return practice_service.submit_session(db, user.id, session_id)


@router.get("/exams/{id}", tags=["exams"])
@router.get("/exams/{session_id:int}", tags=["exams"])
def exam_detail_legacy(session_id: int, db: Db, user: UserDep, id: int | None = None):
    return _session_payload(db, user, session_id if id is None else id)


@router.get("/knowledge/cards/{id}", tags=["knowledge"])
@router.get("/knowledge/cards/{card_id:int}", tags=["knowledge"])
def knowledge_card_detail(card_id: int, db: Db, user: UserDep, id: int | None = None):
    card = db.get(KnowledgeCard, card_id if id is None else id)
    if card is None:
        raise NotFoundError("knowledge card not found")
    return serialize.card_payload(card)


@router.post("/ai/explain", tags=["ai"])
def ai_explain(payload: dict[str, Any], db: Db, user: UserDep):
    return tutor_reply(db, SimpleNamespace(**payload))


@router.post("/ai/chat", tags=["ai"])
def ai_chat(payload: dict[str, Any], db: Db, user: UserDep):
    return tutor_reply(db, SimpleNamespace(**payload))


@router.get("/statistics/overview", tags=["statistics"])
def statistics_overview(db: Db, user: UserDep, days: int | None = None):
    return stats_service.user_stats(db, user.id, days)


@router.get("/statistics/daily", tags=["statistics"])
def statistics_daily(db: Db, user: UserDep, days: int | None = None):
    return {"items": stats_service.user_stats(db, user.id, days)["daily"]}


@router.post("/training/recommendations", tags=["training"])
@router.get("/training/recommendations", tags=["training"])
def training_recommendations(db: Db, user: UserDep, days: int | None = None):
    return stats_service.recommendations(db, user.id, days)


@router.post("/training/generate-questions", tags=["training"])
def generate_questions(payload: dict[str, Any], db: Db, user: UserDep):
    from app.services import generated_question_service

    return generated_question_service.generate_questions(
        db,
        user.id,
        point=_value(payload, "point", "knowledge_point", default=None),
        difficulty=_value(payload, "difficulty", default="medium"),
        count=_value(payload, "count", "question_count", default=5),
    )


@router.get("/statistics/subjects", tags=["statistics"])
def statistics_subjects(db: Db, user: UserDep, days: int | None = None):
    return {"items": stats_service.user_stats(db, user.id, days)["by_module_detail"]}


@router.get("/statistics/weak-points", tags=["statistics"])
def statistics_weak_points(db: Db, user: UserDep, days: int | None = None):
    return {"items": stats_service.user_stats(db, user.id, days)["weak_points"]}


@router.post("/admin/sync", tags=["admin"])
def admin_spec_sync(payload: SyncRequest, db: Db, admin: AdminDep):
    """Register or re-synchronise a repository (idempotent).

    The second call for an already registered repository performs an incremental
    re-sync instead of failing with 400, and a successful run also writes the
    Markdown/JSON report artifacts and the ``update_reports`` row.
    """
    from app.services import sync_report_service

    result = sync_service.sync(db, payload)
    if not payload.dry_run:
        repo = db.get(GithubRepository, int(result["repository"]["id"])) if result.get("repository") else None
        history_id = None
        if repo is not None:
            history_id = db.scalar(
                select(SyncHistory.id)
                .where(SyncHistory.repository_id == int(repo.id))
                .order_by(SyncHistory.id.desc())
                .limit(1)
            )
        result["sync_history_id"] = int(history_id) if history_id is not None else None
        result["report"] = sync_report_service.generate_report(
            db, {**result, "history_id": history_id}, repo=repo
        )
    return result


@router.get("/admin/sync/history", tags=["admin"])
def admin_spec_sync_history(db: Db, admin: AdminDep):
    return _page(sync_service.sync_history(db))


@router.get("/admin/sync/report/{history_id}", tags=["admin"])
def admin_spec_sync_report(history_id: int, db: Db, admin: AdminDep):
    """Return the stored report JSON for one ``sync_history`` id."""
    from app.services import sync_report_service

    return sync_report_service.get_report(db, history_id)


@router.post("/admin/sync/report/{history_id}/refresh", tags=["admin"])
def admin_spec_sync_report_refresh(history_id: int, db: Db, admin: AdminDep):
    """Regenerate a report with end-of-run statistics (distillation, consistency).

    The report is written when the import is applied, before any distillation
    task has run. Calling this once the queue has drained overwrites the same
    Markdown/JSON artefacts with live ``distill_tasks`` counts.
    """
    from app.services import sync_report_service

    result = sync_report_service.refresh_report(db, history_id, consistency=(
        sync_report_service.get_report(db, history_id).get("document", {}).get("consistency")
    ))
    db.commit()
    return result


@router.get("/admin/distill/tasks", tags=["admin"])
def admin_spec_distill_tasks(db: Db, admin: AdminDep, status: str | None = None, qid: str | None = None, limit: int = 100):
    from app.services.distill_worker import list_tasks as worker_list_tasks

    return _page(worker_list_tasks(db, status=status, qid=qid, limit=limit))


@router.post("/admin/distill/tasks", tags=["admin"])
def admin_spec_distill_enqueue(payload: DistillEnqueueRequest, db: Db, admin: AdminDep):
    if payload.question_id is None and payload.qid:
        question = QuestionRepository(db).question_by_qid(payload.qid)
        if question is not None:
            payload.question_id = question.id
    if payload.question_id is None:
        raise BadRequestError("question_id or qid is required")
    return enqueue_task(
        db, payload.question_id, payload.priority, payload.prompt, payload.question_version_id
    )

