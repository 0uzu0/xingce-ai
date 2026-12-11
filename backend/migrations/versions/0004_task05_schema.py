"""Task-05 incremental schema: qid diff, distill lifecycle, review and reporting.

Revision ID: 0004
Revises: 0003

Adds provenance/hash columns for incremental source updates, a resumable
distillation state machine, a review/publish flow for knowledge cards, and
persistent update reports. No answer, wrong-question, favorite, study or exam
session table is dropped or rebuilt destructively.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import sqlite

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(sqlite.JSON(), "sqlite")


def _columns(table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table)}


def _has_table(table: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(table)


def _add_if_missing(table: str, name: str, column: sa.Column) -> None:
    if name in _columns(table):
        return
    with op.batch_alter_table(table) as batch_op:
        batch_op.add_column(column)


def _drop_if_present(table: str, name: str) -> None:
    if name not in _columns(table):
        return
    with op.batch_alter_table(table) as batch_op:
        batch_op.drop_column(name)


def _create_index_if_missing(name: str, table: str, columns: list[str]) -> None:
    if any(index["name"] == name for index in sa.inspect(op.get_bind()).get_indexes(table)):
        return
    with op.batch_alter_table(table) as batch_op:
        batch_op.create_index(name, columns)


def _drop_index_if_present(name: str, table: str) -> None:
    if not any(index["name"] == name for index in sa.inspect(op.get_bind()).get_indexes(table)):
        return
    with op.batch_alter_table(table) as batch_op:
        batch_op.drop_index(name)


QUESTION_COLUMNS = (
    ("source_file_path", sa.Column("source_file_path", sa.Text(), nullable=True)),
    ("substantive_hash", sa.Column("substantive_hash", sa.String(128), nullable=True)),
)
QUESTION_INDEXES = (
    ("ix_questions_source_file_path", "source_file_path"),
    ("ix_questions_substantive_hash", "substantive_hash"),
)
VERSION_COLUMNS = (
    ("substantive_hash", sa.Column("substantive_hash", sa.String(128), nullable=True)),
    ("is_archived", sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false())),
)
KNOWLEDGE_CARD_COLUMNS = (
    ("current_version_id", sa.Column("current_version_id", sa.Integer(), nullable=True)),
    ("standard_point_id", sa.Column("standard_point_id", sa.String(128), nullable=True)),
    ("source_qids_json", sa.Column("source_qids_json", JSON, nullable=True)),
    ("source_versions_json", sa.Column("source_versions_json", JSON, nullable=True)),
    ("prompt_version", sa.Column("prompt_version", sa.String(128), nullable=True)),
    ("model_name", sa.Column("model_name", sa.String(128), nullable=True)),
    ("review_status", sa.Column("review_status", sa.String(32), nullable=True)),
    ("metadata_json", sa.Column("metadata_json", JSON, nullable=True)),
    ("subject", sa.Column("subject", sa.String(64), nullable=True)),
)
KNOWLEDGE_CARD_INDEXES = (
    ("ix_knowledge_cards_standard_point_id", "standard_point_id"),
    ("ix_knowledge_cards_review_status", "review_status"),
    ("ix_knowledge_cards_subject", "subject"),
)
DISTILL_TASK_COLUMNS = (
    ("task_type", sa.Column("task_type", sa.String(32), nullable=False, server_default="distill")),
    ("source_id", sa.Column("source_id", sa.String(64), nullable=True)),
    ("question_version_no", sa.Column("question_version_no", sa.Integer(), nullable=True)),
    ("retry_count", sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0")),
    ("max_retries", sa.Column("max_retries", sa.Integer(), nullable=False, server_default="3")),
    ("model_name", sa.Column("model_name", sa.String(128), nullable=True)),
    ("prompt_version_name", sa.Column("prompt_version_name", sa.String(128), nullable=True)),
    ("error_message", sa.Column("error_message", sa.Text(), nullable=True)),
    ("locked_by", sa.Column("locked_by", sa.String(64), nullable=True)),
    ("started_at", sa.Column("started_at", sa.DateTime(timezone=True), nullable=True)),
    ("completed_at", sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True)),
    ("paused_at", sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True)),
    ("cancelled_at", sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True)),
    ("next_run_at", sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True)),
    ("reviewed_by", sa.Column("reviewed_by", sa.String(128), nullable=True)),
    ("reviewed_at", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True)),
)
DISTILL_TASK_INDEXES = (
    ("ix_distill_tasks_task_type", "task_type"),
    ("ix_distill_tasks_source_id", "source_id"),
    ("ix_distill_tasks_locked_by", "locked_by"),
)


def upgrade() -> None:
    for table, additions, indexes in (
        ("questions", QUESTION_COLUMNS, QUESTION_INDEXES),
        ("question_versions", VERSION_COLUMNS, ()),
        ("knowledge_cards", KNOWLEDGE_CARD_COLUMNS, KNOWLEDGE_CARD_INDEXES),
        ("distill_tasks", DISTILL_TASK_COLUMNS, DISTILL_TASK_INDEXES),
    ):
        if not _has_table(table):
            continue
        for name, column in additions:
            _add_if_missing(table, name, column)
        for index_name, column in indexes:
            _create_index_if_missing(index_name, table, [column])

    if _has_table("distill_tasks") and "error" in _columns("distill_tasks"):
        op.execute(
            "UPDATE distill_tasks SET error_message = error "
            "WHERE error_message IS NULL AND error IS NOT NULL"
        )

    if not _has_table("publish_batches"):
        op.create_table(
            "publish_batches",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("batch_no", sa.String(64), nullable=False),
            sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("affected_ids_json", JSON, nullable=True),
            sa.Column("validation_json", JSON, nullable=True),
            sa.Column("created_by", sa.String(128), nullable=True),
            sa.Column("published_by", sa.String(128), nullable=True),
            sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.UniqueConstraint("batch_no", name="uq_publish_batches_batch_no"),
        )
    _create_index_if_missing("ix_publish_batches_status", "publish_batches", ["status"])

    if not _has_table("update_reports"):
        op.create_table(
            "update_reports",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("report_no", sa.String(64), nullable=False),
            sa.Column("repository", sa.String(255), nullable=False),
            sa.Column("base_commit", sa.String(128), nullable=True),
            sa.Column("head_commit", sa.String(128), nullable=True),
            sa.Column("counts_json", JSON, nullable=True),
            sa.Column("distill_json", JSON, nullable=True),
            sa.Column("timing_json", JSON, nullable=True),
            sa.Column("exceptions_json", JSON, nullable=True),
            sa.Column("impact_json", JSON, nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.UniqueConstraint("report_no", name="uq_update_reports_report_no"),
        )
    for index_name, column in (
        ("ix_update_reports_repository", "repository"),
        ("ix_update_reports_base_commit", "base_commit"),
        ("ix_update_reports_head_commit", "head_commit"),
        ("ix_update_reports_created_at", "created_at"),
    ):
        _create_index_if_missing(index_name, "update_reports", [column])


def downgrade() -> None:
    for table, columns, indexes in (
        ("questions", QUESTION_COLUMNS, QUESTION_INDEXES),
        ("question_versions", VERSION_COLUMNS, ()),
        ("knowledge_cards", KNOWLEDGE_CARD_COLUMNS, KNOWLEDGE_CARD_INDEXES),
        ("distill_tasks", DISTILL_TASK_COLUMNS, DISTILL_TASK_INDEXES),
    ):
        if not _has_table(table):
            continue
        for index_name, _column in indexes:
            _drop_index_if_present(index_name, table)
        for name, _column in columns:
            if name == "error_message":
                continue
            _drop_if_present(table, name)

    if _has_table("publish_batches"):
        op.drop_table("publish_batches")
    if _has_table("update_reports"):
        op.drop_table("update_reports")
