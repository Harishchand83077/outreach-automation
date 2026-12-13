"""Evidence, offers, grants, and the one pass that approves under a grant (ADR-113).

**The only code that approves a draft without a person's click lives in `run_pass`**, and it does
so by calling `drafts.bulk_approve`, whose refusals (failed validation, thin research, low
confidence, the booking-webhook secret) therefore apply unchanged. The approver recorded on the
draft is `grant:<id>`, so the audit trail says which standing decision approved it, never a
person's name. A structural test asserts nothing else uses that prefix.

It never touches the send mode: approving makes a lead eligible and the single send guard, the
window, the cap, suppression and mailbox pauses decide everything after that.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import drafts as draft_store
from app.db.models import AutonomyGrant, Campaign, Draft, Lead, LeadOutcome, Message
from app.db.repo import OrgContext
from app.db.state import record_event
from app.domain import autonomy
from app.services import alerts
from app.services.insights import edit_trend as trend_loader

logger = logging.getLogger(__name__)

#: Words in `approved_by` that mark a standing-grant approval.
APPROVER_PREFIX = "grant:"
#: Research confidence required of a draft approved under a grant. Higher than a person's bulk
#: default of 0.6, because nobody is reading it.
MIN_CONFIDENCE = 0.7


async def evidence_for(
    session: AsyncSession, ctx: OrgContext, campaign_id: uuid.UUID
) -> autonomy.Evidence:
    approvals = await trend_loader.approvals(session, ctx, campaign_id=campaign_id)

    rows = (
        await session.execute(
            select(LeadOutcome.outcome)
            .select_from(Message)
            .join(Lead, Lead.id == Message.lead_id)
            .join(LeadOutcome, LeadOutcome.lead_id == Message.lead_id, isouter=True)
            .where(
                Message.org_id == ctx.org_id,
                Message.direction == "out",
                Message.status == "sent",
                Message.kind == "initial",
                Lead.campaign_id == campaign_id,
            )
            .order_by(Message.created_at.desc())
            .limit(autonomy.RECENT_SENDS)
        )
    ).all()
    outcomes = [r[0] for r in rows]

    failures = (
        await session.scalars(
            select(Draft.status)
            .join(Lead, Lead.id == Draft.lead_id)
            .where(
                Draft.org_id == ctx.org_id,
                Draft.kind == "initial",
                Lead.campaign_id == campaign_id,
            )
            .order_by(Draft.created_at.desc())
            .limit(autonomy.RECENT_SENDS)
        )
    ).all()
    return autonomy.Evidence(
        edit_ratios=tuple(a.ratio for a in approvals),
        recent_sends=len(outcomes),
        recent_bounces=sum(1 for o in outcomes if o == "bounce"),
        recent_harm=sum(1 for o in outcomes if o in ("unsubscribe", "hostile")),
        recent_validation_failures=sum(1 for s in failures if s == "validation_failed"),
    )


async def overview(session: AsyncSession, ctx: OrgContext) -> list[dict[str, Any]]:
    """Every outreach campaign with its eligibility and any grant. Offers are written here, so
    the owner sees them; writing an offer changes no behaviour."""
    campaigns = (
        await session.scalars(
            select(Campaign).where(Campaign.org_id == ctx.org_id, Campaign.kind == "outreach")
        )
    ).all()
    grants = {
        g.campaign_id: g
        for g in (
            await session.scalars(select(AutonomyGrant).where(AutonomyGrant.org_id == ctx.org_id))
        ).all()
    }
    out: list[dict[str, Any]] = []
    for campaign in campaigns:
        ev = await evidence_for(session, ctx, campaign.id)
        elig = autonomy.eligibility(ev)
        grant = grants.get(campaign.id)
        if elig.eligible and grant is None:
            grant = AutonomyGrant(
                org_id=ctx.org_id, campaign_id=campaign.id, state="offered", basis=elig.stats
            )
            session.add(grant)
            await session.flush()
        state = grant.state if grant else "none"
        # A revoked campaign may be offered again only once it is eligible again, and only the
        # owner can turn that offer into a grant.
        out.append(
            {
                "campaign_id": str(campaign.id),
                "campaign": campaign.name,
                "state": state,
                "eligible": elig.eligible,
                "reasons": elig.reasons,
                "stats": elig.stats,
                "revoked_reason": grant.revoked_reason if grant and state == "revoked" else None,
                "granted_by": grant.granted_by if grant else None,
            }
        )
    return out


async def grant(
    session: AsyncSession, ctx: OrgContext, *, campaign_id: uuid.UUID, by: str
) -> AutonomyGrant:
    """The owner says yes. Refused unless the campaign is eligible right now."""
    campaign = await session.scalar(
        select(Campaign).where(
            Campaign.id == campaign_id, Campaign.org_id == ctx.org_id, Campaign.kind == "outreach"
        )
    )
    if campaign is None:
        raise LookupError("No such outreach campaign.")
    elig = autonomy.eligibility(await evidence_for(session, ctx, campaign_id))
    if not elig.eligible:
        raise ValueError("Not eligible yet: " + " ".join(elig.reasons))
    row = await session.scalar(
        select(AutonomyGrant).where(
            AutonomyGrant.org_id == ctx.org_id, AutonomyGrant.campaign_id == campaign_id
        )
    )
    now = datetime.now(UTC)
    if row is None:
        row = AutonomyGrant(org_id=ctx.org_id, campaign_id=campaign_id)
        session.add(row)
    row.state = "granted"
    row.basis = elig.stats
    row.granted_by = by
    row.granted_at = now
    row.revoked_at = None
    row.revoked_reason = None
    await session.flush()
    await record_event(
        session,
        org_id=ctx.org_id,
        type="autonomy_granted",
        actor="user",
        actor_id=by,
        campaign_id=campaign_id,
        data=dict(elig.stats),
    )
    return row


async def revoke(
    session: AsyncSession,
    ctx: OrgContext,
    *,
    campaign_id: uuid.UUID,
    reason: str,
    actor: str,
) -> bool:
    row = await session.scalar(
        select(AutonomyGrant).where(
            AutonomyGrant.org_id == ctx.org_id,
            AutonomyGrant.campaign_id == campaign_id,
            AutonomyGrant.state == "granted",
        )
    )
    if row is None:
        return False
    row.state = "revoked"
    row.revoked_at = datetime.now(UTC)
    row.revoked_reason = reason[:500]
    await session.flush()
    await record_event(
        session,
        org_id=ctx.org_id,
        type="autonomy_revoked",
        actor="system" if actor == "system" else "user",
        actor_id=None if actor == "system" else actor,
        campaign_id=campaign_id,
        data={"reason": reason},
    )
    return True


async def revoke_all(session: AsyncSession, ctx: OrgContext, *, actor: str) -> int:
    ids = (
        await session.scalars(
            select(AutonomyGrant.campaign_id).where(
                AutonomyGrant.org_id == ctx.org_id, AutonomyGrant.state == "granted"
            )
        )
    ).all()
    n = 0
    for cid in ids:
        n += int(
            await revoke(session, ctx, campaign_id=cid, reason="Revoked by a person.", actor=actor)
        )
    return n


async def run_pass(session: AsyncSession) -> dict[str, int]:
    """Re-check every granted campaign, revoke the ones that went bad, approve for the rest.

    Called by the scheduler. With no `granted` rows it does nothing, which is the state of every
    deployment until an owner says yes.
    """
    report = {"revoked": 0, "approved": 0}
    grants = (
        await session.scalars(select(AutonomyGrant).where(AutonomyGrant.state == "granted"))
    ).all()
    for g in grants:
        ctx = OrgContext(org_id=g.org_id)
        ev = await evidence_for(session, ctx, g.campaign_id)
        why = autonomy.revocation(ev)
        if why:
            await revoke(session, ctx, campaign_id=g.campaign_id, reason=why, actor="system")
            await alerts.raise_alert(
                session,
                org_id=g.org_id,
                kind="autonomy_revoked",
                message=f"Auto-approval was switched off for a campaign: {why}",
                severity="warning",
            )
            report["revoked"] += 1
            continue
        pending = (
            await session.scalars(
                select(Draft.id)
                .join(Lead, Lead.id == Draft.lead_id)
                .where(
                    Draft.org_id == g.org_id,
                    Draft.kind == "initial",
                    Draft.status == "pending_review",
                    Lead.campaign_id == g.campaign_id,
                )
                .order_by(Draft.created_at)
                .limit(autonomy.MAX_PER_PASS)
            )
        ).all()
        if not pending:
            continue
        approved, _skipped = await draft_store.bulk_approve(
            session,
            ctx,
            draft_ids=list(pending),
            approved_by=f"{APPROVER_PREFIX}{g.id}",
            min_confidence=MIN_CONFIDENCE,
        )
        report["approved"] += len(approved)
    return report
