"""Add email verification state and revocable opaque refresh sessions.

Revision ID: 0003_secure_auth
Revises: 0002_contract_kb_sync
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_secure_auth"
down_revision: str | Sequence[str] | None = "0002_contract_kb_sync"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("otp_hash", sa.String(64), nullable=True))
    op.add_column("users", sa.Column("otp_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("otp_resend_after", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("otp_attempts", sa.Integer(), nullable=False, server_default="0"))
    op.create_table(
        "refresh_sessions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_refresh_sessions_user_id", "refresh_sessions", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_refresh_sessions_user_id", table_name="refresh_sessions")
    op.drop_table("refresh_sessions")
    for name in ("otp_attempts", "otp_resend_after", "otp_expires_at", "otp_hash", "email_verified_at"):
        op.drop_column("users", name)
