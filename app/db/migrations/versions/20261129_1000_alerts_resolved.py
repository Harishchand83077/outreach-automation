"""ADR-098 -- alerts that close themselves: alerts.resolved_at and alerts.resolved_reason.

Revision ID: b27e4d9c1a63
Revises: a15d3c7e9b20
Create Date: 2026-11-29

Two nullable columns on `alerts`. **Additive and reversible**: no existing row is touched, nothing
is backfilled, and the downgrade drops both columns. A row with `resolved_at` NULL means exactly
what every row has meant until now (open until somebody acknowledges it), so the code that reads
the table behaves as before until something starts resolving alerts.

Rollback: `alembic downgrade a15d3c7e9b20`. The only information lost is which alerts had been
closed by the system, which the next sweep re-derives.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b27e4d9c1a63"
down_revision = "a15d3c7e9b20"
branch_labels = None
depends_on = None

_SCHEMA = "app"


def upgrade() -> None:
    op.add_column(
        "alerts", sa.Column("resolved_at", sa.DateTime(timezone=True)), schema=_SCHEMA
    )
    op.add_column("alerts", sa.Column("resolved_reason", sa.String(200)), schema=_SCHEMA)


def downgrade() -> None:
    op.drop_column("alerts", "resolved_reason", schema=_SCHEMA)
    op.drop_column("alerts", "resolved_at", schema=_SCHEMA)
