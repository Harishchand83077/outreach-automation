"""The two background jobs of the Interview Room (ADR-102): build a pack, score a session.

Both are written as functions of `(session, org, router)` so they are tested with a fake router
and the worker's handlers stay a few lines.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import interview as interview_db
from app.db.models import Interview, Interviewer, MockSession, PracticeItem, RubricScore
from app.db.repo import OrgContext
from app.domain.interview import InterviewStatus, playbook_for, round_competencies
from app.services.candidate.profile import list_facts
from app.services.interview import interviewer as card_service
from app.services.interview import pack as pack_service
from app.services.interview import score as score_service
from app.services.interview import session as mock

logger = logging.getLogger(__name__)


class NothingToDo(Exception):
    """A correct refusal (no such interview, nothing to score); recorded, not retried."""


async def prepare(
    session: AsyncSession, org_id: uuid.UUID, interview_id: uuid.UUID, router: Any
) -> None:
    """Write missing interviewer cards, compose and store the pack, mark the interview ready."""
    ctx = OrgContext(org_id=org_id)
    iv = await session.get(Interview, interview_id)
    if iv is None or iv.org_id != org_id:
        raise NothingToDo(f"interview {interview_id} not found in this org")
    people = (
        await session.scalars(
            select(Interviewer).where(
                Interviewer.interview_id == iv.id,
                Interviewer.org_id == org_id,
                Interviewer.deleted_at.is_(None),
                Interviewer.card.is_(None),
            )
        )
    ).all()
    for person in people:
        card, notes = await card_service.build_card(
            router=router, pasted_text=person.pasted_text or "", profile_url=person.profile_url
        )
        person.card = card
        if notes:
            logger.info(
                "interviewer card notes", extra={"interviewer_id": str(person.id), "n": len(notes)}
            )
    await pack_service.build(session, ctx, iv)
    if InterviewStatus(iv.status) == InterviewStatus.PREPARING:
        await interview_db.transition(
            session, org_id=org_id, interview_id=iv.id, to_status=InterviewStatus.READY
        )


async def score(
    session: AsyncSession, org_id: uuid.UUID, session_id: uuid.UUID, router: Any
) -> None:
    """Score a finished mock session and store the report, the rubric rows and the drills."""
    ms = await session.get(MockSession, session_id)
    if ms is None or ms.org_id != org_id:
        raise NothingToDo(f"session {session_id} not found in this org")
    if ms.status == "scored":
        return
    turns = await mock.load_turns(session, ms.id, org_id)
    if not any(t.speaker == "candidate" for t in turns):
        ms.status = "abandoned"
        return
    pb = playbook_for(ms.role_family)
    comps = round_competencies(pb, ms.round_type)
    facts = await list_facts(session, OrgContext(org_id=org_id), confirmed_only=True)
    confirmed = {f.fact_id: f.statement for f in facts}

    report = await score_service.run(router, turns=turns, pb=pb, comps=comps, confirmed=confirmed)

    await session.execute(delete(RubricScore).where(RubricScore.session_id == ms.id))
    # Scoring can run twice (inline from the page and from the queue); drills must not double.
    await session.execute(delete(PracticeItem).where(PracticeItem.source_session_id == ms.id))
    for row in report["scorecard"]:
        if row["not_enough_evidence"]:
            continue
        session.add(
            RubricScore(
                org_id=org_id,
                session_id=ms.id,
                competency=row["competency"],
                score=row["score"],
                confidence=row["confidence"],
                quotes=row["quotes"],
                rubric_version=pb.version,
            )
        )
    for drill in report["practice"]:
        session.add(
            PracticeItem(
                org_id=org_id,
                competency=drill["competency"],
                prompt=drill["prompt"],
                source_session_id=ms.id,
            )
        )
    ms.report = report
    ms.rubric_version = pb.version
    ms.status = "scored"
    ms.ended_at = ms.ended_at or datetime.now(tz=UTC)
