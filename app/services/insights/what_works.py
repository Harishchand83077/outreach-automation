"""Load sent first emails with their evidence and outcome, then summarise (ADR-111).

Read only. One query, bounded, scoped to the caller's org. The grouping itself is
`domain.attribution`, which has no I/O, so what is measured here is only *which rows*.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Campaign, Draft, LeadOutcome, Message
from app.db.repo import OrgContext
from app.domain import attribution

#: A ceiling so this cannot become a query that grows without limit.
MAX_SENDS = 5000


def send_from(claims: object, outcome: str | None, segment: str) -> attribution.SentEmail:
    """Build one `SentEmail` from a draft's stored claims. Tolerant of odd stored shapes."""
    refs: list[str] = []
    texts: list[str] = []
    if isinstance(claims, list):
        for c in claims:
            if isinstance(c, dict) and isinstance(c.get("evidence_ref"), str):
                refs.append(c["evidence_ref"])
                texts.append(str(c.get("text") or "")[:140])
    return attribution.SentEmail(
        refs=tuple(refs), claim_texts=tuple(texts), outcome=outcome, segment=segment
    )


async def report(session: AsyncSession, ctx: OrgContext) -> attribution.Report:
    rows = (
        await session.execute(
            select(Draft.claims, LeadOutcome.outcome, Campaign.kind)
            .select_from(Message)
            .join(Draft, Draft.id == Message.draft_id)
            .join(LeadOutcome, LeadOutcome.lead_id == Message.lead_id, isouter=True)
            .join(Campaign, Campaign.id == LeadOutcome.campaign_id, isouter=True)
            .where(
                Message.org_id == ctx.org_id,
                Message.direction == "out",
                Message.status == "sent",
                Message.kind == "initial",
            )
            .order_by(Message.created_at.desc())
            .limit(MAX_SENDS)
        )
    ).all()
    return attribution.summarise(send_from(c, o, k or "outreach") for c, o, k in rows)
