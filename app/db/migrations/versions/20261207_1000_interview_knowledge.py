"""ADR-105 -- the interview knowledge base: one additive table.

Revision ID: d49b2c6f8e13
Revises: c38f5a1e7d92
Create Date: 2026-12-07

Additive: a new table only, nothing existing is touched. Rollback is
`alembic downgrade c38f5a1e7d92`, which drops it and loses the stored passages (each one can be
re-captured from the address it cites).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d49b2c6f8e13"
down_revision = "c38f5a1e7d92"
branch_labels = None
depends_on = None

_S = "app"


def upgrade() -> None:
    op.create_table(
        "interview_knowledge",
        sa.Column(
            "id", sa.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column(
            "org_id",
            sa.UUID(as_uuid=True),
            sa.ForeignKey(
                f"{_S}.orgs.id", ondelete="CASCADE", name="fk_interview_knowledge_org_id"
            ),
            nullable=False,
        ),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("role_family", sa.String(30), nullable=False),
        sa.Column("company_domain", sa.String(253)),
        sa.Column("round_type", sa.String(30)),
        sa.Column("competency", sa.String(40)),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("source_url", sa.String(2000), nullable=False),
        sa.Column("source_name", sa.String(60)),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("source_url LIKE 'http%'", name="ck_interview_knowledge_cited"),
        sa.PrimaryKeyConstraint("id", name="pk_interview_knowledge"),
        schema=_S,
    )
    op.create_index(
        "uq_interview_knowledge_hash",
        "interview_knowledge",
        ["org_id", "content_hash"],
        unique=True,
        schema=_S,
    )
    op.create_index(
        "ix_interview_knowledge_scope",
        "interview_knowledge",
        ["org_id", "role_family", "company_domain"],
        schema=_S,
    )
    op.create_index(
        "ix_interview_knowledge_fts",
        "interview_knowledge",
        [sa.text("to_tsvector('english', text)")],
        postgresql_using="gin",
        schema=_S,
    )


def downgrade() -> None:
    op.drop_table("interview_knowledge", schema=_S)
