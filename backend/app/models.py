from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, synonym


class Base(DeclarativeBase):
    """Declarative base shared by the ORM and Alembic metadata."""


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class ArchiveMixin:
    """Soft-delete/archive markers for mutable core content only.

    User history tables must remain hard rows with RESTRICT foreign keys; they
    must never be soft-deleted or cascaded when a user is removed.
    """

    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_archived: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=func.false(), nullable=False, index=True
    )


JsonValue = dict[str, Any] | list[Any] | None


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    role: Mapped[str] = mapped_column(String(32), default="student", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_exam_papers: Mapped[list[ExamPaper]] = relationship(
        back_populates="created_by_user", foreign_keys="ExamPaper.created_by"
    )
    annotations: Mapped[list[QuestionAnnotation]] = relationship(back_populates="user")
    exam_sessions: Mapped[list[ExamSession]] = relationship(back_populates="user")
    answers: Mapped[list[UserAnswer]] = relationship(back_populates="user")
    wrong_questions: Mapped[list[WrongQuestion]] = relationship(back_populates="user")
    wrong_question_reviews: Mapped[list[WrongQuestionReview]] = relationship(back_populates="user")
    generated_questions: Mapped[list[GeneratedQuestion]] = relationship(back_populates="user")
    favorites: Mapped[list[Favorite]] = relationship(back_populates="user")
    study_records: Mapped[list[StudyRecord]] = relationship(back_populates="user")
    study_plans: Mapped[list[StudyPlan]] = relationship(back_populates="user")


class ExamPaper(ArchiveMixin, TimestampMixin, Base):
    __tablename__ = "exam_papers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    subject: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    config_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    question_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    region: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    source_sha: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False, index=True)

    created_by_user: Mapped[User | None] = relationship(
        back_populates="created_exam_papers", foreign_keys=[created_by]
    )
    exam_sessions: Mapped[list[ExamSession]] = relationship(back_populates="paper")
    questions: Mapped[list[PaperQuestion]] = relationship(
        back_populates="paper", cascade="all, delete-orphan"
    )
    source_files: Mapped[list[SourceFile]] = relationship(back_populates="paper")


class PaperQuestion(Base):
    __tablename__ = "paper_questions"
    __table_args__ = (
        UniqueConstraint("paper_id", "seq", name="uq_paper_questions_paper_seq"),
        Index("ix_paper_questions_module", "module"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    paper_id: Mapped[int] = mapped_column(
        ForeignKey("exam_papers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    question_no: Mapped[str | None] = mapped_column(String(32), nullable=True)
    module: Mapped[str | None] = mapped_column(String(64), nullable=True)
    second_level: Mapped[str | None] = mapped_column(String(64), nullable=True)
    section: Mapped[str | None] = mapped_column(String(64), nullable=True)
    material_key: Mapped[str | None] = mapped_column(String(128), nullable=True)

    paper: Mapped[ExamPaper] = relationship(back_populates="questions")
    question: Mapped[Question] = relationship(back_populates="papers")


class Question(ArchiveMixin, TimestampMixin, Base):
    __tablename__ = "questions"
    __table_args__ = (
        # m03685: the legacy globally-unique qid is intentionally relaxed so
        # the same qid can exist under different sources. Callers that need the
        # old semantics should filter on source_id="default".
        Index("ix_questions_qid", "qid"),
        UniqueConstraint("source_id", "source_qid", name="uq_questions_source_qid"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    qid: Mapped[str] = mapped_column(String(64), nullable=False)
    source_id: Mapped[str] = mapped_column(
        String(64), default="default", server_default="default", nullable=False
    )
    source_qid: Mapped[str] = mapped_column(
        String(128), default="", server_default="default", nullable=False
    )
    module: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    second_level: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    subject: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    question_type: Mapped[str] = mapped_column(
        String(32), default="single_choice", nullable=False, index=True
    )
    stem: Mapped[str] = mapped_column(Text, nullable=False)
    difficulty: Mapped[str | None] = mapped_column(String(32), nullable=True)
    options_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_file_path: Mapped[str | None] = mapped_column(Text, nullable=True, index=True)
    content_hash: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    normalized_hash: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    substantive_hash: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False, index=True)

    versions: Mapped[list[QuestionVersion]] = relationship(
        back_populates="question", cascade="all, delete-orphan"
    )
    materials: Mapped[list[QuestionMaterial]] = relationship(
        back_populates="question", cascade="all, delete-orphan"
    )
    images: Mapped[list[QuestionImage]] = relationship(
        back_populates="question", cascade="all, delete-orphan"
    )
    annotations: Mapped[list[QuestionAnnotation]] = relationship(back_populates="question")
    papers: Mapped[list[PaperQuestion]] = relationship(back_populates="question")
    session_questions: Mapped[list[ExamSessionQuestion]] = relationship(back_populates="question")
    answers: Mapped[list[UserAnswer]] = relationship(back_populates="question")
    wrong_questions: Mapped[list[WrongQuestion]] = relationship(back_populates="question")
    favorites: Mapped[list[Favorite]] = relationship(back_populates="question")
    study_records: Mapped[list[StudyRecord]] = relationship(back_populates="question")
    knowledge_links: Mapped[list[QuestionKnowledge]] = relationship(back_populates="question")
    option_rows: Mapped[list[QuestionOption]] = relationship(back_populates="question")
    events: Mapped[list[AnswerEvent]] = relationship(back_populates="question")


@event.listens_for(Question, "init", retval=False)
def _question_default_source(target, args, kwargs):  # noqa: ANN001 - SQLAlchemy hook
    """Backfill source_qid from qid for legacy callers constructing Question(qid=...)."""
    if kwargs.get("source_id") is None:
        kwargs["source_id"] = "default"
    if "source_qid" not in kwargs:
        qid = kwargs.get("qid")
        if qid is None and len(args) >= 2:
            qid = args[1]
        if qid is not None:
            kwargs["source_qid"] = qid


class QuestionVersion(Base):
    __tablename__ = "question_versions"
    __table_args__ = (
        Index("ix_question_versions_question_created", "question_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    qid: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    content_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    answer_snapshot: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    explanation_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    normalized_hash: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    substantive_hash: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    is_archived: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=func.false(), nullable=False, index=True
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    question: Mapped[Question] = relationship(back_populates="versions")
    session_questions: Mapped[list[ExamSessionQuestion]] = relationship(back_populates="version")
    answers: Mapped[list[UserAnswer]] = relationship(back_populates="version")
    option_rows: Mapped[list[QuestionOption]] = relationship(back_populates="question_version")
    events: Mapped[list[AnswerEvent]] = relationship(back_populates="question_version")
    distill_results: Mapped[list[DistillResult]] = relationship(back_populates="question_version")


class QuestionMaterial(Base):
    __tablename__ = "question_materials"
    __table_args__ = (
        UniqueConstraint("question_id", "material_key", name="uq_question_materials_question_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    qid: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    material_key: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    material_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)

    question: Mapped[Question] = relationship(back_populates="materials")
    images: Mapped[list[QuestionImage]] = relationship(
        back_populates="material", cascade="all, delete-orphan"
    )


class QuestionImage(Base):
    __tablename__ = "question_images"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    question_id: Mapped[int | None] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), nullable=True, index=True
    )
    material_id: Mapped[int | None] = mapped_column(
        ForeignKey("question_materials.id", ondelete="CASCADE"), nullable=True, index=True
    )
    qid: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    image_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    alt_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    question: Mapped[Question | None] = relationship(back_populates="images")
    material: Mapped[QuestionMaterial | None] = relationship(back_populates="images")


class QuestionAnnotation(TimestampMixin, Base):
    __tablename__ = "question_annotations"
    __table_args__ = (
        UniqueConstraint("user_id", "question_id", name="uq_question_annotations_user_question"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    qid: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    marks_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False, index=True)

    user: Mapped[User] = relationship(back_populates="annotations")
    question: Mapped[Question] = relationship(back_populates="annotations")


class KnowledgeSubject(ArchiveMixin, TimestampMixin, Base):
    __tablename__ = "knowledge_subjects"
    __table_args__ = (
        UniqueConstraint("code", name="uq_knowledge_subjects_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    aliases_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("knowledge_subjects.id", ondelete="SET NULL"), nullable=True, index=True
    )

    parent: Mapped[KnowledgeSubject | None] = relationship(
        remote_side="KnowledgeSubject.id", back_populates="children"
    )
    children: Mapped[list[KnowledgeSubject]] = relationship(back_populates="parent")
    points: Mapped[list[KnowledgePoint]] = relationship(back_populates="subject_ref")


class KnowledgePoint(TimestampMixin, Base):
    __tablename__ = "knowledge_points"
    __table_args__ = (
        UniqueConstraint("subject", "name", name="uq_knowledge_points_subject_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    subject: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    subject_id: Mapped[int | None] = mapped_column(
        ForeignKey("knowledge_subjects.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    aliases_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="SET NULL"), nullable=True, index=True
    )
    level: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    parent: Mapped[KnowledgePoint | None] = relationship(
        remote_side="KnowledgePoint.id", back_populates="children"
    )
    children: Mapped[list[KnowledgePoint]] = relationship(back_populates="parent")
    subject_ref: Mapped[KnowledgeSubject | None] = relationship(back_populates="points")
    cards: Mapped[list[KnowledgeCard]] = relationship(back_populates="point")
    question_links: Mapped[list[QuestionKnowledge]] = relationship(back_populates="point")
    outgoing_relations: Mapped[list[KnowledgeRelation]] = relationship(
        back_populates="from_point", foreign_keys="KnowledgeRelation.from_point_id"
    )
    incoming_relations: Mapped[list[KnowledgeRelation]] = relationship(
        back_populates="to_point", foreign_keys="KnowledgeRelation.to_point_id"
    )


class KnowledgeCard(ArchiveMixin, TimestampMixin, Base):
    __tablename__ = "knowledge_cards"
    __table_args__ = (
        Index("ix_knowledge_cards_point_status", "point_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    point_id: Mapped[int | None] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending_review", nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    current_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_hash: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    standard_point_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    source_qids_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    source_versions_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    review_status: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    metadata_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    subject: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    point: Mapped[KnowledgePoint | None] = relationship(back_populates="cards")
    versions: Mapped[list[KnowledgeCardVersion]] = relationship(
        back_populates="card", cascade="all, delete-orphan"
    )


class KnowledgeCardVersion(Base):
    __tablename__ = "knowledge_card_versions"
    __table_args__ = (
        UniqueConstraint("card_id", "version_no", name="uq_knowledge_card_versions_card_version"),
        Index("ix_knowledge_card_versions_card_status", "card_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    card_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_cards.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending_review", nullable=False, index=True)
    change_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_hash: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    metadata_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    card: Mapped[KnowledgeCard] = relationship(back_populates="versions")


class KnowledgeRelation(Base):
    __tablename__ = "knowledge_relations"
    __table_args__ = (
        UniqueConstraint(
            "from_point_id",
            "to_point_id",
            "relation_type",
            name="uq_knowledge_relation_point_pair",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    from_point_id: Mapped[int | None] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="CASCADE"), nullable=True, index=True
    )
    to_point_id: Mapped[int | None] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="CASCADE"), nullable=True, index=True
    )
    from_question_id: Mapped[int | None] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), nullable=True, index=True
    )
    relation_type: Mapped[str] = mapped_column(
        String(32), default="related", nullable=False, index=True
    )
    weight: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)

    from_point: Mapped[KnowledgePoint | None] = relationship(
        back_populates="outgoing_relations", foreign_keys=[from_point_id]
    )
    to_point: Mapped[KnowledgePoint | None] = relationship(
        back_populates="incoming_relations", foreign_keys=[to_point_id]
    )


class QuestionKnowledge(Base):
    __tablename__ = "question_knowledge"
    __table_args__ = (
        UniqueConstraint("question_id", "point_id", name="uq_question_knowledge_question_point"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    qid: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    point_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="CASCADE"), nullable=False, index=True
    )
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)

    question: Mapped[Question] = relationship(back_populates="knowledge_links")
    point: Mapped[KnowledgePoint] = relationship(back_populates="question_links")


class ExamSession(Base):
    __tablename__ = "exam_sessions"
    __table_args__ = (
        Index("ix_exam_sessions_user_status", "user_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    paper_id: Mapped[int | None] = mapped_column(
        ForeignKey("exam_papers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(32), default="in_progress", nullable=False, index=True)
    mode: Mapped[str] = mapped_column(String(32), default="practice", nullable=False, index=True)
    requested_mode: Mapped[str] = mapped_column(
        String(32),
        default="sequential",
        server_default="sequential",
        nullable=False,
        index=True,
    )
    requested_mode_source: Mapped[str] = mapped_column(
        String(32),
        default="legacy",
        server_default="legacy",
        nullable=False,
    )
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    total_questions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    current_index: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    finish_token: Mapped[str | None] = mapped_column(
        String(128), nullable=True, unique=True, index=True
    )
    auto_submitted: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=func.false(), nullable=False
    )
    client_finish_token: Mapped[str | None] = mapped_column(String(128), nullable=True)
    finish_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    finish_reason_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    score_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)

    user: Mapped[User] = relationship(back_populates="exam_sessions")
    paper: Mapped[ExamPaper | None] = relationship(back_populates="exam_sessions")
    session_questions: Mapped[list[ExamSessionQuestion]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )


class ExamSessionQuestion(Base):
    __tablename__ = "exam_session_questions"
    __table_args__ = (
        UniqueConstraint("session_id", "seq", name="uq_exam_session_questions_session_seq"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("exam_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    question_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("question_versions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    answer_snapshot: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    is_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    marked: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=func.false(), nullable=False
    )
    time_spent_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    option_order_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    correct_answer_snapshot: Mapped[JsonValue] = mapped_column(JSON, nullable=True)

    session: Mapped[ExamSession] = relationship(back_populates="session_questions")
    question: Mapped[Question] = relationship(back_populates="session_questions")
    version: Mapped[QuestionVersion | None] = relationship(back_populates="session_questions")
    events: Mapped[list[AnswerEvent]] = relationship(back_populates="session_question")


class UserAnswer(TimestampMixin, Base):
    __tablename__ = "user_answers"
    __table_args__ = (
        Index("ix_user_answers_user_question", "user_id", "question_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    session_id: Mapped[int | None] = mapped_column(
        ForeignKey("exam_sessions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    question_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("question_versions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    qid: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    answer_snapshot: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    is_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True, index=True)
    time_spent_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)

    user: Mapped[User] = relationship(back_populates="answers")
    question: Mapped[Question] = relationship(back_populates="answers")
    session: Mapped[ExamSession | None] = relationship()
    version: Mapped[QuestionVersion | None] = relationship(back_populates="answers")


class WrongQuestion(TimestampMixin, Base):
    __tablename__ = "wrong_questions"
    __table_args__ = (
        UniqueConstraint("user_id", "question_id", name="uq_wrong_questions_user_question"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    qid: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    wrong_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    last_wrong_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    mastery_status: Mapped[str] = mapped_column(
        String(32),
        default="learning",
        server_default="learning",
        nullable=False,
        index=True,
    )
    mastery_score: Mapped[float] = mapped_column(
        Float, default=0.0, server_default="0.0", nullable=False
    )
    mastered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ai_cause: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_review_outcome: Mapped[str | None] = mapped_column(String(32), nullable=True)

    user: Mapped[User] = relationship(back_populates="wrong_questions")
    question: Mapped[Question] = relationship(back_populates="wrong_questions")
    reviews: Mapped[list[WrongQuestionReview]] = relationship(back_populates="wrong_question")


class WrongQuestionReview(Base):
    """Append-only audit trail: every review attempt keeps its own row."""

    __tablename__ = "wrong_question_reviews"
    __table_args__ = (
        Index("ix_wrong_question_reviews_user_reviewed", "user_id", "reviewed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    wrong_question_id: Mapped[int] = mapped_column(
        ForeignKey("wrong_questions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    reviewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    wrong_again: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=func.false(), nullable=False
    )
    mastery_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    wrong_question: Mapped[WrongQuestion] = relationship(back_populates="reviews")
    user: Mapped[User] = relationship(back_populates="wrong_question_reviews")
    question: Mapped[Question] = relationship()


class GeneratedQuestion(Base):
    """AI-generated practice item; never conflated with official past papers."""

    __tablename__ = "generated_questions"
    __table_args__ = (
        UniqueConstraint("content_hash", name="uq_generated_questions_content_hash"),
        Index("ix_generated_questions_source_type", "source_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    point: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    difficulty: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    stem: Mapped[str] = mapped_column(Text, nullable=False)
    options_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    reasoning: Mapped[str | None] = mapped_column(Text, nullable=True)
    validation_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    is_ai_generated: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=func.true(), nullable=False, index=True
    )
    source_model: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    source_type: Mapped[str] = mapped_column(
        String(32),
        default="ai_generated",
        server_default="ai_generated",
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    content_hash: Mapped[str] = mapped_column(String(128), nullable=False)

    user: Mapped[User | None] = relationship(back_populates="generated_questions")


class Favorite(Base):
    __tablename__ = "favorites"
    __table_args__ = (
        UniqueConstraint("user_id", "question_id", name="uq_favorites_user_question"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    qid: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped[User] = relationship(back_populates="favorites")
    question: Mapped[Question] = relationship(back_populates="favorites")


class StudyRecord(Base):
    __tablename__ = "study_records"
    __table_args__ = (
        Index("ix_study_records_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id: Mapped[int | None] = mapped_column(
        ForeignKey("questions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    activity: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped[User] = relationship(back_populates="study_records")
    question: Mapped[Question | None] = relationship(back_populates="study_records")


class StudyPlan(TimestampMixin, Base):
    __tablename__ = "study_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    goal: Mapped[str | None] = mapped_column(Text, nullable=True)
    plan_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False, index=True)

    user: Mapped[User] = relationship(back_populates="study_plans")


class GithubRepository(ArchiveMixin, TimestampMixin, Base):
    __tablename__ = "github_repositories"
    __table_args__ = (
        UniqueConstraint("full_name", name="uq_github_repositories_full_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    branch: Mapped[str] = mapped_column(String(64), default="main", nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="remote", nullable=False, index=True)
    last_synced_commit: Mapped[str | None] = mapped_column(
        "last_sync_commit", String(128), nullable=True, index=True
    )
    last_sync_commit: Mapped[str | None] = synonym("last_synced_commit")  # type: ignore[assignment]
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    config_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    # Data-source lineage: a fork points at the repository it was forked from;
    # ``upstream_full_name`` keeps the owner/name even when the upstream row is
    # not registered locally (e.g. a read-only official upstream).
    parent_repository_id: Mapped[int | None] = mapped_column(
        ForeignKey("github_repositories.id", ondelete="SET NULL"), nullable=True, index=True
    )
    upstream_full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Per-repository scheduled sync (定时同步). The interval is in minutes; the
    # runner never syncs a repository more often than ``MIN_SYNC_INTERVAL_MINUTES``.
    auto_sync_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=func.false(), nullable=False, index=True
    )
    sync_interval_minutes: Mapped[int] = mapped_column(
        Integer, default=1440, server_default="1440", nullable=False
    )
    last_auto_sync_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    sync_history: Mapped[list[SyncHistory]] = relationship(back_populates="repository")
    source_files: Mapped[list[SourceFile]] = relationship(back_populates="repository")


class SyncHistory(Base):
    __tablename__ = "sync_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    repository_id: Mapped[int] = mapped_column(
        ForeignKey("github_repositories.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    commit_sha: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), default="running", nullable=False, index=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)

    repository: Mapped[GithubRepository] = relationship(back_populates="sync_history")
    changes: Mapped[list[SyncChange]] = relationship(back_populates="sync")


class SyncChange(Base):
    __tablename__ = "sync_changes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    history_id: Mapped[int] = mapped_column(
        "sync_id",
        ForeignKey("sync_history.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    path: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    change_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(32), default="applied", server_default="applied", nullable=False, index=True
    )
    sync_id: Mapped[int] = synonym("history_id")
    applied: Mapped[bool] = synonym("status")  # type: ignore[assignment]
    details_json: Mapped[JsonValue] = mapped_column(
        "detail_json", JSON, nullable=True
    )
    detail_json: Mapped[JsonValue] = synonym("details_json")
    qid: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    sync: Mapped[SyncHistory] = relationship(back_populates="changes")


class DistillTask(TimestampMixin, Base):
    __tablename__ = "distill_tasks"
    __table_args__ = (
        Index("ix_distill_tasks_status_priority", "status", "priority"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    question_id: Mapped[int | None] = mapped_column(
        ForeignKey("questions.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    question_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("question_versions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False, index=True)
    priority: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    task_type: Mapped[str] = mapped_column(String(32), default="distill", nullable=False, index=True)
    source_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    question_version_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    model_config_id: Mapped[int | None] = mapped_column(
        ForeignKey("model_configs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    prompt_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("prompt_versions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    prompt_version_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    input_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    output_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    review_status: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    locked_by: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    question: Mapped[Question | None] = relationship()
    question_version: Mapped[QuestionVersion | None] = relationship()
    model_config: Mapped[ModelConfig | None] = relationship(back_populates="distill_tasks")
    prompt_version: Mapped[PromptVersion | None] = relationship(back_populates="distill_tasks")


class PublishBatch(TimestampMixin, Base):
    __tablename__ = "publish_batches"
    __table_args__ = (
        UniqueConstraint("batch_no", name="uq_publish_batches_batch_no"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    batch_no: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False, index=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    affected_ids_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    validation_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    published_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UpdateReport(Base):
    __tablename__ = "update_reports"
    __table_args__ = (
        UniqueConstraint("report_no", name="uq_update_reports_report_no"),
        Index("ix_update_reports_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_no: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    repository: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    base_commit: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    head_commit: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    counts_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    distill_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    timing_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    exceptions_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    impact_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PromptVersion(Base):
    __tablename__ = "prompt_versions"
    __table_args__ = (
        UniqueConstraint("name", "version", name="uq_prompt_versions_name_version"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    system_prompt: Mapped[str | None] = synonym("content")  # type: ignore[assignment]
    user_prompt_template: Mapped[str] = synonym("content")  # type: ignore[assignment]
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    distill_tasks: Mapped[list[DistillTask]] = relationship(back_populates="prompt_version")


class ModelConfig(Base):
    __tablename__ = "model_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    base_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    api_key_env: Mapped[str | None] = mapped_column(String(128), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    distill_tasks: Mapped[list[DistillTask]] = relationship(back_populates="model_config")


class AiSettings(TimestampMixin, Base):
    """Singleton row holding AI credentials configured from the web UI.

    The API key is stored encrypted (see ``app.services.ai_credentials``); the
    plaintext is never written to the database or returned by the API. Values in
    the environment still win over this row, so an operator can pin a key
    without touching the UI.
    """

    __tablename__ = "ai_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    base_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Last four characters of the key, kept for display only ("sk-…9f2a").
    api_key_hint: Mapped[str | None] = mapped_column(String(16), nullable=True)
    updated_by: Mapped[int | None] = mapped_column(Integer, nullable=True)


class SystemLog(Base):
    __tablename__ = "system_logs"
    __table_args__ = (
        Index("ix_system_logs_level_created", "level", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    level: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    context_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class UserSetting(Base):
    __tablename__ = "user_settings"
    __table_args__ = (
        UniqueConstraint("user_id", "key", name="uq_user_settings_user_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    key: Mapped[str] = mapped_column(String(128), nullable=False)
    value_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped[User] = relationship()


class UserSession(Base):
    __tablename__ = "user_sessions"
    __table_args__ = (
        Index("ix_user_sessions_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped[User] = relationship()


class SourceFile(Base):
    __tablename__ = "source_files"
    __table_args__ = (
        UniqueConstraint("source_id", "path", name="uq_source_files_source_path"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[str] = mapped_column(
        String(64), default="default", server_default="default", nullable=False, index=True
    )
    path: Mapped[str] = mapped_column(Text, nullable=False)
    file_sha: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    repository_id: Mapped[int | None] = mapped_column(
        ForeignKey("github_repositories.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    paper_id: Mapped[int | None] = mapped_column(
        ForeignKey("exam_papers.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    metadata_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    repository: Mapped[GithubRepository | None] = relationship(back_populates="source_files")
    paper: Mapped[ExamPaper | None] = relationship(back_populates="source_files")


class QuestionOption(Base):
    __tablename__ = "question_options"
    __table_args__ = (
        UniqueConstraint("question_id", "option_key", name="uq_question_options_question_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    question_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("question_versions.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    option_key: Mapped[str] = mapped_column(String(16), nullable=False)
    option_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_correct: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=func.false(), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    extra_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    question: Mapped[Question] = relationship(back_populates="option_rows")
    question_version: Mapped[QuestionVersion | None] = relationship()


class AnswerEvent(Base):
    __tablename__ = "answer_events"
    __table_args__ = (
        Index("ix_answer_events_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    session_id: Mapped[int | None] = mapped_column(
        ForeignKey("exam_sessions.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    session_question_id: Mapped[int | None] = mapped_column(
        ForeignKey("exam_session_questions.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    question_id: Mapped[int | None] = mapped_column(
        ForeignKey("questions.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    question_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("question_versions.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    qid: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    source_id: Mapped[str] = mapped_column(
        String(64), default="default", server_default="default", nullable=False, index=True
    )
    source_qid: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(
        String(32), default="answered", nullable=False, index=True
    )
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    answer_snapshot: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    is_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True, index=True)
    time_spent_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    metadata_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped[User | None] = relationship()
    session: Mapped[ExamSession | None] = relationship()
    session_question: Mapped[ExamSessionQuestion | None] = relationship(back_populates="events")
    question: Mapped[Question | None] = relationship(back_populates="events")
    question_version: Mapped[QuestionVersion | None] = relationship()


class ExamReport(Base):
    __tablename__ = "exam_reports"
    __table_args__ = (
        Index("ix_exam_reports_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    session_id: Mapped[int | None] = mapped_column(
        ForeignKey("exam_sessions.id", ondelete="RESTRICT"), nullable=True, index=True, unique=True
    )
    status: Mapped[str] = mapped_column(
        String(32), default="completed", nullable=False, index=True
    )
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    correct_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    summary_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    answers_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    question_versions_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    snapshot_hash: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    metadata_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped[User] = relationship()
    session: Mapped[ExamSession | None] = relationship()


class DistillResult(Base):
    __tablename__ = "distill_results"
    __table_args__ = (
        Index("ix_distill_results_task_status", "task_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[int | None] = mapped_column(
        ForeignKey("distill_tasks.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    question_id: Mapped[int | None] = mapped_column(
        ForeignKey("questions.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    question_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("question_versions.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False, index=True)
    result_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    review_status: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    task: Mapped[DistillTask | None] = relationship()
    question: Mapped[Question | None] = relationship()
    question_version: Mapped[QuestionVersion | None] = relationship()


class AiCallLog(Base):
    __tablename__ = "ai_call_logs"
    __table_args__ = (
        Index("ix_ai_call_logs_provider_created", "provider", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    task_id: Mapped[int | None] = mapped_column(
        ForeignKey("distill_tasks.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    operation: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="success", nullable=False, index=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped[User | None] = relationship()
    task: Mapped[DistillTask | None] = relationship()


class DailyStatistic(Base):
    __tablename__ = "daily_statistics"
    __table_args__ = (
        UniqueConstraint("stat_date", "user_id", "scope", name="uq_daily_statistics_day_user_scope"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    stat_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    scope: Mapped[str] = mapped_column(String(32), default="all", nullable=False)
    questions_answered: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    questions_correct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sessions_finished: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    study_seconds: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    metrics_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped[User | None] = relationship()


class KnowledgeStatistic(Base):
    __tablename__ = "knowledge_statistics"
    __table_args__ = (
        UniqueConstraint("point_id", "stat_date", name="uq_knowledge_statistics_point_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    point_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    stat_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    question_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    answer_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    correct_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    mastery_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    metrics_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    point: Mapped[KnowledgePoint] = relationship()


# Compatibility aliases for service modules that use shorter names. They do not
# create additional tables; the canonical table names remain the m00738 names.
FavoriteQuestion = Favorite
RepoConfig = GithubRepository
GithubSyncState = GithubRepository
PracticeSession = ExamSession
GeneratedPracticeQuestion = GeneratedQuestion
ExamAnswer = ExamSessionQuestion
AiDistillationQueue = DistillTask
StudyEvent = StudyRecord
WrongQuestionEvent = WrongQuestion
SessionQuestion = ExamSessionQuestion
Repositories = GithubRepository


__all__ = [
    "Base",
    "User",
    "ExamPaper",
    "PaperQuestion",
    "Question",
    "QuestionVersion",
    "QuestionMaterial",
    "QuestionImage",
    "QuestionAnnotation",
    "KnowledgePoint",
    "KnowledgeCard",
    "KnowledgeRelation",
    "QuestionKnowledge",
    "ExamSession",
    "ExamSessionQuestion",
    "UserAnswer",
    "WrongQuestion",
    "WrongQuestionReview",
    "GeneratedQuestion",
    "Favorite",
    "StudyRecord",
    "StudyPlan",
    "GithubRepository",
    "SyncHistory",
    "SyncChange",
    "DistillTask",
    "PromptVersion",
    "ModelConfig",
    "SystemLog",
    "UserSetting",
    "UserSession",
    "SourceFile",
    "QuestionOption",
    "KnowledgeSubject",
    "KnowledgeCardVersion",
    "AnswerEvent",
    "ExamReport",
    "DistillResult",
    "AiCallLog",
    "DailyStatistic",
    "KnowledgeStatistic",
    "ArchiveMixin",
    "FavoriteQuestion",
    "RepoConfig",
    "GithubSyncState",
    "PracticeSession",
    "GeneratedPracticeQuestion",
    "ExamAnswer",
    "AiDistillationQueue",
    "StudyEvent",
    "WrongQuestionEvent",
    "SessionQuestion",
    "Repositories",
]
