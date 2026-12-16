"""Track cumulative hourly OTP resends per user.

Revision ID: 0004_otp_resend_limits
Revises: 0003_secure_auth
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_otp_resend_limits"
down_revision: str | Sequence[str] | None = "0003_secure_auth"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("otp_resend_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("otp_resend_window_started_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "otp_resend_window_started_at")
    op.drop_column("users", "otp_resend_count")
