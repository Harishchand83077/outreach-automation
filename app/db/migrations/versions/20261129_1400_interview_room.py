"""ADR-102 -- the Interview Room: eight additive tables.

Revision ID: c38f5a1e7d92
Revises: b27e4d9c1a63
Create Date: 2026-11-29

Additive: new tables only, no existing row is touched, nothing is backfilled. Rollback is
`alembic downgrade b27e4d9c1a63`, which drops them (and so loses interview prep and transcripts,
all of which can be regenerated or re-practised).
"""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "c38f5a1e7d92"
down_revision = "b27e4d9c1a63"
branch_labels = None
depends_on = None

_S = "app"


def _id() -> sa.Column[Any]:
    return sa.Column(
        "id", sa.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False
    )


def _org(table: str) -> sa.Column[Any]:
    return sa.Column(
        "org_id",
        sa.UUID(as_uuid=True),
        sa.ForeignKey(f"{_S}.orgs.id", ondelete="CASCADE", name=f"fk_{table}_org_id"),
        nullable=False,
    )


def _now(name: str) -> sa.Column[Any]:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def _fk(name: str, target: str, ondelete: str, *, nullable: bool, column: str) -> sa.Column[Any]:
    return sa.Column(
        column,
        sa.UUID(as_uuid=True),
        sa.ForeignKey(f"{_S}.{target}.id", ondelete=ondelete, name=name),
        nullable=nullable,
    )


