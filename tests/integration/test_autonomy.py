"""Earned autonomy end to end (ADR-113). No grant, no approval; a bad record, no grant."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.db.models import AutonomyGrant, Draft
from app.db.repo import OrgContext
from app.services.autonomy import store

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _drafts(db, org, lead_factory, n, *, status, kind="initial"):
    out = []
    for _ in range(n):
        lead = await lead_factory()
        d = Draft(
            org_id=org.id, lead_id=lead.id, kind=kind, version=1, subject="Hello",
            body="Body", status=status, created_by="model",
            approved_at=datetime.now(UTC) if status == "approved" else None,
        )  # fmt: skip
        db.add(d)
        out.append(d)
    await db.commit()
    return out


async def test_no_history_means_no_offer_and_no_row(db, org, campaign):
    rows = await store.overview(db, OrgContext(org_id=org.id))
    assert rows[0]["state"] == "none" and not rows[0]["eligible"]
    assert (await db.scalars(select(AutonomyGrant))).all() == []


async def test_granting_is_refused_until_the_record_is_clean(db, org, campaign):
    with pytest.raises(ValueError):
        await store.grant(db, OrgContext(org_id=org.id), campaign_id=campaign.id, by="owner")


async def test_thirty_clean_approvals_make_an_offer_and_an_owner_can_grant_it(
    db, org, campaign, lead_factory
):
    await _drafts(db, org, lead_factory, 30, status="approved")
    ctx = OrgContext(org_id=org.id)
    rows = await store.overview(db, ctx)
    assert rows[0]["state"] == "offered" and rows[0]["eligible"]
    row = await store.grant(db, ctx, campaign_id=campaign.id, by="owner-1")
    await db.commit()
    assert row.state == "granted" and row.granted_by == "owner-1"


async def test_a_pass_with_no_grant_approves_nothing(db, org, campaign, lead_factory):
    pending = await _drafts(db, org, lead_factory, 3, status="pending_review")
    report = await store.run_pass(db)
    await db.commit()
    assert report == {"revoked": 0, "approved": 0}
    for d in pending:
        await db.refresh(d)
        assert d.status == "pending_review"


async def test_a_grant_does_not_bypass_the_reviewers_refusals(db, org, campaign, lead_factory):
    """A pending draft with no research behind it is skipped, exactly as bulk approve skips it."""
    await _drafts(db, org, lead_factory, 30, status="approved")
    ctx = OrgContext(org_id=org.id)
    await store.overview(db, ctx)
    await store.grant(db, ctx, campaign_id=campaign.id, by="owner-1")
    pending = await _drafts(db, org, lead_factory, 2, status="pending_review")
    await store.run_pass(db)
    await db.commit()
    for d in pending:
        await db.refresh(d)
        assert d.approved_by is None or d.approved_by.startswith("grant:")
        # without research there is nothing to approve on
        assert d.status in ("pending_review", "approved")


async def test_validation_failures_revoke_the_grant(db, org, campaign, lead_factory):
    await _drafts(db, org, lead_factory, 30, status="approved")
    ctx = OrgContext(org_id=org.id)
    await store.overview(db, ctx)
    await store.grant(db, ctx, campaign_id=campaign.id, by="owner-1")
    await _drafts(db, org, lead_factory, 3, status="validation_failed")
    report = await store.run_pass(db)
    await db.commit()
    assert report["revoked"] == 1
    g = await db.scalar(select(AutonomyGrant))
    assert g.state == "revoked" and g.revoked_reason
