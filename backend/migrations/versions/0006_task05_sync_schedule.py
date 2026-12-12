"""Task-05: data-source lineage + per-repository scheduled sync.

Adds to ``github_repositories``:

* ``parent_repository_id`` — the repository this fork was forked from (self
  reference, ``SET NULL`` on delete).
* ``upstream_full_name`` — owner/name of the upstream source, kept even when the
  upstream row is not registered locally.
* ``auto_sync_enabled`` / ``sync_interval_minutes`` / ``last_auto_sync_at`` —
  the per-repository scheduled-sync policy driven by
  ``app/services/auto_sync_service.py``.

Every operation is guarded by an existence check so the revision stays
idempotent on databases created via ``Base.metadata.create_all`` (which already
carry these columns). SQLite cannot ``ADD CONSTRAINT`` in place, so the self
foreign key is added through batch mode (table rebuild, table is tiny).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-12
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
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
    columns = _columns(conn, "github_repositories")
    if not columns:
        return

    if "parent_repository_id" not in columns:
        with op.batch_alter_table("github_repositories") as batch:
            batch.add_column(sa.Column("parent_repository_id", sa.Integer(), nullable=True))
            batch.create_foreign_key(
                "fk_github_repositories_parent",
                "github_repositories",
                ["parent_repository_id"],
                ["id"],
                ondelete="SET NULL",
            )
            batch.create_index(
                "ix_github_repositories_parent_repository_id", ["parent_repository_id"]
            )
    if "upstream_full_name" not in columns:
        op.add_column(
            "github_repositories",
            sa.Column("upstream_full_name", sa.String(length=255), nullable=True),
        )
    if "auto_sync_enabled" not in columns:
        op.add_column(
            "github_repositories",
            sa.Column(
                "auto_sync_enabled", sa.Boolean(), nullable=False, server_default=sa.false()
            ),
        )
        op.create_index(
            "ix_github_repositories_auto_sync_enabled",
            "github_repositories",
            ["auto_sync_enabled"],
        )
    if "sync_interval_minutes" not in columns:
        op.add_column(
            "github_repositories",
            sa.Column(
                "sync_interval_minutes", sa.Integer(), nullable=False, server_default="1440"
            ),
        )
    if "last_auto_sync_at" not in columns:
        op.add_column(
            "github_repositories",
            sa.Column("last_auto_sync_at", sa.DateTime(timezone=True), nullable=True),
        )


def downgrade() -> None:
    conn = op.get_bind()
    columns = _columns(conn, "github_repositories")
    if not columns:
        return
    indexes = _indexes(conn, "github_repositories")
    if "last_auto_sync_at" in columns:
        op.drop_column("github_repositories", "last_auto_sync_at")
    if "sync_interval_minutes" in columns:
        op.drop_column("github_repositories", "sync_interval_minutes")
    if "auto_sync_enabled" in columns:
        if "ix_github_repositories_auto_sync_enabled" in indexes:
            op.drop_index(
                "ix_github_repositories_auto_sync_enabled", table_name="github_repositories"
            )
        op.drop_column("github_repositories", "auto_sync_enabled")
    if "upstream_full_name" in columns:
        op.drop_column("github_repositories", "upstream_full_name")
    if "parent_repository_id" in columns:
        with op.batch_alter_table("github_repositories") as batch:
            if "ix_github_repositories_parent_repository_id" in indexes:
                batch.drop_index("ix_github_repositories_parent_repository_id")
            batch.drop_constraint("fk_github_repositories_parent", type_="foreignkey")
            batch.drop_column("parent_repository_id")
