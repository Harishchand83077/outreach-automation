"""Load approved first emails with how far each was edited (ADR-112). Read only."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.models import Campaign, Draft, Lead
from app.db.repo import OrgContext
from app.domain import edit_trend

MAX_APPROVALS = 1000


async def approvals(
    session: AsyncSession, ctx: OrgContext, *, campaign_id: uuid.UUID | None = None
) -> list[edit_trend.Approval]:
    """Approved first emails, oldest first, each with how far it was edited."""
    source = aliased(Draft)
    query = (
        select(Draft, source, Campaign.kind)
        .join(source, Draft.derived_from_id == source.id, isouter=True)
        .join(Lead, Lead.id == Draft.lead_id)
        .join(Campaign, Campaign.id == Lead.campaign_id, isouter=True)
        .where(
            Draft.org_id == ctx.org_id,
            Draft.kind == "initial",
            Draft.status.in_(("approved", "sent")),
            Draft.approved_at.is_not(None),
        )
    )
    if campaign_id is not None:
        query = query.where(Lead.campaign_id == campaign_id)
    rows = (
        await session.execute(query.order_by(Draft.approved_at.desc()).limit(MAX_APPROVALS))
    ).all()
    out: list[edit_trend.Approval] = []
    for draft, found, kind in reversed(rows):  # oldest first
        original: Draft | None = found  # outer join: may be absent
        if original is None:
            out.append(edit_trend.Approval(0.0, False, kind or "outreach"))
            continue
        ratio = edit_trend.edit_ratio(
            before_subject=original.subject or "",
            before_body=original.body or "",
            after_subject=draft.subject or "",
            after_body=draft.body or "",
        )
        out.append(edit_trend.Approval(ratio, ratio > 0, kind or "outreach"))
    return out


async def report(session: AsyncSession, ctx: OrgContext) -> dict[str, object]:
    return edit_trend.trend(await approvals(session, ctx))
