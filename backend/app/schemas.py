"""Pydantic request and response models for the /api/v1 surface."""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field


TASK04_PRACTICE_MODES = ("sequential", "random", "point", "paper", "wrong", "favorite")
PracticeMode = Literal["sequential", "random", "point", "paper", "wrong", "favorite"]


class Task04PracticeMode(str, Enum):
    sequential = "sequential"
    random = "random"
    point = "point"
    paper = "paper"
    wrong = "wrong"
    favorite = "favorite"


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class HealthOut(BaseModel):
    status: str
    questions: int | None = None
    papers: int | None = None
    # "ok" or "read-only": a degraded process still answers, so operators can
    # reach the API and fix the volume instead of chasing a crash loop.
    database: str = "ok"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


class RegisterRequest(LoginRequest):
    full_name: str | None = None
    role: str = "student"


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    refresh_token: str | None = None
    refresh_expires_in: int | None = None


class RefreshRequest(BaseModel):
    refresh_token: str


class LogoutRequest(BaseModel):
    refresh_token: str


class UserOut(ORMModel):
    id: int
    email: EmailStr
    full_name: str | None = None
    role: str
    is_active: bool
    created_at: datetime | None = None


class PaperOut(ORMModel):
    id: int
    title: str
    subject: str | None = None
    module: str | None = None
    question_count: int
    year: int | None = None
    region: str | None = None


class QuestionOut(ORMModel):
    id: int
    qid: str
    question_type: str | None = None
    subject: str | None = None
    module: str | None = None
    second_level: str | None = None
    difficulty: str | None = None
    stem: str
    options: dict[str, Any] = Field(default_factory=dict)
    answer: str | None = None
    explanation: str | None = None
    source: str | None = None
    status: str = "active"
    material: str | None = None
    images: list[str] = Field(default_factory=list)


class QuestionListOut(BaseModel):
    total: int
    items: list[dict[str, Any]]


T = TypeVar("T")


class PageOut(BaseModel, Generic[T]):
    """Unified pagination envelope; QuestionListOut stays for compatibility."""

    items: list[T]
    total: int
    page: int = 1
    page_size: int = 20


class ImportReport(BaseModel):
    papers: int = 0
    questions: int = 0
    occurrences: int = 0
    added: int = 0
    modified: int = 0
    unchanged: int = 0
    archived: int = 0
    versions: int = 0
    materials: int = 0
    images: int = 0
    errors: list[str] = Field(default_factory=list)


class SessionCreateRequest(BaseModel):
    mode: PracticeMode = "sequential"
    paper_id: int | None = None
    qid: str | None = None
    qids: list[str] | None = None
    point: str | None = None
    module: str | None = None
    second_level: str | None = None
    limit: int = Field(default=10, ge=1, le=200)
    total_questions: int | None = Field(default=None, ge=1, le=200)
    duration_seconds: int | None = Field(default=None, ge=0)
    shuffle: bool = False


class CreateRequest(SessionCreateRequest):
    pass


class SessionQuestionOut(ORMModel):
    id: int
    question_id: int
    qid: str | None = None
    seq: int
    answer: str | None = None
    is_correct: bool | None = None
    question_version_id: int | None = None
    answer_snapshot: dict[str, Any] | None = None
    marked: bool = False
    time_spent_seconds: int | None = None
    question: QuestionOut | None = None


class SessionOut(ORMModel):
    id: int
    user_id: int
    paper_id: int | None = None
    status: str
    mode: str
    requested_mode: str = "sequential"
    deadline_at: datetime | None = None
    server_now: datetime | None = None
    total_questions: int | None = None
    current_index: int = 0
    finish_token: str | None = None
    auto_submitted: bool = False
    client_finish_token: str | None = None
    finish_reason: str | None = None
    duration_seconds: int | None = None
    started_at: datetime
    finished_at: datetime | None = None
    score_json: dict[str, Any] | None = None
    questions: list[SessionQuestionOut] = Field(default_factory=list)


class AnswerRequest(BaseModel):
    question_id: int | None = None
    answer: Any
    time_spent_seconds: int | None = Field(default=None, ge=0)
    marked: bool | None = None
    answer_version: int | None = Field(default=None, ge=1)
    idempotency_key: str | None = Field(default=None, max_length=128)


