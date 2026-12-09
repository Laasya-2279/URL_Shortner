"""create click_events table

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-09
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "click_events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("short_code", sa.String(16), nullable=False),
        sa.Column("clicked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("referrer", sa.Text(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("ip_hash", sa.String(64), nullable=True),
    )
    op.create_index("ix_click_events_code_time", "click_events", ["short_code", "clicked_at"])


def downgrade() -> None:
    op.drop_index("ix_click_events_code_time", table_name="click_events")
    op.drop_table("click_events")
