"""Task-04 incremental schema for xingce-ai.

Revision ID: 0003
Revises: 0002

Extends exam session state for the six practice modes, adds append-only wrong
question review history, generated-question provenance, and mastery fields on
WrongQuestion. Existing answer/wrong/favorite/study/session history rows are
preserved; no user-history table is dropped or rebuilt destructively.

SQLite note: both historical column mismatch and SQLite ALTER TABLE limits are
possible in deployed databases, so every column add/drop is guarded by an
inspected column set and performed through batch_alter_table.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import sqlite

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(sqlite.JSON(), "sqlite")


def _columns(table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table)}


def _has_table(table: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(table)


def _add_if_missing(table: str, name: str, column: sa.Column) -> None:
    is_column_present = name in _columns(table)
    with op.batch_alter_table(table) as batch_op:
        if is_column_present:
            batch_op.alter_column(
                name,
                existing_type=column.type,
                nullable=column.nullable,
                server_default=column.server_default,
            )
        else:
            batch_op.add_column(column)


def _drop_if_present(table: str, name: str) -> None:
    if name not in _columns(table):
        return
    with op.batch_alter_table(table) as batch_op:
        batch_op.drop_column(name)


def _create_index_if_missing(name: str, table: str, columns: list[str], *, unique: bool = False) -> None:
    indexes = sa.inspect(op.get_bind()).get_indexes(table)
    if any(index["name"] == name for index in indexes):
        return
    with op.batch_alter_table(table) as batch_op:
        batch_op.create_index(name, columns, unique=unique)


def _drop_index_if_present(name: str, table: str) -> None:
    indexes = sa.inspect(op.get_bind()).get_indexes(table)
    if not any(index["name"] == name for index in indexes):
        return
    with op.batch_alter_table(table) as batch_op:
        batch_op.drop_index(name)


SESSION_ADDITIONS: tuple[tuple[str, sa.Column], ...] = (
    (
        "requested_mode",
        sa.Column(
            "requested_mode",
            sa.String(32),
            nullable=False,
            server_default="sequential",
        ),
    ),
    (
        "requested_mode_source",
        sa.Column(
            "requested_mode_source",
            sa.String(32),
            nullable=False,
            server_default="legacy",
        ),
    ),
    ("deadline_at", sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=True)),
    ("total_questions", sa.Column("total_questions", sa.Integer(), nullable=True)),
    ("current_index", sa.Column("current_index", sa.Integer(), nullable=False, server_default="0")),
    ("finish_token", sa.Column("finish_token", sa.String(128), nullable=True)),
    ("auto_submitted", sa.Column("auto_submitted", sa.Boolean(), nullable=False, server_default=sa.false())),
    ("client_finish_token", sa.Column("client_finish_token", sa.String(128), nullable=True)),
    ("finish_reason", sa.Column("finish_reason", sa.String(64), nullable=True)),
    ("finish_reason_detail", sa.Column("finish_reason_detail", sa.Text(), nullable=True)),
)

SESSION_QUESTION_ADDITIONS: tuple[tuple[str, sa.Column], ...] = (
    ("marked", sa.Column("marked", sa.Boolean(), nullable=False, server_default=sa.false())),
    ("time_spent_seconds", sa.Column("time_spent_seconds", sa.Integer(), nullable=True)),
    (
        "option_order_json",
        sa.Column("option_order_json", JSON, nullable=True),
    ),
    (
        "correct_answer_snapshot",
        sa.Column("correct_answer_snapshot", JSON, nullable=True),
    ),
)

WRONG_QUESTION_ADDITIONS: tuple[tuple[str, sa.Column], ...] = (
    (
        "mastery_status",
        sa.Column(
            "mastery_status",
            sa.String(32),
            nullable=False,
            server_default="learning",
        ),
    ),
    ("mastery_score", sa.Column("mastery_score", sa.Float(), nullable=False, server_default="0.0")),
    ("mastered_at", sa.Column("mastered_at", sa.DateTime(timezone=True), nullable=True)),
    ("ai_cause", sa.Column("ai_cause", sa.Text(), nullable=True)),
    ("last_review_outcome", sa.Column("last_review_outcome", sa.String(32), nullable=True)),
)


def upgrade() -> None:
    for name, column in SESSION_ADDITIONS:
        _add_if_missing("exam_sessions", name, column)
    # Preserve the requested mode separately from the legacy/effective mode.
    # Existing rows keep mode="practice" and are reported as legacy sessions.
    op.execute(
        """
        UPDATE exam_sessions
        SET requested_mode = COALESCE(NULLIF(mode, ''), 'sequential')
        WHERE requested_mode IS NULL
        """
    )
    op.execute(
        """
        UPDATE exam_sessions
        SET requested_mode_source = CASE
                WHEN mode IS NULL OR mode = '' OR mode = 'practice' THEN 'legacy'
                ELSE mode
            END,
            total_questions = COALESCE(
                total_questions,
                (SELECT COUNT(*) FROM exam_session_questions q WHERE q.session_id = exam_sessions.id)
            )
        """
    )
    _create_index_if_missing(
        "ix_exam_sessions_finish_token", "exam_sessions", ["finish_token"], unique=True
    )

    for name, column in SESSION_QUESTION_ADDITIONS:
        _add_if_missing("exam_session_questions", name, column)

    for name, column in WRONG_QUESTION_ADDITIONS:
        _add_if_missing("wrong_questions", name, column)
    _create_index_if_missing(
        "ix_wrong_questions_mastery_status", "wrong_questions", ["mastery_status"]
    )

    if not _has_table("wrong_question_reviews"):
        op.create_table(
            "wrong_question_reviews",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column(
                "wrong_question_id",
                sa.Integer(),
                sa.ForeignKey("wrong_questions.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column(
                "question_id",
                sa.Integer(),
                sa.ForeignKey("questions.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column(
                "reviewed_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.Column("correct", sa.Boolean(), nullable=True),
            sa.Column("reason", sa.Text(), nullable=True),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("wrong_again", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("mastery_score", sa.Float(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
    for name, columns in (
        ("ix_wrong_question_reviews_wrong_question_id", ["wrong_question_id"]),
        ("ix_wrong_question_reviews_user_id", ["user_id"]),
        ("ix_wrong_question_reviews_question_id", ["question_id"]),
        ("ix_wrong_question_reviews_reviewed_at", ["reviewed_at"]),
        ("ix_wrong_question_reviews_user_reviewed", ["user_id", "reviewed_at"]),
    ):
        _create_index_if_missing(name, "wrong_question_reviews", columns)

    if not _has_table("generated_questions"):
        op.create_table(
            "generated_questions",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="RESTRICT"),
                nullable=True,
            ),
            sa.Column("point", sa.String(255), nullable=True),
            sa.Column("difficulty", sa.String(32), nullable=True),
            sa.Column("stem", sa.Text(), nullable=False),
            sa.Column("options_json", JSON, nullable=True),
            sa.Column("answer", sa.Text(), nullable=True),
            sa.Column("reasoning", sa.Text(), nullable=True),
            sa.Column("validation_json", JSON, nullable=True),
            sa.Column(
                "is_ai_generated",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            ),
            sa.Column("source_model", sa.String(128), nullable=True),
            sa.Column(
                "source_type",
                sa.String(32),
                nullable=False,
                server_default="ai_generated",
            ),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("content_hash", sa.String(128), nullable=False),
            sa.UniqueConstraint("content_hash", name="uq_generated_questions_content_hash"),
        )
    for name, columns in (
        ("ix_generated_questions_user_id", ["user_id"]),
        ("ix_generated_questions_point", ["point"]),
        ("ix_generated_questions_difficulty", ["difficulty"]),
        ("ix_generated_questions_is_ai_generated", ["is_ai_generated"]),
        ("ix_generated_questions_source_model", ["source_model"]),
        ("ix_generated_questions_source_type", ["source_type"]),
        ("ix_generated_questions_created_at", ["created_at"]),
    ):
        _create_index_if_missing(name, "generated_questions", columns)


def downgrade() -> None:
    if _has_table("generated_questions"):
        op.drop_table("generated_questions")
    if _has_table("wrong_question_reviews"):
        op.drop_table("wrong_question_reviews")

    _drop_index_if_present("ix_wrong_questions_mastery_status", "wrong_questions")
    for name, _ in reversed(WRONG_QUESTION_ADDITIONS):
        _drop_if_present("wrong_questions", name)

    for name, _ in reversed(SESSION_QUESTION_ADDITIONS):
        _drop_if_present("exam_session_questions", name)

    _drop_index_if_present("ix_exam_sessions_finish_token", "exam_sessions")
    for name, _ in reversed(SESSION_ADDITIONS):
        _drop_if_present("exam_sessions", name)
