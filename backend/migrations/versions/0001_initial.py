"""Initial schema for xingce-ai.

Revision ID: 0001
Revises: None
Create Date: 2026-12-10

Creates the complete application schema only. Data seeding and fixture content
are intentionally out of scope.

Task 03 note: this revision is kept byte-for-byte compatible with existing
databases/tests. The task-03 tables and columns are added incrementally by
0002_task03_schema.py.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import sqlite

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(sqlite.JSON(), "sqlite")


def _timestamp_columns(*, server_default: bool = True) -> list[sa.Column]:
    kwargs = {"nullable": False}
    if server_default:
        kwargs["server_default"] = sa.func.now()
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), **kwargs),
        sa.Column("updated_at", sa.DateTime(timezone=True), **kwargs),
    ]


def _created_column() -> sa.Column:
    return sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
    )


def _ts(*names: str) -> list[sa.Column]:
    return [
        sa.Column(
            name,
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        )
        for name in names
    ]


def upgrade() -> None:
    # Users
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(128), nullable=True),
        sa.Column("role", sa.String(32), nullable=False, server_default="student"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_ts("created_at", "updated_at"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )

    # Exam papers and question bank
    op.create_table(
        "exam_papers",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("subject", sa.String(64), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("config_json", JSON, nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("question_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("region", sa.String(64), nullable=True),
        sa.Column("source_sha", sa.String(128), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        *_ts("created_at", "updated_at"),
    )
    for column in ("subject", "year", "region", "source_sha", "status", "created_at", "updated_at"):
        op.create_index(f"ix_exam_papers_{column}", "exam_papers", [column])

    op.create_table(
        "paper_questions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("paper_id", sa.Integer(), sa.ForeignKey("exam_papers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("question_no", sa.Integer(), nullable=True),
        sa.Column("module", sa.String(128), nullable=True),
        sa.Column("second_level", sa.String(128), nullable=True),
        sa.Column("section", sa.String(128), nullable=True),
        sa.Column("material_key", sa.String(128), nullable=True),
        _created_column(),
        sa.UniqueConstraint("paper_id", "seq", name="uq_paper_questions_paper_seq"),
    )
    for column in ("module", "second_level", "section", "material_key"):
        op.create_index(f"ix_paper_questions_{column}", "paper_questions", [column])

    op.create_table(
        "questions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("qid", sa.String(64), nullable=False),
        sa.Column("question_type", sa.String(64), nullable=True),
        sa.Column("subject", sa.String(64), nullable=True),
        sa.Column("difficulty", sa.String(32), nullable=True),
        sa.Column("module", sa.String(128), nullable=True),
        sa.Column("second_level", sa.String(128), nullable=True),
        sa.Column("stem", sa.Text(), nullable=False),
        sa.Column("options_json", JSON, nullable=True),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("source", sa.Text(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("content_hash", sa.String(128), nullable=True),
        sa.Column("normalized_hash", sa.String(128), nullable=True),
        *_ts("created_at", "updated_at"),
        sa.UniqueConstraint("qid", name="uq_questions_qid"),
    )
    for column in ("qid", "question_type", "subject", "difficulty", "module", "second_level", "status", "content_hash", "created_at", "updated_at"):
        op.create_index(f"ix_questions_{column}", "questions", [column])
    op.create_index("ix_questions_subject_type_status", "questions", ["subject", "question_type", "status"])
    op.create_index("ix_questions_normalized_hash", "questions", ["normalized_hash"])

    op.create_table(
        "question_versions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("content_json", JSON, nullable=False),
        sa.Column("answer_snapshot", JSON, nullable=True),
        sa.Column("explanation_snapshot", sa.Text(), nullable=True),
        sa.Column("normalized_hash", sa.String(128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("question_id", "version_no", name="uq_question_versions_question_version"),
    )
    for column in ("question_id", "normalized_hash"):
        op.create_index(f"ix_question_versions_{column}", "question_versions", [column])

    op.create_table(
        "question_materials",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("qid", sa.String(64), nullable=False),
        sa.Column("material_key", sa.String(128), nullable=True),
        sa.Column("material_type", sa.String(64), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("source_path", sa.Text(), nullable=True),
        sa.Column("metadata_json", JSON, nullable=True),
        *_ts("created_at", "updated_at"),
    )
    for column in ("question_id", "qid", "material_key"):
        op.create_index(f"ix_question_materials_{column}", "question_materials", [column])

    op.create_table(
        "question_images",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id", ondelete="CASCADE"), nullable=True),
        sa.Column("material_id", sa.Integer(), sa.ForeignKey("question_materials.id", ondelete="CASCADE"), nullable=True),
        sa.Column("qid", sa.String(64), nullable=True),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("image_type", sa.String(32), nullable=True),
        sa.Column("alt_text", sa.Text(), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        _created_column(),
    )
    for column in ("question_id", "material_id", "qid"):
        op.create_index(f"ix_question_images_{column}", "question_images", [column])

    op.create_table(
        "question_annotations",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("qid", sa.String(64), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("marks_json", JSON, nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="open"),
        *_ts("created_at", "updated_at"),
        sa.UniqueConstraint("user_id", "question_id", name="uq_question_annotations_user_question"),
    )
    for column in ("user_id", "question_id", "qid", "status"):
        op.create_index(f"ix_question_annotations_{column}", "question_annotations", [column])

    # Knowledge graph
    op.create_table(
        "knowledge_points",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("subject", sa.String(64), nullable=True),
        sa.Column("parent_id", sa.Integer(), sa.ForeignKey("knowledge_points.id", ondelete="SET NULL"), nullable=True),
        sa.Column("level", sa.Integer(), nullable=False, server_default="1"),
        *_ts("created_at", "updated_at"),
        sa.UniqueConstraint("subject", "name", name="uq_knowledge_points_subject_name"),
    )
    for column in ("name", "subject", "parent_id"):
        op.create_index(f"ix_knowledge_points_{column}", "knowledge_points", [column])

    op.create_table(
        "knowledge_cards",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("point_id", sa.Integer(), sa.ForeignKey("knowledge_points.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending_review"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("source_hash", sa.String(128), nullable=True),
        *_ts("created_at", "updated_at"),
    )
    op.create_index("ix_knowledge_cards_point_id", "knowledge_cards", ["point_id"])
    op.create_index("ix_knowledge_cards_status", "knowledge_cards", ["status"])
    op.create_index("ix_knowledge_cards_source_hash", "knowledge_cards", ["source_hash"])
    op.create_index("ix_knowledge_cards_point_status", "knowledge_cards", ["point_id", "status"])

    op.create_table(
        "knowledge_relations",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("from_point_id", sa.Integer(), sa.ForeignKey("knowledge_points.id", ondelete="CASCADE"), nullable=True),
        sa.Column("to_point_id", sa.Integer(), sa.ForeignKey("knowledge_points.id", ondelete="CASCADE"), nullable=True),
        sa.Column("from_question_id", sa.Integer(), sa.ForeignKey("questions.id", ondelete="CASCADE"), nullable=True),
        sa.Column("to_question_id", sa.Integer(), sa.ForeignKey("questions.id", ondelete="CASCADE"), nullable=True),
        sa.Column("relation_type", sa.String(32), nullable=False),
        sa.Column("weight", sa.Float(), nullable=True),
        sa.Column("metadata_json", JSON, nullable=True),
        _created_column(),
        sa.UniqueConstraint("from_point_id", "to_point_id", "relation_type", name="uq_knowledge_relation_point_pair"),
    )
    for column in ("from_point_id", "to_point_id", "from_question_id", "to_question_id", "relation_type"):
        op.create_index(f"ix_knowledge_relations_{column}", "knowledge_relations", [column])

    op.create_table(
        "question_knowledge",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("qid", sa.String(64), nullable=True),
        sa.Column("point_id", sa.Integer(), sa.ForeignKey("knowledge_points.id", ondelete="CASCADE"), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("source", sa.String(64), nullable=True),
        _created_column(),
        sa.UniqueConstraint("question_id", "point_id", name="uq_question_knowledge_question_point"),
    )
    for column in ("question_id", "qid", "point_id"):
        op.create_index(f"ix_question_knowledge_{column}", "question_knowledge", [column])

    # Learning activity
    op.create_table(
        "exam_sessions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("paper_id", sa.Integer(), sa.ForeignKey("exam_papers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="in_progress"),
        sa.Column("mode", sa.String(32), nullable=False, server_default="practice"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("score_json", JSON, nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
    )
    for column in ("user_id", "paper_id", "status", "mode"):
        op.create_index(f"ix_exam_sessions_{column}", "exam_sessions", [column])
    op.create_index("ix_exam_sessions_user_status", "exam_sessions", ["user_id", "status"])

    op.create_table(
        "exam_session_questions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("exam_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("question_version_id", sa.Integer(), sa.ForeignKey("question_versions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("answer_snapshot", JSON, nullable=True),
        sa.Column("is_correct", sa.Boolean(), nullable=True),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("session_id", "seq", name="uq_exam_session_questions_session_seq"),
    )
    for column in ("session_id", "question_id", "question_version_id"):
        op.create_index(f"ix_exam_session_questions_{column}", "exam_session_questions", [column])

    op.create_table(
        "user_answers",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("exam_sessions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("question_version_id", sa.Integer(), sa.ForeignKey("question_versions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("qid", sa.String(64), nullable=True),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("answer_snapshot", JSON, nullable=True),
        sa.Column("is_correct", sa.Boolean(), nullable=True),
        sa.Column("time_spent_seconds", sa.Integer(), nullable=True),
        *_ts("created_at", "updated_at"),
    )
    for column in ("user_id", "question_id", "session_id", "question_version_id", "qid", "is_correct"):
        op.create_index(f"ix_user_answers_{column}", "user_answers", [column])
    op.create_index("ix_user_answers_user_question", "user_answers", ["user_id", "question_id"])

    op.create_table(
        "wrong_questions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("qid", sa.String(64), nullable=True),
        sa.Column("wrong_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("last_wrong_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("last_reviewed_at", sa.DateTime(timezone=True), nullable=True),
        *_ts("created_at", "updated_at"),
        sa.UniqueConstraint("user_id", "question_id", name="uq_wrong_questions_user_question"),
    )
    for column in ("user_id", "question_id", "qid", "resolved"):
        op.create_index(f"ix_wrong_questions_{column}", "wrong_questions", [column])

    op.create_table(
        "favorites",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("qid", sa.String(64), nullable=True),
        _created_column(),
        sa.UniqueConstraint("user_id", "question_id", name="uq_favorites_user_question"),
    )
    for column in ("user_id", "question_id", "qid"):
        op.create_index(f"ix_favorites_{column}", "favorites", [column])

    op.create_table(
        "study_records",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("activity", sa.String(64), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("is_correct", sa.Boolean(), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        _created_column(),
    )
    for column in ("user_id", "question_id", "activity"):
        op.create_index(f"ix_study_records_{column}", "study_records", [column])
    op.create_index("ix_study_records_user_created", "study_records", ["user_id", "created_at"])

    op.create_table(
        "study_plans",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("plan_json", JSON, nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        *_ts("created_at", "updated_at"),
    )
    for column in ("user_id", "status"):
        op.create_index(f"ix_study_plans_{column}", "study_plans", [column])

    # Sync, distillation, and audit
    op.create_table(
        "github_repositories",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("branch", sa.String(128), nullable=False, server_default="main"),
        sa.Column("role", sa.String(32), nullable=True),
        sa.Column("last_sync_commit", sa.String(128), nullable=True),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        *_ts("created_at", "updated_at"),
        sa.UniqueConstraint("full_name", name="uq_github_repositories_full_name"),
    )
    for column in ("full_name", "role", "last_sync_commit"):
        op.create_index(f"ix_github_repositories_{column}", "github_repositories", [column])

    op.create_table(
        "sync_history",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("repository_id", sa.Integer(), sa.ForeignKey("github_repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("summary_json", JSON, nullable=True),
        sa.Column("commit_sha", sa.String(128), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
    )
    for column in ("repository_id", "status", "commit_sha"):
        op.create_index(f"ix_sync_history_{column}", "sync_history", [column])
    op.create_index("ix_sync_history_repository_started", "sync_history", ["repository_id", "started_at"])

    op.create_table(
        "sync_changes",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("history_id", sa.Integer(), sa.ForeignKey("sync_history.id", ondelete="CASCADE"), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("change_type", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("details_json", JSON, nullable=True),
        sa.Column("qid", sa.String(64), nullable=True),
        _created_column(),
    )
    for column in ("history_id", "change_type", "status", "qid"):
        op.create_index(f"ix_sync_changes_{column}", "sync_changes", [column])
    op.create_index("ix_sync_changes_history_type", "sync_changes", ["history_id", "change_type"])

    op.create_table(
        "prompt_versions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("version", sa.String(64), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        _created_column(),
        sa.UniqueConstraint("name", "version", name="uq_prompt_versions_name_version"),
    )
    op.create_index("ix_prompt_versions_name", "prompt_versions", ["name"])

    op.create_table(
        "model_configs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("base_url", sa.Text(), nullable=True),
        sa.Column("api_key_env", sa.String(128), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        _created_column(),
        sa.UniqueConstraint("name", name="uq_model_configs_name"),
    )
    for column in ("name", "provider", "enabled"):
        op.create_index(f"ix_model_configs_{column}", "model_configs", [column])

    op.create_table(
        "distill_tasks",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("question_version_id", sa.Integer(), sa.ForeignKey("question_versions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("prompt", sa.Text(), nullable=True),
        sa.Column("input_json", JSON, nullable=True),
        sa.Column("output_json", JSON, nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("model_config_id", sa.Integer(), sa.ForeignKey("model_configs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("prompt_version_id", sa.Integer(), sa.ForeignKey("prompt_versions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="pending_review"),
        *_ts("created_at", "updated_at"),
    )
    for column in ("question_id", "question_version_id", "status", "model_config_id", "prompt_version_id", "review_status"):
        op.create_index(f"ix_distill_tasks_{column}", "distill_tasks", [column])
    op.create_index("ix_distill_tasks_status_priority", "distill_tasks", ["status", "priority"])

    op.create_table(
        "system_logs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("level", sa.String(32), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("context_json", JSON, nullable=True),
        _created_column(),
    )
    op.create_index("ix_system_logs_level", "system_logs", ["level"])
    op.create_index("ix_system_logs_level_created", "system_logs", ["level", "created_at"])


def downgrade() -> None:
    op.drop_table("system_logs")
    op.drop_table("distill_tasks")
    op.drop_table("model_configs")
    op.drop_table("prompt_versions")
    op.drop_table("sync_changes")
    op.drop_table("sync_history")
    op.drop_table("github_repositories")
    op.drop_table("study_plans")
    op.drop_table("study_records")
    op.drop_table("favorites")
    op.drop_table("wrong_questions")
    op.drop_table("user_answers")
    op.drop_table("exam_session_questions")
    op.drop_table("exam_sessions")
    op.drop_table("paper_questions")
    op.drop_table("question_knowledge")
    op.drop_table("knowledge_relations")
    op.drop_table("knowledge_cards")
    op.drop_table("knowledge_points")
    op.drop_table("question_annotations")
    op.drop_table("question_images")
    op.drop_table("question_materials")
    op.drop_table("question_versions")
    op.drop_table("questions")
    op.drop_table("exam_papers")
    op.drop_table("users")
