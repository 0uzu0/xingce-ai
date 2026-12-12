"""AI settings: encrypted credentials stored from the web UI.

Creates the ``ai_settings`` singleton table used by
``app/services/ai_credentials.py``: base URL, model name and an encrypted API
key entered in the admin console. Environment variables keep precedence at
runtime, so existing deployments configured through ``XINGCE_AI_*`` continue to
work unchanged.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-12
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    if "ai_settings" in sa.inspect(conn).get_table_names():
        return
    op.create_table(
        "ai_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("base_url", sa.Text(), nullable=True),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column("api_key_encrypted", sa.Text(), nullable=True),
        sa.Column("api_key_hint", sa.String(length=16), nullable=True),
        sa.Column("updated_by", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    conn = op.get_bind()
    if "ai_settings" in sa.inspect(conn).get_table_names():
        op.drop_table("ai_settings")
