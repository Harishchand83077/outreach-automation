"""The single writer of ``interviews.status`` (ADR-102).

Same device as ``app/db/opportunity.py``: lock the row, check the move against the domain graph,
write, all inside the caller's transaction. Nothing else may assign ``interviews.status``; a
structural test asserts it.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Interview
from app.domain.interview import InterviewStatus, assert_allowed


class InterviewNotFound(Exception):
    pass


async def lock_interview(
    session: AsyncSession, org_id: uuid.UUID, interview_id: uuid.UUID
) -> Interview:
    row = await session.scalar(
        select(Interview)
        .where(Interview.id == interview_id, Interview.org_id == org_id)
        .with_for_update()
    )
    if row is None:
        raise InterviewNotFound(str(interview_id))
    return row


async def transition(
    session: AsyncSession,
    *,
    org_id: uuid.UUID,
    interview_id: uuid.UUID,
    to_status: InterviewStatus,
    now: datetime | None = None,
) -> Interview:
    """Move an interview, or raise ``IllegalInterviewTransition``. Does not commit."""
    row = await lock_interview(session, org_id, interview_id)
    assert_allowed(InterviewStatus(row.status), to_status)
    row.status = to_status.value
    row.updated_at = now or datetime.now(tz=UTC)
    return row
