"""Task-06: reconcile alembic schema with app.models.

0001 created a few columns under legacy names / omitted later model fields:

* ``github_repositories``: model has ``enabled`` (bool, default True) and
  ``config_json`` (JSON) but no revision ever added them; the legacy
  ``last_sync_at`` column stays (harmless extra).
* ``prompt_versions``: model has ``is_active`` (bool, default False).
* ``study_plans``: model renamed ``description`` -> ``goal``.
* ``sync_changes``: models map ``SyncChange.history_id`` to DB column
  ``sync_id`` and ``details_json`` to DB column ``detail_json``; 0001 created
  the old DB names, so a fresh alembic deployment cannot insert SyncChange
  rows at all. Rename to the model's DB names (guarded so databases created
  via ``Base.metadata.create_all`` — which already use the new names — are
  untouched).

All operations are guarded with existence checks so the revision is
idempotent and safe on databases that were created via ``create_all``.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-11
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def _columns(conn, table: str) -> set[str]:
    inspector = sa.inspect(conn)
    if table not in inspector.get_table_names():
        return set()
    return {col["name"] for col in inspector.get_columns(table)}


def _indexes(conn, table: str) -> set[str]:
    inspector = sa.inspect(conn)
    if table not in inspector.get_table_names():
        return set()
    return {idx["name"] for idx in inspector.get_indexes(table)}


def upgrade() -> None:
    conn = op.get_bind()

    if "enabled" not in _columns(conn, "github_repositories"):
        op.add_column(
            "github_repositories",
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        )
    if "config_json" not in _columns(conn, "github_repositories"):
        op.add_column("github_repositories", sa.Column("config_json", sa.JSON(), nullable=True))

    if "is_active" not in _columns(conn, "prompt_versions"):
        op.add_column(
            "prompt_versions",
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
        )

    if "goal" not in _columns(conn, "study_plans"):
        op.add_column("study_plans", sa.Column("goal", sa.Text(), nullable=True))

    sync_cols = _columns(conn, "sync_changes")
    if "history_id" in sync_cols and "sync_id" not in sync_cols:
        # Batch mode rebuilds the table on SQLite; indexes that reference the
        # old column name must not survive the rebuild with broken definitions.
        indexes = _indexes(conn, "sync_changes")
        for stale in ("ix_sync_changes_history_id", "ix_sync_changes_history_type"):
            if stale in indexes:
                op.drop_index(stale, table_name="sync_changes")
        with op.batch_alter_table("sync_changes") as batch:
            batch.alter_column(
                "history_id", new_column_name="sync_id", existing_type=sa.Integer()
            )
        op.create_index("ix_sync_changes_sync_id", "sync_changes", ["sync_id"])
    if "details_json" in sync_cols and "detail_json" not in sync_cols:
        with op.batch_alter_table("sync_changes") as batch:
            batch.alter_column(
                "details_json", new_column_name="detail_json", existing_type=sa.JSON()
            )


def downgrade() -> None:
    conn = op.get_bind()

    sync_cols = _columns(conn, "sync_changes")
    if "detail_json" in sync_cols and "details_json" not in sync_cols:
        with op.batch_alter_table("sync_changes") as batch:
            batch.alter_column(
                "detail_json", new_column_name="details_json", existing_type=sa.JSON()
            )
    if "sync_id" in sync_cols and "history_id" not in sync_cols:
        indexes = _indexes(conn, "sync_changes")
        if "ix_sync_changes_sync_id" in indexes:
            op.drop_index("ix_sync_changes_sync_id", table_name="sync_changes")
        with op.batch_alter_table("sync_changes") as batch:
            batch.alter_column(
                "sync_id", new_column_name="history_id", existing_type=sa.Integer()
            )
        op.create_index("ix_sync_changes_history_id", "sync_changes", ["history_id"])

    if "goal" in _columns(conn, "study_plans"):
        op.drop_column("study_plans", "goal")
    if "is_active" in _columns(conn, "prompt_versions"):
        op.drop_column("prompt_versions", "is_active")
    if "config_json" in _columns(conn, "github_repositories"):
        op.drop_column("github_repositories", "config_json")
    if "enabled" in _columns(conn, "github_repositories"):
        op.drop_column("github_repositories", "enabled")
