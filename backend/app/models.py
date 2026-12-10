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
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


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
    favorites: Mapped[list[Favorite]] = relationship(back_populates="user")
    study_records: Mapped[list[StudyRecord]] = relationship(back_populates="user")
    study_plans: Mapped[list[StudyPlan]] = relationship(back_populates="user")


class ExamPaper(TimestampMixin, Base):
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


class PaperQuestion(Base):
    __tablename__ = "paper_questions"
    __table_args__ = (
        UniqueConstraint("paper_id", "seq", name="uq_paper_questions_paper_seq"),
        Index("ix_paper_questions_module", "module"),
        Index("ix_paper_questions_second_level", "second_level"),
        Index("ix_paper_questions_section", "section"),
        Index("ix_paper_questions_material_key", "material_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    paper_id: Mapped[int] = mapped_column(ForeignKey("exam_papers.id", ondelete="CASCADE"), nullable=False)
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    question_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    module: Mapped[str | None] = mapped_column(String(128), nullable=True)
    second_level: Mapped[str | None] = mapped_column(String(128), nullable=True)
    section: Mapped[str | None] = mapped_column(String(128), nullable=True)
    material_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    paper: Mapped[ExamPaper] = relationship(back_populates="questions")
    question: Mapped[Question] = relationship(back_populates="paper_occurrences")


class Question(TimestampMixin, Base):
    __tablename__ = "questions"
    __table_args__ = (
        UniqueConstraint("qid", name="uq_questions_qid"),
        Index("ix_questions_subject_type_status", "subject", "question_type", "status"),
        Index("ix_questions_normalized_hash", "normalized_hash"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    qid: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    question_type: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    subject: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    difficulty: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    module: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    second_level: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    stem: Mapped[str] = mapped_column(Text, nullable=False)
    options_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False, index=True)
    content_hash: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    normalized_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)

    versions: Mapped[list[QuestionVersion]] = relationship(
        back_populates="question", cascade="all, delete-orphan"
    )
    paper_occurrences: Mapped[list[PaperQuestion]] = relationship(
        back_populates="question", cascade="all, delete-orphan"
    )
    materials: Mapped[list[QuestionMaterial]] = relationship(
        back_populates="question", cascade="all, delete-orphan"
    )
    images: Mapped[list[QuestionImage]] = relationship(
        back_populates="question", cascade="all, delete-orphan"
    )
    annotations: Mapped[list[QuestionAnnotation]] = relationship(back_populates="question")
    knowledge_links: Mapped[list[QuestionKnowledge]] = relationship(
        back_populates="question", cascade="all, delete-orphan"
    )
    session_questions: Mapped[list[ExamSessionQuestion]] = relationship(back_populates="question")
    answers: Mapped[list[UserAnswer]] = relationship(back_populates="question")
    wrong_questions: Mapped[list[WrongQuestion]] = relationship(back_populates="question")
    favorites: Mapped[list[Favorite]] = relationship(back_populates="question")
    study_records: Mapped[list[StudyRecord]] = relationship(back_populates="question")
    distill_tasks: Mapped[list[DistillTask]] = relationship(back_populates="question")


class QuestionVersion(Base):
    __tablename__ = "question_versions"
    __table_args__ = (
        UniqueConstraint("question_id", "version_no", name="uq_question_versions_question_version"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    content_json: Mapped[JsonValue] = mapped_column(JSON, nullable=False)
    answer_snapshot: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    explanation_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    normalized_hash: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    question: Mapped[Question] = relationship(back_populates="versions")
    session_questions: Mapped[list[ExamSessionQuestion]] = relationship(back_populates="version")
    answers: Mapped[list[UserAnswer]] = relationship(back_populates="version")
    distill_tasks: Mapped[list[DistillTask]] = relationship(back_populates="version")


class QuestionMaterial(TimestampMixin, Base):
    __tablename__ = "question_materials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    qid: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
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


class KnowledgePoint(TimestampMixin, Base):
    __tablename__ = "knowledge_points"
    __table_args__ = (
        UniqueConstraint("subject", "name", name="uq_knowledge_points_subject_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    subject: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="SET NULL"), nullable=True, index=True
    )
    level: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    parent: Mapped[KnowledgePoint | None] = relationship(
        remote_side="KnowledgePoint.id", back_populates="children"
    )
    children: Mapped[list[KnowledgePoint]] = relationship(back_populates="parent")
    cards: Mapped[list[KnowledgeCard]] = relationship(back_populates="point")
    question_links: Mapped[list[QuestionKnowledge]] = relationship(back_populates="point")
    outgoing_relations: Mapped[list[KnowledgeRelation]] = relationship(
        back_populates="from_point", foreign_keys="KnowledgeRelation.from_point_id"
    )
    incoming_relations: Mapped[list[KnowledgeRelation]] = relationship(
        back_populates="to_point", foreign_keys="KnowledgeRelation.to_point_id"
    )


class KnowledgeCard(TimestampMixin, Base):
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
    source_hash: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)

    point: Mapped[KnowledgePoint | None] = relationship(back_populates="cards")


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
    to_question_id: Mapped[int | None] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), nullable=True, index=True
    )
    relation_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    weight: Mapped[float | None] = mapped_column(Float, nullable=True)
    metadata_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    from_point: Mapped[KnowledgePoint | None] = relationship(
        back_populates="outgoing_relations", foreign_keys=[from_point_id]
    )
    to_point: Mapped[KnowledgePoint | None] = relationship(
        back_populates="incoming_relations", foreign_keys=[to_point_id]
    )
    from_question: Mapped[Question | None] = relationship(foreign_keys=[from_question_id])
    to_question: Mapped[Question | None] = relationship(foreign_keys=[to_question_id])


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
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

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

    session: Mapped[ExamSession] = relationship(back_populates="session_questions")
    question: Mapped[Question] = relationship(back_populates="session_questions")
    version: Mapped[QuestionVersion | None] = relationship(back_populates="session_questions")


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

    user: Mapped[User] = relationship(back_populates="wrong_questions")
    question: Mapped[Question] = relationship(back_populates="wrong_questions")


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
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    plan_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False, index=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    user: Mapped[User] = relationship(back_populates="study_plans")


class GithubRepository(TimestampMixin, Base):
    __tablename__ = "github_repositories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    branch: Mapped[str] = mapped_column(String(128), default="main", nullable=False)
    role: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    last_sync_commit: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    sync_history: Mapped[list[SyncHistory]] = relationship(
        back_populates="repository", cascade="all, delete-orphan"
    )


class SyncHistory(Base):
    __tablename__ = "sync_history"
    __table_args__ = (
        Index("ix_sync_history_repository_started", "repository_id", "started_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    repository_id: Mapped[int] = mapped_column(
        ForeignKey("github_repositories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    summary_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    commit_sha: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    repository: Mapped[GithubRepository] = relationship(back_populates="sync_history")
    changes: Mapped[list[SyncChange]] = relationship(
        back_populates="history", cascade="all, delete-orphan"
    )


class SyncChange(Base):
    __tablename__ = "sync_changes"
    __table_args__ = (
        Index("ix_sync_changes_history_type", "history_id", "change_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    history_id: Mapped[int] = mapped_column(
        ForeignKey("sync_history.id", ondelete="CASCADE"), nullable=False, index=True
    )
    path: Mapped[str] = mapped_column(Text, nullable=False)
    change_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    details_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    qid: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    history: Mapped[SyncHistory] = relationship(back_populates="changes")


class DistillTask(TimestampMixin, Base):
    __tablename__ = "distill_tasks"
    __table_args__ = (
        Index("ix_distill_tasks_status_priority", "status", "priority"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    question_id: Mapped[int | None] = mapped_column(
        ForeignKey("questions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    question_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("question_versions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False, index=True)
    priority: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    input_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    output_json: Mapped[JsonValue] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_config_id: Mapped[int | None] = mapped_column(
        ForeignKey("model_configs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    prompt_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("prompt_versions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    review_status: Mapped[str] = mapped_column(
        String(32), default="pending_review", nullable=False, index=True
    )

    question: Mapped[Question | None] = relationship(back_populates="distill_tasks")
    version: Mapped[QuestionVersion | None] = relationship(back_populates="distill_tasks")
    model_config: Mapped[ModelConfig | None] = relationship(back_populates="distill_tasks")
    prompt_version: Mapped[PromptVersion | None] = relationship(back_populates="distill_tasks")


class PromptVersion(Base):
    __tablename__ = "prompt_versions"
    __table_args__ = (
        UniqueConstraint("name", "version", name="uq_prompt_versions_name_version"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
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


# Compatibility aliases for service modules that use shorter names. They do not
# create additional tables; the canonical table names remain the m00738 names.
FavoriteQuestion = Favorite
RepoConfig = GithubRepository
GithubSyncState = GithubRepository
PracticeSession = ExamSession
ExamAnswer = ExamSessionQuestion
AiDistillationQueue = DistillTask
StudyEvent = StudyRecord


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
    "FavoriteQuestion",
    "RepoConfig",
    "GithubSyncState",
    "PracticeSession",
    "ExamAnswer",
    "AiDistillationQueue",
    "StudyEvent",
]
