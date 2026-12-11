"""Task-03 incremental schema for xingce-ai.

Revision ID: 0002
Revises: 0001

Adds the 12 tables required by task 03 plus soft-delete/archive markers,
source-qualified question identity and knowledge-card version history.

SQLite note: SQLite cannot DROP/CREATE a named UNIQUE constraint in place. The
`questions` table is therefore rebuilt inside a batch_alter_table operation so
existing rows are preserved. Sources are backfilled with "default" and
source_qid with the legacy qid before the new (source_id, source_qid) unique
constraint is created. All other additions use plain ALTER TABLE-compatible
operations.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import sqlite

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(sqlite.JSON(), "sqlite")


def _created() -> sa.Column:
    return sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
    )


def _archive_columns() -> list[sa.Column]:
    return [
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "is_archived",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    ]


def _add_archive(table: str) -> None:
    op.add_column(table, sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(table, sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        table,
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index(f"ix_{table}_is_archived", table, ["is_archived"])


def _drop_archive(table: str) -> None:
    op.drop_index(f"ix_{table}_is_archived", table_name=table)
    op.drop_column(table, "is_archived")
    op.drop_column(table, "archived_at")
    op.drop_column(table, "deleted_at")


def _create_tables() -> None:
    op.create_table(
        "knowledge_subjects",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("aliases_json", JSON, nullable=True),
        sa.Column(
            "parent_id",
            sa.Integer(),
            sa.ForeignKey("knowledge_subjects.id", ondelete="SET NULL"),
            nullable=True,
        ),
        *_archive_columns(),
        _created(),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("code", name="uq_knowledge_subjects_code"),
    )
    for column in ("name", "parent_id", "is_archived"):
        op.create_index(f"ix_knowledge_subjects_{column}", "knowledge_subjects", [column])

    op.create_table(
        "knowledge_card_versions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "card_id",
            sa.Integer(),
            sa.ForeignKey("knowledge_cards.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(255), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.String(32),
            nullable=False,
            server_default="pending_review",
        ),
        sa.Column("change_summary", sa.Text(), nullable=True),
        sa.Column("source_hash", sa.String(128), nullable=True),
        sa.Column("metadata_json", JSON, nullable=True),
        _created(),
        sa.UniqueConstraint(
            "card_id", "version_no", name="uq_knowledge_card_versions_card_version"
        ),
    )
    for column in ("card_id", "status", "source_hash"):
        op.create_index(f"ix_knowledge_card_versions_{column}", "knowledge_card_versions", [column])
    op.create_index(
        "ix_knowledge_card_versions_card_status",
        "knowledge_card_versions",
        ["card_id", "status"],
    )

    op.create_table(
        "question_options",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "question_id",
            sa.Integer(),
            sa.ForeignKey("questions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "question_version_id",
            sa.Integer(),
            sa.ForeignKey("question_versions.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("option_key", sa.String(16), nullable=False),
        sa.Column("option_text", sa.Text(), nullable=True),
        sa.Column("is_correct", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("extra_json", JSON, nullable=True),
        _created(),
        sa.UniqueConstraint(
            "question_id", "option_key", name="uq_question_options_question_key"
        ),
    )
    for column in ("question_id", "question_version_id"):
        op.create_index(f"ix_question_options_{column}", "question_options", [column])

    op.create_table(
        "user_settings",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("key", sa.String(128), nullable=False),
        sa.Column("value_json", JSON, nullable=True),
        _created(),
        sa.UniqueConstraint("user_id", "key", name="uq_user_settings_user_key"),
    )
    op.create_index("ix_user_settings_user_id", "user_settings", ["user_id"])

    op.create_table(
        "user_sessions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(128), nullable=False, unique=True),
        sa.Column("ip_address", sa.String(64), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        _created(),
    )
    for column in ("user_id", "token_hash", "expires_at"):
        op.create_index(f"ix_user_sessions_{column}", "user_sessions", [column])
    op.create_index(
        "ix_user_sessions_user_created", "user_sessions", ["user_id", "created_at"]
    )

    op.create_table(
        "source_files",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "source_id",
            sa.String(64),
            nullable=False,
            server_default="default",
        ),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("file_sha", sa.String(128), nullable=True),
        sa.Column(
            "repository_id",
            sa.Integer(),
            sa.ForeignKey("github_repositories.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "paper_id",
            sa.Integer(),
            sa.ForeignKey("exam_papers.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column("metadata_json", JSON, nullable=True),
        _created(),
        sa.UniqueConstraint("source_id", "path", name="uq_source_files_source_path"),
    )
    for column in ("source_id", "file_sha", "repository_id", "paper_id"):
        op.create_index(f"ix_source_files_{column}", "source_files", [column])

    op.create_table(
        "answer_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "session_id",
            sa.Integer(),
            sa.ForeignKey("exam_sessions.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "session_question_id",
            sa.Integer(),
            sa.ForeignKey("exam_session_questions.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "question_id",
            sa.Integer(),
            sa.ForeignKey("questions.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "question_version_id",
            sa.Integer(),
            sa.ForeignKey("question_versions.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("qid", sa.String(64), nullable=True),
        sa.Column(
            "source_id",
            sa.String(64),
            nullable=False,
            server_default="default",
        ),
        sa.Column("source_qid", sa.String(128), nullable=True),
        sa.Column(
            "event_type",
            sa.String(32),
            nullable=False,
            server_default="answered",
        ),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("answer_snapshot", JSON, nullable=True),
        sa.Column("is_correct", sa.Boolean(), nullable=True),
        sa.Column("time_spent_seconds", sa.Integer(), nullable=True),
        sa.Column("metadata_json", JSON, nullable=True),
        _created(),
    )
    for column in (
        "user_id",
        "session_id",
        "session_question_id",
        "question_id",
        "question_version_id",
        "qid",
        "source_id",
        "source_qid",
        "event_type",
        "is_correct",
    ):
        op.create_index(f"ix_answer_events_{column}", "answer_events", [column])
    op.create_index("ix_answer_events_user_created", "answer_events", ["user_id", "created_at"])

    op.create_table(
        "exam_reports",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "session_id",
            sa.Integer(),
            sa.ForeignKey("exam_sessions.id", ondelete="RESTRICT"),
            nullable=True,
            unique=True,
        ),
        sa.Column(
            "status",
            sa.String(32),
            nullable=False,
            server_default="completed",
        ),
        sa.Column("title", sa.String(255), nullable=True),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("correct_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("summary_json", JSON, nullable=True),
        sa.Column("answers_json", JSON, nullable=True),
        sa.Column("question_versions_json", JSON, nullable=True),
        sa.Column("snapshot_hash", sa.String(128), nullable=True),
        sa.Column("metadata_json", JSON, nullable=True),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        _created(),
    )
    for column in ("user_id", "session_id", "status", "snapshot_hash"):
        op.create_index(f"ix_exam_reports_{column}", "exam_reports", [column])
    op.create_index("ix_exam_reports_user_created", "exam_reports", ["user_id", "created_at"])

    op.create_table(
        "distill_results",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "task_id",
            sa.Integer(),
            sa.ForeignKey("distill_tasks.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "question_id",
            sa.Integer(),
            sa.ForeignKey("questions.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "question_version_id",
            sa.Integer(),
            sa.ForeignKey("question_versions.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "status",
            sa.String(32),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("result_json", JSON, nullable=True),
        sa.Column("review_status", sa.String(32), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        _created(),
    )
    for column in ("task_id", "question_id", "question_version_id", "status", "review_status"):
        op.create_index(f"ix_distill_results_{column}", "distill_results", [column])
    op.create_index(
        "ix_distill_results_task_status", "distill_results", ["task_id", "status"]
    )

    op.create_table(
        "ai_call_logs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "task_id",
            sa.Integer(),
            sa.ForeignKey("distill_tasks.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("model", sa.String(128), nullable=True),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column(
            "status",
            sa.String(32),
            nullable=False,
            server_default="success",
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("metadata_json", JSON, nullable=True),
        _created(),
    )
    for column in ("user_id", "task_id", "provider", "model", "operation", "status"):
        op.create_index(f"ix_ai_call_logs_{column}", "ai_call_logs", [column])
    op.create_index("ix_ai_call_logs_provider_created", "ai_call_logs", ["provider", "created_at"])

    op.create_table(
        "daily_statistics",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("stat_date", sa.Date(), nullable=False),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("scope", sa.String(32), nullable=False, server_default="all"),
        sa.Column("questions_answered", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("questions_correct", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sessions_finished", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("study_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("metrics_json", JSON, nullable=True),
        _created(),
        sa.UniqueConstraint(
            "stat_date", "user_id", "scope", name="uq_daily_statistics_day_user_scope"
        ),
    )
    for column in ("stat_date", "user_id"):
        op.create_index(f"ix_daily_statistics_{column}", "daily_statistics", [column])

    op.create_table(
        "knowledge_statistics",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "point_id",
            sa.Integer(),
            sa.ForeignKey("knowledge_points.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("stat_date", sa.Date(), nullable=False),
        sa.Column("question_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("answer_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("correct_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("mastery_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("metrics_json", JSON, nullable=True),
        _created(),
        sa.UniqueConstraint(
            "point_id", "stat_date", name="uq_knowledge_statistics_point_date"
        ),
    )
    for column in ("point_id", "stat_date"):
        op.create_index(f"ix_knowledge_statistics_{column}", "knowledge_statistics", [column])


def upgrade() -> None:
    # Soft-delete/archive markers on mutable core content only. User-history
    # tables are deliberately excluded: their FKs stay hard/RESTRICT so exam
    # history is never cascaded or soft-deleted.
    for table in ("exam_papers", "questions", "knowledge_cards", "github_repositories"):
        _add_archive(table)

    # New tables.
    _create_tables()

    # Existing table additions. Server defaults keep legacy rows valid.
    # knowledge_points: SQLite cannot add a column with a FK constraint, so a
    # batch rebuild copies existing rows while adding subject_id.
    with op.batch_alter_table("knowledge_points") as batch_op:
        batch_op.add_column(
            sa.Column(
                "subject_id",
                sa.Integer(),
                nullable=True,
            )
        )
        batch_op.create_foreign_key(
            "fk_knowledge_points_subject_id",
            "knowledge_subjects",
            ["subject_id"],
            ["id"],
            ondelete="RESTRICT",
        )
    op.create_index("ix_knowledge_points_subject_id", "knowledge_points", ["subject_id"])
    op.add_column(
        "knowledge_points", sa.Column("aliases_json", JSON, nullable=True)
    )

    # Question.difficulty already exists in 0001; the ORM model now exposes it
    # again for serialization compatibility, so no DDL is needed here.

    op.add_column(
        "question_versions",
        sa.Column("qid", sa.String(64), nullable=True),
    )
    op.create_index("ix_question_versions_qid", "question_versions", ["qid"])
    op.add_column(
        "question_versions",
        sa.Column(
            "is_archived",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "question_versions",
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_question_versions_is_archived", "question_versions", ["is_archived"]
    )
    op.create_index(
        "ix_question_versions_question_created",
        "question_versions",
        ["question_id", "created_at"],
    )

    # Prompt and sync columns in 0001 kept their original names. The ORM now
    # re-exposes those names via synonyms, so no DDL migration is needed here.

    # questions: add source identity columns first, then backfill from qid so
    # every pre-existing row stays addressable under the default source.
    op.add_column(
        "questions",
        sa.Column(
            "source_id",
            sa.String(64),
            nullable=False,
            server_default="default",
        ),
    )
    op.add_column(
        "questions",
        sa.Column(
            "source_qid",
            sa.String(128),
            nullable=False,
            server_default="default",
        ),
    )
    op.execute("UPDATE questions SET source_qid = qid")

    # SQLite cannot drop the old uq_questions_qid constraint directly. The
    # batch rebuild copies all rows while replacing qid uniqueness with the
    # (source_id, source_qid) tuple; ix_questions_qid from 0001 is preserved.
    with op.batch_alter_table("questions") as batch_op:
        batch_op.drop_constraint("uq_questions_qid", type_="unique")
        batch_op.create_unique_constraint(
            "uq_questions_source_qid", ["source_id", "source_qid"]
        )


def downgrade() -> None:
    # Restore the legacy global-qid uniqueness on downgrade. The latest
    # (lowest id) row per qid under the default source wins; other-source
    # duplicates are deleted because 0001 has no source column to retain them.
    op.execute(
        """
        DELETE FROM questions
        WHERE id IN (
            SELECT id FROM (
                SELECT id,
                       ROW_NUMBER() OVER (
                           PARTITION BY qid ORDER BY CASE WHEN source_id = 'default' THEN 0 ELSE 1 END, id
                       ) AS rn
                FROM questions
            ) ranked
            WHERE ranked.rn > 1
        )
        """
    )
    with op.batch_alter_table("questions") as batch_op:
        batch_op.drop_constraint("uq_questions_source_qid", type_="unique")
        batch_op.create_unique_constraint("uq_questions_qid", ["qid"])
        batch_op.drop_column("source_qid")
        batch_op.drop_column("source_id")
    # questions.difficulty, prompt_versions.content/version and the
    # sync_changes.history_id/status/details_json/qid names belong to 0001 and
    # are only re-exposed on ORM models; 0002 never adds or drops them.

    op.drop_index("ix_question_versions_question_created", table_name="question_versions")
    op.drop_index("ix_question_versions_is_archived", table_name="question_versions")
    op.drop_column("question_versions", "archived_at")
    op.drop_column("question_versions", "is_archived")
    op.drop_index("ix_question_versions_qid", table_name="question_versions")
    op.drop_column("question_versions", "qid")

    with op.batch_alter_table("knowledge_points") as batch_op:
        batch_op.drop_index("ix_knowledge_points_subject_id")
        batch_op.drop_column("aliases_json")
        batch_op.drop_constraint("fk_knowledge_points_subject_id", type_="foreignkey")
        batch_op.drop_column("subject_id")

    # Drop derived tables before their referenced tables.
    for name in (
        "knowledge_statistics",
        "daily_statistics",
        "ai_call_logs",
        "distill_results",
        "exam_reports",
        "answer_events",
        "source_files",
        "user_sessions",
        "user_settings",
        "question_options",
        "knowledge_card_versions",
        "knowledge_subjects",
    ):
        op.drop_table(name)

    for table in ("github_repositories", "knowledge_cards", "questions", "exam_papers"):
        _drop_archive(table)
