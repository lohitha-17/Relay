"""Persist retry scheduling and attempt completion timestamps.

Revision ID: 0002_delivery_retries
Revises: 0001_initial
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_delivery_retries"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "deliveries",
        sa.Column("retry_count", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "deliveries",
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "delivery_attempts",
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "delivery_attempts",
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        "ck_deliveries_retry_count", "deliveries", "retry_count >= 0"
    )
    op.create_index(
        "ix_deliveries_next_attempt_at", "deliveries", ["next_attempt_at"]
    )
    op.execute(
        "UPDATE deliveries SET next_attempt_at = now() WHERE status = 'retrying'"
    )
    op.execute(
        "UPDATE delivery_attempts SET started_at = created_at, finished_at = created_at"
    )


def downgrade() -> None:
    op.drop_index("ix_deliveries_next_attempt_at", table_name="deliveries")
    op.drop_constraint("ck_deliveries_retry_count", "deliveries", type_="check")
    op.drop_column("delivery_attempts", "started_at")
    op.drop_column("delivery_attempts", "finished_at")
    op.drop_column("deliveries", "next_attempt_at")
    op.drop_column("deliveries", "retry_count")
