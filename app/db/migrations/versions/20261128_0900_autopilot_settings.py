"""ADR-087 -- autopilot_settings table.

Revision ID: a15d3c7e9b20
Revises: f94b2c67d8a1
Create Date: 2026-11-28

One row per workspace holding the fit threshold and the auto-score switch. Additive: a new
table; no existing row is touched, and no row means the defaults. Downgrade drops it.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a15d3c7e9b20"
down_revision = "f94b2c67d8a1"
branch_labels = None
depends_on = None

_SCHEMA = "app"


def upgrade() -> None:
    op.create_table(
        "autopilot_settings",
        sa.Column(
            "org_id",
            sa.UUID(as_uuid=True),
            sa.ForeignKey(
                f"{_SCHEMA}.orgs.id", ondelete="CASCADE", name="fk_autopilot_settings_org_id"
            ),
            nullable=False,
        ),
        sa.Column("fit_threshold", sa.Float, nullable=False, server_default="0.6"),
        sa.Column("auto_score", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("auto_lookup", sa.Boolean, nullable=False, server_default="false"),
        sa.Column(
            "auto_campaign_id",
            sa.UUID(as_uuid=True),
            sa.ForeignKey(
                f"{_SCHEMA}.campaigns.id",
                ondelete="SET NULL",
                name="fk_autopilot_settings_campaign_id",
            ),
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.PrimaryKeyConstraint("org_id", name="pk_autopilot_settings"),
        sa.CheckConstraint(
            "fit_threshold >= 0 AND fit_threshold <= 1", name="ck_autopilot_threshold"
        ),
        schema=_SCHEMA,
    )


def downgrade() -> None:
    op.drop_table("autopilot_settings", schema=_SCHEMA)