class FinishRequest(BaseModel):
    finish_token: str | None = None
    reason: str | None = None


class AnswerOut(BaseModel):
    session_id: int
    question_id: int | None = None
    qid: str | None = None
    answer: Any = None
    correct_answer: str | None = None
    explanation: str | None = None
    correct: bool | None = None
    is_correct: bool | None = None
    saved: bool = True


class ExamGenerateRequest(BaseModel):
    title: str | None = None
    paper_id: int | None = None
    module: str | None = None
    question_count: int = Field(default=20, ge=1, le=200)
    total_questions: int | None = Field(default=None, ge=1, le=200)
    seed: int | None = None
    shuffle: bool = True


class ExamOut(BaseModel):
    id: int
    session_id: int | None = None
    paper_id: int | None = None
    status: str
    mode: str | None = None
    total_questions: int
    questions: list[dict[str, Any]] = Field(default_factory=list)


class ExamReportOut(BaseModel):
    session_id: int
    id: int | None = None
    paper_id: int | None = None
    total: int
    answered: int
    correct: int
    accuracy: float
    has_score_rule: bool = False
    score: float | None = None
    score_json: dict[str, Any] = Field(default_factory=dict)
    mode: str | None = None
    duration_seconds: int | None = None
    items: list[dict[str, Any]] = Field(default_factory=list)


class ReviewRequest(BaseModel):
    question_id: int | None = None
    reason: str | None = None
    correct: bool | None = None
    note: str | None = None


class WrongQuestionOut(ORMModel):
    id: int
    qid: str | None = None
    question_id: int | None = None
    wrong_count: int
    resolved: bool
    reason: str | None = None
    last_wrong_at: datetime | None = None
    last_reviewed_at: datetime | None = None
    mastery_status: str = "learning"
    mastery_score: float = 0.0
    mastered_at: datetime | None = None
    ai_cause: str | None = None
    last_review_outcome: str | None = None
    stem: str | None = None


class WrongReviewCreate(BaseModel):
    correct: bool | None = None
    reason: str | None = None
    note: str | None = None
    wrong_again: bool = False
    mastery_score: float | None = Field(default=None, ge=0.0, le=1.0)


class WrongReviewOut(ORMModel):
    id: int
    wrong_question_id: int
    user_id: int
    question_id: int
    reviewed_at: datetime
    correct: bool | None = None
    reason: str | None = None
    note: str | None = None
    wrong_again: bool = False
    mastery_score: float | None = None


class GeneratedQuestionCreate(BaseModel):
    point: str | None = None
    difficulty: str | None = None
    stem: str = Field(min_length=1)
    options: dict[str, Any] | None = None
    answer: str | None = None
    reasoning: str | None = None
    validation: dict[str, Any] | None = None
    is_ai_generated: bool = True
    source_model: str | None = None
    content_hash: str = Field(min_length=1, max_length=128)


class GeneratedQuestionOut(ORMModel):
    id: int
    user_id: int | None = None
    point: str | None = None
    difficulty: str | None = None
    stem: str
    options: dict[str, Any] = Field(default_factory=dict)
    answer: str | None = None
    reasoning: str | None = None
    validation: dict[str, Any] | None = None
    is_ai_generated: bool = True
    source_model: str | None = None
    source_type: str = "ai_generated"
    created_at: datetime | None = None
    content_hash: str


class FavoriteOut(ORMModel):
    id: int
    qid: str | None = None
    question_id: int | None = None
    created_at: datetime | None = None
    stem: str | None = None


class MessageOut(BaseModel):
    message: str


class StatsOut(BaseModel):
    user_id: int | None = None
    total_questions: int | None = None
    total_answers: int | None = None
    total_sessions: int | None = None
    total_users: int | None = None
    accuracy: float | None = None
    answered: int | None = None
    correct: int | None = None
    by_module: dict[str, int] = Field(default_factory=dict)


class KnowledgePointOut(ORMModel):
    id: int
    name: str
    description: str | None = None
    subject: str | None = None
    level: int
    parent_id: int | None = None


class KnowledgeCardOut(ORMModel):
    id: int
    point_id: int | None = None
    title: str
    content: str
    status: str
    version: int


class KnowledgeRelationOut(ORMModel):
    id: int
    from_point_id: int | None = None
    to_point_id: int | None = None
    from_question_id: int | None = None
    to_question_id: int | None = None
    relation_type: str
    weight: float | None = None


