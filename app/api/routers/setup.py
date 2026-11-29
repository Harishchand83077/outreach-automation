"""Setup's one read: what is configured, and whether it works (ADR-097).

Read-only. It calls no provider, makes no DNS lookup, never touches SMTP and enqueues nothing; see
`app/services/setup_health.py` for why that is asserted by a test rather than promised.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select

from app.api.deps import CurrentUserDep, SessionDep
from app.db.models import Campaign, Mailbox, Message
from app.domain.campaign import CampaignSettings
from app.domain.forecast import MailboxTerms, forecast
from app.domain.scheduling import ist_day_bounds
from app.services import setup_health

router = APIRouter(tags=["setup"])


@router.get("/setup/health")
async def read_setup_health(user: CurrentUserDep, session: SessionDep) -> dict[str, Any]:
    steps = await setup_health.collect(session, user.ctx)
    return {"steps": steps, "generated_at": datetime.now(tz=UTC).isoformat()}


@router.get("/setup/send-forecast")
async def read_send_forecast(
    user: CurrentUserDep,
    session: SessionDep,
    campaign_id: uuid.UUID,
    at: datetime | None = None,
) -> dict[str, Any]:
    """When a draft approved at `at` (default: now) would be sent, and the week ahead.

    **A read, and nothing else.** It uses `domain.scheduling`, the same functions the sender uses,
    so the answer cannot drift from what actually happens; it enqueues nothing and cannot send. It
    does not say whether the mode would mail, log or restrict: the screen shows the mode it reads
    from `/admin/sending-config`.
    """
    campaign = await session.scalar(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.org_id == user.org_id)
    )
    if campaign is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such campaign.")
    settings = CampaignSettings.model_validate(campaign.settings or {})
    box = await session.scalar(
        select(Mailbox).where(Mailbox.org_id == user.org_id).order_by(Mailbox.created_at).limit(1)
    )
    now = datetime.now(tz=UTC)
    start, end = ist_day_bounds(now, settings)
    sent_today = int(
        await session.scalar(
            select(func.count())
            .select_from(Message)
            .where(
                Message.org_id == user.org_id,
                Message.direction == "out",
                Message.sent_at >= start,
                Message.sent_at < end,
            )
        )
        or 0
    )
    terms = MailboxTerms(
        warmup_started_on=box.warmup_started_on if box else None,
        warmup_start=box.warmup_start if box else 20,
        warmup_step=box.warmup_step if box else 10,
        warmup_step_days=box.warmup_step_days if box else 2,
        daily_cap=box.daily_cap if box else None,
    )
    result = forecast(settings=settings, box=terms, sent_today=sent_today, now=now, at=at)
    result["mailbox"] = (
        None if box is None else {"from_email": box.from_email, "paused": bool(box.paused)}
    )
    return result
