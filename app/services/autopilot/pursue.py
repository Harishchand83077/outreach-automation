"""Looking up and importing a recruiter for a posting that cleared the bar, by itself (ADR-087).

**This is the one place a provider credit is spent without a press**, and it exists because the
owner switched it on and capped it. ADR-041 made every lookup a button press so that nothing but a
click could spend the user's money; the owner has chosen to move that click to "this posting cleared
my threshold". What keeps it safe is therefore not the absence of a path but the bounds on it:

- off by default; needs a campaign chosen first (`autopilot_settings`);
- at most `AUTO_LOOKUPS_PER_DAY` automatic lookups a rolling day, on top of the ordinary daily
  budget `lookup.run` already enforces, and it never runs for a posting that was looked up before;
- one provider, the workspace's own first usable key, and only for a company whose own domain is
  known (a board host is never looked up, ADR-047);
- only an address the provider marked **verified** is imported. A guess is a naming pattern, and
  mailing one is how a bounce rate rises;
- the import is the ordinary importer, so suppression, MX and duplicate checks apply, and the
  first email lands in the review queue like any other (`review_all`). Nothing here sends.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.settings import Settings
from app.db import queue
from app.db.models import CONTACT_PROVIDERS, ContactCandidate, Event, JobPost, ProviderCredential
from app.db.queue import JobKind
from app.db.repo import OrgContext
from app.services.autopilot import scoring
from app.services.autopilot import settings as autopilot_settings
from app.services.candidate import fit_store
from app.services.contacts import importing, lookup
from app.services.contacts.waterfall import ordered_providers
from app.services.importer.sheet import SheetError
from app.services.jobposts import company as jobcompany

#: Recorded as the actor on the audit row, so the day's automatic spend is countable.
ACTOR = "autopilot"
ROLE_HINT = "recruiter talent acquisition hiring"


async def queue_if_worth_it(session: AsyncSession, ctx: OrgContext, post: JobPost) -> bool:
    """Queue a pursuit if the posting cleared the bar and the owner turned this on."""
    config = await autopilot_settings.get(session, ctx)
    if not config.auto_lookup or config.auto_campaign_id is None:
        return False
    fit = await fit_store.latest(session, ctx, job_post_id=post.id)
    if fit is None or not scoring.clears(fit.score, config.fit_threshold):
        return False
    job = await queue.enqueue(
        session,
        org_id=ctx.org_id,
        kind=JobKind.PURSUE_POSTING,
        payload={"job_post_id": str(post.id)},
        dedupe_key=f"pursue:{post.id}",
    )
    return job is not None


async def _spent_today(session: AsyncSession, ctx: OrgContext, now: datetime) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(Event)
            .where(
                Event.org_id == ctx.org_id,
                Event.type == lookup.LOOKUP_EVENT,
                Event.actor_id == ACTOR,
                Event.at >= now - timedelta(days=1),
            )
        )
        or 0
    )


async def run(
    session: AsyncSession,
    ctx: OrgContext,
    post: JobPost,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> str:
    """One automatic pursuit. Returns a sentence saying what happened (or why nothing did)."""
    moment = now or datetime.now(tz=UTC)
    config = await autopilot_settings.get(session, ctx)
    if not config.auto_lookup or config.auto_campaign_id is None:
        return "automatic lookups are off"
    if await _spent_today(session, ctx, moment) >= autopilot_settings.AUTO_LOOKUPS_PER_DAY:
        return "today's automatic lookups are used up"

    already = await session.scalar(
        select(ContactCandidate.id).where(
            ContactCandidate.org_id == ctx.org_id, ContactCandidate.job_post_id == post.id
        )
    )
    if already is not None:
        return "this posting already has proposed contacts"

    ref = await jobcompany.resolve(session, post)
    if not ref.known:
        return "the company's own domain is not known"

    credentials = list(
        (
            await session.scalars(
                select(ProviderCredential).where(
                    ProviderCredential.org_id == ctx.org_id,
                    ProviderCredential.revoked_at.is_(None),
                    ProviderCredential.provider.in_(CONTACT_PROVIDERS),
                )
            )
        ).all()
    )
    ordered = ordered_providers(credentials)
    if not ordered:
        return "no usable provider key"

    try:
        result = await lookup.run(
            session,
            ctx,
            provider=ordered[0].provider,
            domain=ref.domain,
            job_post_id=post.id,
            role_hint=ROLE_HINT,
            settings=settings,
        )
    except lookup.LookupRefused as refused:
        return f"lookup refused: {refused}"

    best = next(
        (
            row
            for row in result.proposed
            if row.email and (row.email_status or "").lower() == "verified"
        ),
        None,
    )
    if best is None:
        return f"{len(result.proposed)} proposed, none with a verified address"
    try:
        await importing.import_candidate(
            session, ctx, row=best, campaign_id=config.auto_campaign_id
        )
    except (importing.ImportRefused, SheetError, queue.QueueFull) as refused:
        return f"found {best.full_name} but could not import: {refused}"
    return f"imported {best.full_name} into the campaign; the draft awaits your review"
