"""The market feed: funding, layoffs and hiring read from public sources (ADR-123).

Read and triage only. Nothing here sends, fetches or creates a lead. **Watching a company** adds it
to the existing watchlist (ADR-049), which is what turns a funding headline into hiring signals and
job postings; the owner supplies the company's domain because a headline does not carry one.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, status
from sqlalchemy import select

from app.api.deps import CurrentUserDep, SessionDep
from app.db import queue
from app.db.models import MarketEvent
from app.db.queue import JobKind
from app.db.repo import OrgContext
from app.services.market import research
from app.services.signals import watchlist
from app.services.signals.watchlist import WatchRefused

router = APIRouter(tags=["market"])


def _row(row: MarketEvent) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "kind": row.kind,
        "source": row.source,
        "company_name": row.company_name,
        "company_domain": row.company_domain,
        "title": row.title,
        "url": row.url,
        "amount": row.amount_text,
        "summary": row.summary,
        "state": row.state,
        "observed_at": row.observed_at.isoformat() if row.observed_at else None,
    }


@router.get("/market/events")
async def list_events(
    user: CurrentUserDep,
    session: SessionDep,
    kind: str | None = None,
    state: str = "new",
    limit: int = 100,
) -> dict[str, Any]:
    query = select(MarketEvent).where(MarketEvent.org_id == user.org_id, MarketEvent.state == state)
    if kind:
        query = query.where(MarketEvent.kind == kind)
    rows = (
        await session.scalars(
            query.order_by(
                MarketEvent.observed_at.desc().nulls_last(), MarketEvent.created_at.desc()
            ).limit(min(max(limit, 1), 200))
        )
    ).all()
    ctx = OrgContext(org_id=user.org_id)
    words = await research.profile_words(session, ctx)
    done = await research.outcomes(session, user.org_id)
    events = []
    for r in rows:
        rel = research.relevance_of(r, words)
        events.append(
            {
                **_row(r),
                "relevance": rel.score,
                "matched": list(rel.matched),
                "research": done.get(str(r.id)),
            }
        )
    # Best fit for the profile first, then newest: the order of rows is already newest first.
    events.sort(key=lambda e: -e["relevance"])
    return {"events": events, "has_profile": bool(words)}


async def _mine(session: Any, user: Any, event_id: uuid.UUID) -> MarketEvent:
    row: MarketEvent | None = await session.get(MarketEvent, event_id)
    if row is None or row.org_id != user.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such item.")
    return row


@router.post("/market/events/{event_id}/dismiss")
async def dismiss(event_id: uuid.UUID, user: CurrentUserDep, session: SessionDep) -> dict[str, Any]:
    row = await _mine(session, user, event_id)
    row.state = "dismissed"
    await session.commit()
    return _row(row)


@router.post("/market/events/{event_id}/watch")
async def watch(
    event_id: uuid.UUID,
    user: CurrentUserDep,
    session: SessionDep,
    domain: Annotated[str, Body(embed=True)],
) -> dict[str, Any]:
    """Watch this company, using the domain the owner typed. Feeds the signals and job flow."""
    row = await _mine(session, user, event_id)
    cleaned = domain.strip().lower().removeprefix("https://").removeprefix("http://")
    cleaned = cleaned.removeprefix("www.").split("/")[0]
    if "." not in cleaned or " " in cleaned:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "Give the company's website, like acme.com."
        )
    try:
        entry, _ = await watchlist.add(
            session, OrgContext(org_id=user.org_id), domain=cleaned, label=row.company_name
        )
    except WatchRefused as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    row.company_domain = entry.domain
    row.state = "watched"
    await session.commit()
    return _row(row)


@router.post("/market/events/{event_id}/research")
async def research_now(
    event_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    """Find this company's own site and job board and watch the board (ADR-126)."""
    row = await _mine(session, user, event_id)
    job = await queue.enqueue(
        session,
        org_id=user.org_id,
        kind=JobKind.RESEARCH_MARKET_COMPANY,
        payload={"event_id": str(row.id)},
        dedupe_key=f"market-research:{row.id}",
        priority=160,
    )
    await session.commit()
    return {"queued": job is not None}
