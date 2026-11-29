"""The review queue carries the text behind each claim (ADR-101)."""

# ruff: noqa: F811 -- the shared api/owner fixtures are imported and used as test parameters.

from __future__ import annotations

import pytest

from app.db.models import Draft

from .test_api_settings import api, keypair, member, owner  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_each_claim_comes_back_with_the_text_its_citation_resolves_to(
    api, owner, db, org, campaign, lead_factory
):
    campaign.persona = {
        **(campaign.persona or {}),
        "proof_points": [{"id": "pp1", "text": "Rebuilt a payments pipeline at 3x throughput."}],
    }
    lead = await lead_factory(state="AWAITING_APPROVAL", email="claims@example.com")
    db.add(
        Draft(
            org_id=org.id,
            lead_id=lead.id,
            kind="initial",
            version=1,
            subject="Hello",
            body="We rebuilt a pipeline. We also did something nobody can check.",
            status="pending_review",
            claims=[
                {"text": "We rebuilt a pipeline", "evidence_ref": "pp1"},
                {"text": "something nobody can check", "evidence_ref": "pp9"},
            ],
        )
    )
    await db.commit()

    body = api.get(f"/api/v1/review/drafts?campaign_id={campaign.id}", headers=owner).json()
    claims = body["drafts"][0]["claims"]

    assert claims[0]["evidence"] == "Rebuilt a payments pipeline at 3x throughput."
    assert claims[0]["source"] == "your proof point"
    # A citation that resolves to nothing is reported as nothing, never filled in.
    assert claims[1]["evidence"] is None and claims[1]["source"] is None


async def test_a_draft_with_no_claims_returns_an_empty_list(
    api, owner, db, org, campaign, lead_factory
):
    lead = await lead_factory(state="AWAITING_APPROVAL", email="noclaims@example.com")
    db.add(
        Draft(
            org_id=org.id,
            lead_id=lead.id,
            kind="initial",
            version=1,
            subject="Hi",
            body="Hello.",
            status="pending_review",
        )
    )
    await db.commit()

    response = api.get(f"/api/v1/review/drafts?campaign_id={campaign.id}", headers=owner)

    assert response.status_code == 200, response.text
    assert response.json()["drafts"][0]["claims"] == []