def upgrade() -> None:
    op.create_table(
        "interviews",
        _id(),
        _org("interviews"),
        _fk(
            "fk_interviews_opp", "opportunities", "SET NULL", nullable=True, column="opportunity_id"
        ),
        _fk("fk_interviews_post", "job_posts", "SET NULL", nullable=True, column="job_post_id"),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("company_name", sa.String(300), nullable=False),
        sa.Column("company_domain", sa.String(253)),
        sa.Column("role_title", sa.String(300), nullable=False),
        sa.Column("role_family", sa.String(30), nullable=False),
        sa.Column("round_type", sa.String(30), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True)),
        sa.Column("format", sa.String(10), server_default="unknown", nullable=False),
        sa.Column("status", sa.String(12), server_default="proposed", nullable=False),
        sa.Column("notes", sa.Text()),
        _now("created_at"),
        _now("updated_at"),
        sa.PrimaryKeyConstraint("id", name="pk_interviews"),
        sa.CheckConstraint(
            "status IN ('proposed','preparing','ready','done','cancelled')",
            name="ck_interviews_status",
        ),
        sa.CheckConstraint(
            "source IN ('booking','application','email','manual')", name="ck_interviews_source"
        ),
        sa.CheckConstraint(
            "format IN ('video','phone','onsite','unknown')", name="ck_interviews_format"
        ),
        schema=_S,
    )
    op.create_index("ix_interviews_org_status", "interviews", ["org_id", "status"], schema=_S)

    op.create_table(
        "interviewers",
        _id(),
        _org("interviewers"),
        _fk("fk_interviewers_iv", "interviews", "CASCADE", nullable=False, column="interview_id"),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("title", sa.String(300)),
        sa.Column("profile_url", sa.String(2000)),
        sa.Column("pasted_text", sa.Text()),
        sa.Column("identity_status", sa.String(12), server_default="unconfirmed", nullable=False),
        sa.Column("card", pg.JSONB()),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        _now("created_at"),
        sa.PrimaryKeyConstraint("id", name="pk_interviewers"),
        sa.CheckConstraint(
            "identity_status IN ('unconfirmed','confirmed')", name="ck_interviewers_identity"
        ),
        schema=_S,
    )
    op.create_index("ix_interviewers_interview_id", "interviewers", ["interview_id"], schema=_S)

    op.create_table(
        "prep_packs",
        _id(),
        _org("prep_packs"),
        _fk("fk_prep_packs_iv", "interviews", "CASCADE", nullable=False, column="interview_id"),
        sa.Column("pack", pg.JSONB(), nullable=False),
        sa.Column("source_urls", pg.ARRAY(sa.Text()), server_default="{}", nullable=False),
        sa.Column("gaps", pg.ARRAY(sa.Text()), server_default="{}", nullable=False),
        sa.Column("playbook_version", sa.String(30), nullable=False),
        _now("generated_at"),
        sa.PrimaryKeyConstraint("id", name="pk_prep_packs"),
        schema=_S,
    )
    op.create_index(
        "ix_prep_packs_interview_id", "prep_packs", ["interview_id", "generated_at"], schema=_S
    )

    op.create_table(
        "experience_reports",
        _id(),
        _org("experience_reports"),
        sa.Column("company_domain", sa.String(253), nullable=False),
        sa.Column("role_family", sa.String(30), nullable=False),
        sa.Column("question_paraphrase", sa.Text(), nullable=False),
        sa.Column("source_url", sa.String(2000)),
        sa.Column("reported_at", sa.Date()),
        sa.Column("origin", sa.String(10), nullable=False),
        _now("created_at"),
        sa.PrimaryKeyConstraint("id", name="pk_experience_reports"),
        sa.CheckConstraint("origin IN ('pasted','search')", name="ck_experience_reports_origin"),
        schema=_S,
    )
    op.create_index(
        "ix_experience_reports_company",
        "experience_reports",
        ["org_id", "company_domain", "role_family"],
        schema=_S,
    )

    op.create_table(
        "mock_sessions",
        _id(),
        _org("mock_sessions"),
        _fk("fk_mock_sessions_iv", "interviews", "SET NULL", nullable=True, column="interview_id"),
        sa.Column("role_family", sa.String(30), nullable=False),
        sa.Column("round_type", sa.String(30), nullable=False),
        sa.Column("mode", sa.String(5), nullable=False),
        sa.Column("persona", sa.String(12), nullable=False),
        sa.Column("plan", pg.JSONB(), nullable=False),
        sa.Column("cursor", pg.JSONB(), server_default="{}", nullable=False),
        sa.Column("provider", sa.String(40)),
        sa.Column("model", sa.String(120)),
        _now("started_at"),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("minutes", sa.Integer(), nullable=False),
        sa.Column("cost_estimate_usd", sa.Float(), server_default="0", nullable=False),
        sa.Column("status", sa.String(10), server_default="active", nullable=False),
        sa.Column("report", pg.JSONB()),
        sa.Column("rubric_version", sa.String(30)),
        sa.PrimaryKeyConstraint("id", name="pk_mock_sessions"),
        sa.CheckConstraint("mode IN ('text','voice')", name="ck_mock_sessions_mode"),
        sa.CheckConstraint(
            "status IN ('active','scoring','scored','failed','abandoned')",
            name="ck_mock_sessions_status",
        ),
        schema=_S,
    )
    op.create_index(
        "ix_mock_sessions_org_started", "mock_sessions", ["org_id", "started_at"], schema=_S
    )

    op.create_table(
        "mock_turns",
        _id(),
        _org("mock_turns"),
        _fk("fk_mock_turns_sess", "mock_sessions", "CASCADE", nullable=False, column="session_id"),
        sa.Column("idx", sa.Integer(), nullable=False),
        sa.Column("speaker", sa.String(11), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("start_ms", sa.Integer()),
        sa.Column("end_ms", sa.Integer()),
        sa.Column("plan_item", sa.String(30)),
        _now("created_at"),
        sa.PrimaryKeyConstraint("id", name="pk_mock_turns"),
        sa.UniqueConstraint("session_id", "idx", name="uq_mock_turns_session_idx"),
        sa.CheckConstraint("speaker IN ('interviewer','candidate')", name="ck_mock_turns_speaker"),
        schema=_S,
    )

    op.create_table(
        "rubric_scores",
        _id(),
        _org("rubric_scores"),
        _fk(
            "fk_rubric_scores_sess", "mock_sessions", "CASCADE", nullable=False, column="session_id"
        ),
        sa.Column("competency", sa.String(40), nullable=False),
        sa.Column("score", sa.SmallInteger(), nullable=False),
        sa.Column("confidence", sa.String(6), nullable=False),
        sa.Column("quotes", pg.JSONB(), nullable=False),
        sa.Column("rubric_version", sa.String(30), nullable=False),
        _now("created_at"),
        sa.PrimaryKeyConstraint("id", name="pk_rubric_scores"),
        sa.UniqueConstraint("session_id", "competency", name="uq_rubric_scores_session_comp"),
        sa.CheckConstraint("score BETWEEN 1 AND 5", name="ck_rubric_scores_range"),
        sa.CheckConstraint("confidence IN ('low','medium','high')", name="ck_rubric_scores_conf"),
        sa.CheckConstraint("jsonb_array_length(quotes) >= 1", name="ck_rubric_scores_has_quotes"),
        schema=_S,
    )

    op.create_table(
        "practice_items",
        _id(),
        _org("practice_items"),
        sa.Column("competency", sa.String(40), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        _fk(
            "fk_practice_sess",
            "mock_sessions",
            "SET NULL",
            nullable=True,
            column="source_session_id",
        ),
        sa.Column("due_at", sa.DateTime(timezone=True)),
        sa.Column("done_at", sa.DateTime(timezone=True)),
        _now("created_at"),
        sa.PrimaryKeyConstraint("id", name="pk_practice_items"),
        schema=_S,
    )
    op.create_index(
        "ix_practice_items_org_done", "practice_items", ["org_id", "done_at"], schema=_S
    )


def downgrade() -> None:
    for table in (
        "practice_items",
        "rubric_scores",
        "mock_turns",
        "mock_sessions",
        "experience_reports",
        "prep_packs",
        "interviewers",
        "interviews",
    ):
        op.drop_table(table, schema=_S)
