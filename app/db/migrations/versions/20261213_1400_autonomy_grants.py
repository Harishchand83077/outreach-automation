"""ADR-113 -- earned autonomy: one additive table, dark by default.

Revision ID: f6b8d2e04c35
Revises: e5a7c1d93b24
Create Date: 2026-12-13

A new table only. With no rows every draft still waits for a person, so applying this changes no
behaviour. Rollback is `alembic downgrade e5a7c1d93b24`, which drops the table and with it every
grant, returning the system to approval-by-person everywhere.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f6b8d2e04c35"
down_revision = "e5a7c1d93b24"
branch_labels = None
depends_on = None

S = "app"


def upgrade() -> None:
    op.create_table(
        "autonomy_grants",
        sa.Column("id", sa.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.UUID(as_uuid=True), sa.ForeignKey(f"{S}.orgs.id", ondelete="CASCADE", name="fk_autonomy_grants_org_id"), nullable=False),
        sa.Column("campaign_id", sa.UUID(as_uuid=True), sa.ForeignKey(f"{S}.campaigns.id", ondelete="CASCADE", name="fk_autonomy_grants_campaign_id"), nullable=False),
        sa.Column("state", sa.String(10), nullable=False),
        sa.Column("basis", postgresql.JSONB(), nullable=False),
        sa.Column("granted_by", sa.String(320)),
        sa.Column("granted_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_reason", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("state IN ('offered','granted','revoked')", name="ck_autonomy_grants_state"),
        sa.UniqueConstraint("org_id", "campaign_id", name="uq_autonomy_grants_campaign"),
        sa.PrimaryKeyConstraint("id", name="pk_autonomy_grants"),
        schema=S,
    )


def downgrade() -> None:
    op.drop_table("autonomy_grants", schema=S)