class KnowledgePointCreate(BaseModel):
    name: str
    description: str | None = None
    subject: str | None = None
    parent_id: int | None = None
    level: int = 1


class KnowledgeCardCreate(BaseModel):
    point_id: int
    title: str
    content: str
    status: str = "published"
    version: int = 1
    source_hash: str | None = None


class KnowledgeRelationCreate(BaseModel):
    from_point_id: int | None = None
    to_point_id: int | None = None
    from_question_id: int | None = None
    to_question_id: int | None = None
    relation_type: str = "related"
    weight: float | None = None
    metadata_json: dict[str, Any] | None = None


class TutorRequest(BaseModel):
    question: str | None = None
    message: str | None = None
    question_id: int | None = None
    question_version_id: int | None = None
    qid: str | None = None
    user_answer: Any = None
    history: list[dict[str, Any]] = Field(default_factory=list)


class TutorOut(BaseModel):
    answer: str
    source: str = "local"
    sources: list[str] = Field(default_factory=list)
    model: str | None = None
    local: bool = True
    citations: list[dict[str, Any]] = Field(default_factory=list)
    question_id: int | None = None
    question_version_id: int | None = None
    model_config_id: int | None = None


class RepoOut(ORMModel):
    id: int
    name: str
    full_name: str
    url: str
    branch: str
    role: str | None = None
    last_sync_commit: str | None = None
    last_sync_at: datetime | None = None
    # Data-source lineage + scheduled-sync policy.
    parent_repository_id: int | None = None
    upstream_full_name: str | None = None
    auto_sync_enabled: bool = False
    sync_interval_minutes: int = 1440
    last_auto_sync_at: datetime | None = None


class SyncHistoryOut(ORMModel):
    id: int
    repository_id: int
    status: str
    started_at: datetime
    finished_at: datetime | None = None
    commit_sha: str | None = None
    error: str | None = None
    summary: dict[str, Any] | None = None


class SyncRequest(BaseModel):
    name: str | None = None
    full_name: str | None = None
    url: str | None = None
    branch: str = "main"
    role: str = "staging"
    source_dir: str | None = None
    apply: bool = False
    dry_run: bool = False
    # Task-05 P1: the sync endpoint must be able to address an already registered
    # repository (idempotent re-sync) and to pin the commit range it records.
    repo_id: int | None = None
    base_commit: str | None = None
    head_commit: str | None = None
    # Data-source lineage: a fork can be registered pointing at its upstream.
    parent_repository_id: int | None = None
    upstream_full_name: str | None = None
    # Scheduled-sync policy applied when the repository is first registered.
    auto_sync_enabled: bool | None = None
    sync_interval_minutes: int | None = None


class RepoSettingsUpdate(BaseModel):
    """Partial update for one repository: branch, lineage and sync schedule."""

    branch: str | None = None
    role: str | None = None
    enabled: bool | None = None
    upstream_full_name: str | None = None
    parent_repository_id: int | None = None
    auto_sync_enabled: bool | None = None
    sync_interval_minutes: int | None = None


class DistillReviewRequest(BaseModel):
    """Admin decision on a ``review_required`` distill task."""

    note: str | None = None


class SyncReportOut(BaseModel):
    repository: dict[str, Any] | None = None
    history: dict[str, Any] | None = None
    protected: bool = True
    applied: bool = False
    repository_name: str | None = None
    branch: str | None = None
    commit: str | None = None
    changes: list[dict[str, Any]] = Field(default_factory=list)
    official_overwritten: bool = False
    blocked: bool = False
    added: int = 0
    modified: int = 0
    unchanged: int = 0
    errors: list[str] = Field(default_factory=list)
    checks: dict[str, Any] = Field(default_factory=dict)
    report: dict[str, Any] = Field(default_factory=dict)


class DistillTaskOut(ORMModel):
    id: int
    question_id: int | None = None
    question_version_id: int | None = None
    status: str
    priority: int
    prompt: str | None = None
    error: str | None = None
    review_status: str | None = None


class DistillEnqueueRequest(BaseModel):
    qid: str | None = None
    question_id: int | None = None
    question_version_id: int | None = None
    priority: int = 0
    prompt: str | None = None


