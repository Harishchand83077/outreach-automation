"""ADR-123 -- market events: one additive table of funding, layoff and hiring items.

Revision ID: a7c3e9d15b48
Revises: f6b8d2e04c35
Create Date: 2026-12-17

A new table only; with no rows nothing changes. Rollback is `alembic downgrade f6b8d2e04c35`,
which drops the table and the items read from public feeds (they are re-read, not lost data).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a7c3e9d15b48"
down_revision = "f6b8d2e04c35"
branch_labels = None
depends_on = None

S = "app"


def upgrade() -> None:
    op.create_table(
        "market_events",
        sa.Column("id", sa.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.UUID(as_uuid=True), sa.ForeignKey(f"{S}.orgs.id", ondelete="CASCADE", name="fk_market_events_org_id"), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("external_id", sa.String(200), nullable=False),
        sa.Column("company_name", sa.String(300), nullable=False),
        sa.Column("company_domain", sa.String(253)),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("url", sa.String(2000), nullable=False),
        sa.Column("amount_text", sa.String(60)),
        sa.Column("summary", sa.Text()),
        sa.Column("state", sa.String(10), nullable=False, server_default="new"),
        sa.Column("observed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("kind IN ('funding','layoff','hiring')", name="ck_market_events_kind"),
        sa.CheckConstraint("state IN ('new','dismissed','watched')", name="ck_market_events_state"),
        sa.CheckConstraint("url LIKE 'http%'", name="ck_market_events_cited"),
        sa.UniqueConstraint("org_id", "source", "external_id", name="uq_market_events_source"),
        sa.PrimaryKeyConstraint("id", name="pk_market_events"),
        schema=S,
    )
    op.create_index("ix_market_events_org_created", "market_events", ["org_id", "created_at"], schema=S)


def downgrade() -> None:
    op.drop_index("ix_market_events_org_created", table_name="market_events", schema=S)
    op.drop_table("market_events", schema=S)
