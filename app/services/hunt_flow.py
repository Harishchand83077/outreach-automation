"""What a stage change sets in motion, from a post to an offer (ADR-121).

Called by the one route that changes an opportunity's status, in the same transaction. It only
**prepares**: it creates a proposed interview and queues the free prep-pack job, or adds a task.
It sends nothing, spends no credit and approves nothing (hard rules 1, 5, 7). A person still
confirms the interview and reads the pack.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import interview as interview_db
from app.db import queue
from app.db.models import Interview, JobPost, Opportunity, Task
from app.db.queue import JobKind
from app.domain.interview import InterviewStatus, RoundType, infer_role_family
from app.domain.opportunity import OpportunityStatus

#: What each stage opens, and the round it is most likely to be.
_ROUND_FOR: dict[OpportunityStatus, RoundType] = {
    OpportunityStatus.IN_CONVERSATION: RoundType.RECRUITER,
    OpportunityStatus.INTERVIEWING: RoundType.HIRING_MANAGER,
}


def _company_name(domain: str | None, title: str) -> str:
    if domain:
        return domain.split(".")[0].replace("-", " ").title()
    return title


async def _add_task_once(session: AsyncSession, opp: Opportunity, title: str) -> None:
    have = await session.scalar(
        select(Task.id).where(Task.opportunity_id == opp.id, Task.title == title)
    )
    if have is None:
        now = datetime.now(tz=UTC)
        session.add(
            Task(
                org_id=opp.org_id,
                opportunity_id=opp.id,
                title=title,
                due_at=now,
                created_at=now,
                updated_at=now,
            )
        )


async def on_stage_change(
    session: AsyncSession, opp: Opportunity, to: OpportunityStatus
) -> uuid.UUID | None:
    """Set up the next stage's preparation. Returns the interview id when one was prepared."""
    if to in _ROUND_FOR:
        interview_id = await session.scalar(
            select(Interview.id).where(
                Interview.org_id == opp.org_id, Interview.opportunity_id == opp.id
            )
        )
        if interview_id is None:
            post = await session.get(JobPost, opp.job_post_id) if opp.job_post_id else None
            row = Interview(
                org_id=opp.org_id,
                opportunity_id=opp.id,
                job_post_id=opp.job_post_id,
                company_name=_company_name(opp.company_domain, opp.title)[:300],
                company_domain=opp.company_domain,
                role_title=(post.title if post else opp.title)[:300],
                role_family=infer_role_family(post.title if post else opp.title),
                round_type=_ROUND_FOR[to].value,
                format="unknown",
                source="application",
                status=InterviewStatus.PROPOSED.value,
            )
            session.add(row)
            await session.flush()
            interview_id = row.id
        if await _is_proposed(session, interview_id):
            await interview_db.transition(
                session,
                org_id=opp.org_id,
                interview_id=interview_id,
                to_status=InterviewStatus.PREPARING,
            )
        await queue.enqueue(
            session,
            org_id=opp.org_id,
            kind=JobKind.BUILD_PREP_PACK,
            payload={"interview_id": str(interview_id)},
            dedupe_key=f"prep:{interview_id}",
            priority=40,
        )
        await _add_task_once(session, opp, f"Read your interview prep: {opp.title}")
        return interview_id
    if to is OpportunityStatus.OFFER:
        await _add_task_once(
            session, opp, f"Check the company brief and pay range before you reply: {opp.title}"
        )
    return None


async def _is_proposed(session: AsyncSession, interview_id: uuid.UUID) -> bool:
    status = await session.scalar(select(Interview.status).where(Interview.id == interview_id))
    return status == InterviewStatus.PROPOSED.value
