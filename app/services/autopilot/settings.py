"""One workspace's autopilot settings. No row means the defaults."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AutopilotSettings
from app.db.repo import OrgContext

DEFAULT_THRESHOLD = 0.6
#: A ceiling on automatic scoring per rolling day. Each score is one extraction call on the
#: free model chain, and a board with 300 postings must not spend a day's quota on one poll.
DAILY_AUTO_SCORES = 40
#: Credits the autopilot may spend per rolling day, whatever the settings say. The owner turned
#: automatic lookups on knowingly; this is the ceiling that keeps a busy board from spending a
#: month of credits in an afternoon.
AUTO_LOOKUPS_PER_DAY = 5


@dataclass(frozen=True)
class Settings:
    fit_threshold: float
    auto_score: bool
    auto_lookup: bool = False
    auto_campaign_id: uuid.UUID | None = None


async def get(session: AsyncSession, ctx: OrgContext) -> Settings:
    row = await session.get(AutopilotSettings, ctx.org_id)
    if row is None:
        return Settings(fit_threshold=DEFAULT_THRESHOLD, auto_score=True)
    return _of(row)


def _of(row: AutopilotSettings) -> Settings:
    return Settings(
        fit_threshold=row.fit_threshold,
        auto_score=row.auto_score,
        auto_lookup=row.auto_lookup,
        auto_campaign_id=row.auto_campaign_id,
    )


async def save(
    session: AsyncSession,
    ctx: OrgContext,
    *,
    fit_threshold: float | None = None,
    auto_score: bool | None = None,
    auto_lookup: bool | None = None,
    auto_campaign_id: uuid.UUID | None = None,
) -> Settings:
    if fit_threshold is not None and not 0.0 <= fit_threshold <= 1.0:
        raise ValueError("the threshold is a fraction between 0 and 1")
    row = await session.get(AutopilotSettings, ctx.org_id)
    if row is None:
        row = AutopilotSettings(org_id=ctx.org_id, fit_threshold=DEFAULT_THRESHOLD, auto_score=True)
        session.add(row)
    if fit_threshold is not None:
        row.fit_threshold = fit_threshold
    if auto_score is not None:
        row.auto_score = auto_score
    if auto_campaign_id is not None:
        row.auto_campaign_id = auto_campaign_id
    if auto_lookup is not None:
        if auto_lookup and row.auto_campaign_id is None:
            raise ValueError("choose the campaign recruiters are imported into first")
        row.auto_lookup = auto_lookup
    row.updated_at = datetime.now(tz=UTC)
    await session.flush()
    return _of(row)