class AdminStatsOut(BaseModel):
    users: int = 0
    questions: int
    papers: int
    exams: int = 0
    sessions: int = 0
    answers: int = 0
    logs: int = 0
    distill_pending: int = 0
    repositories: int = 0
    occurrences: int = 0


# --------------------------------------------------------------------------- #
# admin: model configs
# --------------------------------------------------------------------------- #
class AdminModelOut(ORMModel):
    id: int
    name: str
    provider: str
    model: str
    base_url: str | None = None
    api_key_env: str | None = None
    api_key_masked: str | None = None
    enabled: bool = True
    configured: bool = False
    created_at: datetime


class AdminModelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    provider: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=128)
    base_url: str | None = None
    api_key_env: str | None = None
    enabled: bool = True


class AdminModelUpdate(BaseModel):
    provider: str | None = None
    model: str | None = None
    base_url: str | None = None
    api_key_env: str | None = None
    enabled: bool | None = None


class AdminModelTestOut(BaseModel):
    ok: bool = False
    latency_ms: int | None = None
    sample: str = ""
    error: str | None = None


# --------------------------------------------------------------------------- #
# admin: prompt versions
# --------------------------------------------------------------------------- #
class AdminPromptVersionOut(BaseModel):
    id: int
    version: str
    created_at: datetime
    preview: str = ""


class AdminPromptGroupOut(BaseModel):
    name: str
    latest_version: str
    version_count: int = 0
    updated_at: datetime | None = None
    versions: list[AdminPromptVersionOut] = Field(default_factory=list)


class AdminPromptDetailOut(ORMModel):
    id: int
    name: str
    version: str
    content: str
    created_at: datetime


class AdminPromptCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    version: str = Field(min_length=1, max_length=64)
    content: str = Field(min_length=1)


class AdminPromptPreviewRequest(BaseModel):
    qid: str = Field(min_length=1)


class AdminPromptPreviewOut(BaseModel):
    ok: bool = False
    sample: str = ""
    model_called: bool = False
    latency_ms: int | None = None
    error: str | None = None


# --------------------------------------------------------------------------- #
# admin: system logs
# --------------------------------------------------------------------------- #
class AdminLogOut(BaseModel):
    id: int
    level: str
    message: str
    context: Any = None
    created_at: datetime


class AdminLogListOut(BaseModel):
    items: list[AdminLogOut] = Field(default_factory=list)
    total: int = 0


class AdminLogDailyOut(BaseModel):
    date: str
    count: int = 0


class AdminLogSummaryOut(BaseModel):
    levels: dict[str, int] = Field(default_factory=dict)
    daily: list[AdminLogDailyOut] = Field(default_factory=list)
    total: int = 0


# --------------------------------------------------------------------------- #
# admin: settings
# --------------------------------------------------------------------------- #
class AdminSettingsOut(BaseModel):
    db_path: str = ""
    db_size_bytes: int = 0
    question_count: int = 0
    paper_count: int = 0
    knowledge_card_count: int = 0
    user_count: int = 0
    distill_pending: int = 0
    ai_base_url_masked: str | None = None
    ai_base_url: str | None = None
    ai_model: str | None = None
    ai_enabled: bool = False
    ai_api_key_masked: str | None = None
    ai_key_source: str | None = None
    allow_admin_self_register: bool = False
    github_staging_path: str | None = None
    data_dir: str = ""
    note: str | None = None


class AdminSettingsUpdate(BaseModel):
    """Partial update of admin settings.

    AI fields are stored in the database and encrypted; an environment variable
    with the same value still takes precedence at runtime.
    """

    allow_admin_self_register: bool | None = None
    ai_base_url: str | None = None
    ai_model: str | None = None
    ai_api_key: str | None = None
    clear_ai_api_key: bool = False


# --------------------------------------------------------------------------- #
# Task 05: knowledge review + publish batch
# --------------------------------------------------------------------------- #
class KnowledgeReviewRequest(BaseModel):
    """Body of ``POST /admin/knowledge/{version_id}/review``."""

    action: str | None = None
    note: str | None = None


class PublishBuildRequest(BaseModel):
    """Body of ``POST /admin/publish/build``; empty ``question_ids`` = pending set."""

    question_ids: list[int] | None = None
    note: str | None = None
