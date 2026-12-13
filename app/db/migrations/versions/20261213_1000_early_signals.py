"""ADR-115 -- earlier signals: three new signal kinds and a watched GitHub organisation.

Revision ID: e5a7c1d93b24
Revises: d49b2c6f8e13
Create Date: 2026-12-13

Additive. The signal-kind check constraint is widened (no row can violate a wider set), and two
nullable columns are added to `watchlist`. Rollback is `alembic downgrade d49b2c6f8e13`; it refuses
to narrow the constraint while rows of the new kinds exist, so those are deleted first.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e5a7c1d93b24"
down_revision = "d49b2c6f8e13"
branch_labels = None
depends_on = None

S = "app"
OLD = ("hiring", "news", "launch", "funding")
NEW = (*OLD, "leadership", "team_change", "commit_burst")


def _kinds(values: tuple[str, ...]) -> str:
    return "kind IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    op.drop_constraint("ck_signal_events_kind", "signal_events", schema=S, type_="check")
    op.create_check_constraint("ck_signal_events_kind", "signal_events", _kinds(NEW), schema=S)
    op.add_column("watchlist", sa.Column("github_org", sa.String(39)), schema=S)
    op.add_column("watchlist", sa.Column("github_polled_at", sa.DateTime(timezone=True)), schema=S)


def downgrade() -> None:
    op.drop_column("watchlist", "github_polled_at", schema=S)
    op.drop_column("watchlist", "github_org", schema=S)
    op.execute(
        "DELETE FROM app.signal_events WHERE kind IN ('leadership','team_change','commit_burst')"
    )
    op.drop_constraint("ck_signal_events_kind", "signal_events", schema=S, type_="check")
    op.create_check_constraint("ck_signal_events_kind", "signal_events", _kinds(OLD), schema=S)
