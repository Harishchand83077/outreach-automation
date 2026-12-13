"""What the workspace's own results say (ADR-111). Reads only; nothing here changes a prompt."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.api.deps import CurrentUserDep, SessionDep
from app.services.insights import edit_trend, what_works

router = APIRouter(tags=["insights"])


@router.get("/insights/what-works")
async def what_works_report(user: CurrentUserDep, session: SessionDep) -> dict[str, Any]:
    """Positive-reply counts by angle, evidence kind, single claim and segment.

    A rate is null below the floor; a hint appears only when one group is clearly ahead.
    """
    return (await what_works.report(session, user.ctx)).as_dict()


@router.get("/insights/edit-trend")
async def edit_trend_report(user: CurrentUserDep, session: SessionDep) -> dict[str, Any]:
    """How far reviewers move drafts, and whether that is shrinking. Effort, not quality."""
    return await edit_trend.report(session, user.ctx)
