"""Turning a proposed contact into a lead, through the ordinary importer (ADR-041, ADR-087).

Moved out of the router so the button press and the autopilot take **one** path. That path is
`importer.commit`, which is where the suppression check, the MX check, the already-in-this-campaign
check and the free-mail warning live; a second lead-creation path would be a second place every
one of those could be forgotten, and the one that must not be is suppression.
"""

from __future__ import annotations

import uuid

from fastapi import status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Campaign, ContactCandidate
from app.db.repo import OrgContext
from app.services.importer import first_job
from app.services.importer import service as importer
from app.services.jobposts import boards
from app.services.research import company_cache


class ImportRefused(Exception):
    """The proposal cannot become a lead. `status_code` is what a route should answer."""

    def __init__(self, message: str, status_code: int = status.HTTP_422_UNPROCESSABLE_ENTITY):
        super().__init__(message)
        self.status_code = status_code


async def import_candidate(
    session: AsyncSession, ctx: OrgContext, *, row: ContactCandidate, campaign_id: uuid.UUID
) -> uuid.UUID:
    """Create the lead and queue its first job. The caller commits. Returns the lead id."""
    if row.state == "imported":
        raise ImportRefused("That contact is already a lead in this workspace.", 409)
    if not row.email:
        raise ImportRefused(
            "That proposal has no email address. Apollo's search returns names and titles "
            "and keeps addresses behind an enrichment credit, so there is nothing to import yet."
        )
    campaign = await session.scalar(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.org_id == ctx.org_id)
    )
    if campaign is None:
        raise ImportRefused("No such campaign.", status.HTTP_404_NOT_FOUND)

    # A job board's host is not a company (ADR-047): importing it would research the board and
    # draft an email about it, and `cache_key()` would share one research row across every lead.
    if boards.is_board_url(f"https://{row.company_domain}"):
        raise ImportRefused(
            f"This contact is recorded against {row.company_domain}, which is a job board "
            "rather than a company. Importing it would research the board and draft an "
            "email about it. Look the contact up again with the company's own domain."
        )

    # The importer requires a company name and a provider does not give one. The shared cache
    # usually has it; otherwise the domain itself, a true fact, never a name guessed from it.
    cached = await company_cache.get(session, domain=row.company_domain)
    company_name = (cached.profile.name if cached else None) or row.company_domain

    sheet = importer.one_row_csv(
        email=row.email,
        full_name=row.full_name,
        company_name=company_name,
        company_url=f"https://{row.company_domain}",
        job_title=row.title,
        linkedin_url=row.profile_url,
    )
    leads, preview = await importer.commit(
        session, ctx, data=sheet, filename="contact.csv", campaign_id=campaign_id
    )
    await first_job.queue_for(session, org_id=ctx.org_id, campaign=campaign, leads=leads)

    if not leads:
        # The importer's own verdict, because it knows which refusal it was.
        reasons = [reason for verdict in preview.rows for reason in verdict.reasons]
        raise ImportRefused(
            "; ".join(str(reason) for reason in reasons[:3])
            or "That contact cannot be imported into this campaign."
        )

    row.state = "imported"
    row.lead_id = leads[0].id
    return leads[0].id
