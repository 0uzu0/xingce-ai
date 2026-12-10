"""Pydantic request and response models for the /api/v1 surface."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class HealthOut(BaseModel):
    status: str
    questions: int | None = None
    papers: int | None = None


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
    mode: str = "practice"
    paper_id: int | None = None
    qid: str | None = None
    qids: list[str] | None = None
    module: str | None = None
    second_level: str | None = None
    limit: int = Field(default=10, ge=1, le=200)
    total_questions: int | None = Field(default=None, ge=1, le=200)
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
    question: QuestionOut | None = None


class SessionOut(ORMModel):
    id: int
    user_id: int
    paper_id: int | None = None
    status: str
    mode: str
    started_at: datetime
    finished_at: datetime | None = None
    score_json: dict[str, Any] | None = None
    questions: list[SessionQuestionOut] = Field(default_factory=list)


class AnswerRequest(BaseModel):
    question_id: int | None = None
    answer: Any
    time_spent_seconds: int | None = Field(default=None, ge=0)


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
    paper_id: int | None = None
    total: int
    answered: int
    correct: int
    accuracy: float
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
    stem: str | None = None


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
