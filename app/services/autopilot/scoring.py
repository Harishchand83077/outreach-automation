"""Deciding which postings to score by themselves, and which have cleared the bar (ADR-087).

**What runs by itself is only what is free.** Scoring reads a posting with the free model chain and
compares it to confirmed facts with rules. It never touches a provider credit, a mailbox or a
lead: a contact lookup stays a button press (ADR-041) and nothing here can send (hard rule 7).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import queue
from app.db.models import FitScoreRow, JobPost, Opportunity
from app.db.queue import JobKind
from app.db.repo import OrgContext
from app.services.autopilot import settings as autopilot_settings


async def enqueue_scores(
    session: AsyncSession, ctx: OrgContext, posts: list[JobPost], *, now: datetime | None = None
) -> int:
    """Queue a score for each posting that has text and none yet. Returns how many were queued.

    Quiet by design: a switch that is off, a day's allowance used up, or a duplicate in the queue
    each mean "not now", never an error, because this runs inside a poll or a save that has other
    work to finish and must not fail it.
    """
    config = await autopilot_settings.get(session, ctx)
    if not config.auto_score:
        return 0
    moment = now or datetime.now(tz=UTC)
    spent = int(
        await session.scalar(
            select(func.count())
            .select_from(FitScoreRow)
            .where(
                FitScoreRow.org_id == ctx.org_id,
                FitScoreRow.computed_at >= moment - timedelta(days=1),
            )
        )
        or 0
    )
    room = autopilot_settings.DAILY_AUTO_SCORES - spent
    queued = 0
    for post in posts:
        if queued >= room:
            break
        if not (post.body_text or "").strip() or post.status != "open":
            continue
        if await session.scalar(
            select(FitScoreRow.id).where(
                FitScoreRow.org_id == ctx.org_id, FitScoreRow.job_post_id == post.id
            )
        ):
            continue
        job = await queue.enqueue(
            session,
            org_id=ctx.org_id,
            kind=JobKind.SCORE_FIT,
            payload={"job_post_id": str(post.id)},
            dedupe_key=f"fit:{post.id}",
        )
        if job is not None:
            queued += 1
    return queued


async def shortlist(
    session: AsyncSession, ctx: OrgContext, *, limit: int = 50
) -> list[tuple[JobPost, FitScoreRow]]:
    """Open postings whose score clears the threshold and that nobody has started pursuing.

    A posting with an opportunity is already in hand, so it leaves this list rather than staying to
    be pressed twice. Archiving a posting (the dashboard's "not for me") removes it as well.
    """
    config = await autopilot_settings.get(session, ctx)
    rows = await session.execute(
        select(JobPost, FitScoreRow)
        .join(
            FitScoreRow,
            (FitScoreRow.job_post_id == JobPost.id) & (FitScoreRow.org_id == JobPost.org_id),
        )
        .where(
            JobPost.org_id == ctx.org_id,
            JobPost.status == "open",
            FitScoreRow.score >= config.fit_threshold,
            ~select(Opportunity.id)
            .where(Opportunity.job_post_id == JobPost.id, Opportunity.org_id == JobPost.org_id)
            .exists(),
        )
        .order_by(FitScoreRow.score.desc(), JobPost.fetched_at.desc())
        .limit(max(1, min(limit, 100)))
    )
    return [(post, fit) for post, fit in rows.all()]


def clears(score: float, threshold: float) -> bool:
    return score >= threshold


async def post_for(session: AsyncSession, ctx: OrgContext, post_id: uuid.UUID) -> JobPost | None:
    post = await session.get(JobPost, post_id)
    return post if post is not None and post.org_id == ctx.org_id else None
