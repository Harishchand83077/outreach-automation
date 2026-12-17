"""Reading the public funding and hiring feeds into `market_events` (ADR-123).

The feed list is a constant in this file, not a setting and not user input, so the worker can only
ever fetch these addresses (no server-side request forgery from a stored URL). All are public,
no-key feeds meant to be read by software. A hiring post from India also becomes a job posting,
so the existing scorer and the Matches screen take it from there.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import queue
from app.db.models import Job, JobPost, MarketEvent, Org
from app.db.queue import JobKind
from app.db.repo import OrgContext
from app.domain import market
from app.services.autopilot import scoring as autopilot_scoring
from app.services.market import research

FEEDS: tuple[tuple[str, str], ...] = (
    ("inc42", "https://inc42.com/feed/"),
    ("yourstory", "https://yourstory.com/feed"),
    (
        "et-startups",
        "https://economictimes.indiatimes.com/small-biz/startups/rssfeeds/11993034.cms",
    ),
    ("techcrunch", "https://techcrunch.com/category/startups/feed/"),
)
HN_SEARCH = (
    "https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring&hitsPerPage=3"
)
HN_ITEM = "https://hn.algolia.com/api/v1/items/{id}"
UA = {"User-Agent": "outreach-market-reader"}
MAX_HN_BYTES = 8 * 1024 * 1024
EVERY = timedelta(hours=23)


async def enqueue_due(session: AsyncSession, *, now: datetime | None = None) -> int:
    """Queue one daily poll per workspace that has not had one in the last 23 hours."""
    moment = now or datetime.now(tz=UTC)
    queued = 0
    for org_id in (await session.scalars(select(Org.id))).all():
        recent = await session.scalar(
            select(Job.id).where(
                Job.org_id == org_id,
                Job.kind == JobKind.POLL_MARKET,
                Job.created_at > moment - EVERY,
            )
        )
        if recent is not None:
            continue
        job = await queue.enqueue(
            session,
            org_id=org_id,
            kind=JobKind.POLL_MARKET,
            payload={},
            dedupe_key="market",
            priority=150,
        )
        queued += 1 if job is not None else 0
    return queued


async def _get(client: httpx.AsyncClient, url: str, limit: int) -> bytes | None:
    try:
        response = await client.get(url, headers=UA, follow_redirects=True)
    except httpx.HTTPError:
        return None
    if response.status_code != 200 or len(response.content) > limit:
        return None
    return response.content


async def _store(
    session: AsyncSession, org_id: uuid.UUID, source: str, items: list[market.MarketItem]
) -> list[MarketEvent]:
    created: list[MarketEvent] = []
    for item in items:
        known = await session.scalar(
            select(MarketEvent.id).where(
                MarketEvent.org_id == org_id,
                MarketEvent.source == source,
                MarketEvent.external_id == item.external_id,
            )
        )
        if known is not None:
            continue
        row = MarketEvent(
            org_id=org_id,
            kind=item.kind,
            source=source,
            external_id=item.external_id,
            company_name=item.company_name or "Unknown",
            title=item.title,
            url=item.url,
            amount_text=item.amount_text or None,
            summary=item.summary or None,
            observed_at=item.observed_at,
        )
        session.add(row)
        created.append(row)
    await session.flush()
    return created


async def _hiring_to_postings(
    session: AsyncSession, org_id: uuid.UUID, items: list[market.MarketItem]
) -> None:
    """India-relevant hiring comments become job postings for the scorer. Nothing else does."""
    now = datetime.now(tz=UTC)
    fresh: list[JobPost] = []
    for item in items:
        if not market.is_india_relevant(item.summary):
            continue
        key = hashlib.sha256(item.url.encode()).hexdigest()[:64]
        known = await session.scalar(
            select(JobPost.id).where(
                JobPost.org_id == org_id, JobPost.source == "pasted", JobPost.external_id == key
            )
        )
        if known is not None:
            continue
        post = JobPost(
            org_id=org_id,
            source="pasted",
            external_id=key,
            title=item.title[:500],
            body_text=item.summary,
            apply_url=item.url,
            first_seen_at=now,
            fetched_at=now,
            created_at=now,
        )
        session.add(post)
        fresh.append(post)
    await session.flush()
    if fresh:
        await autopilot_scoring.enqueue_scores(session, OrgContext(org_id=org_id), fresh)


async def run(
    session: AsyncSession, org_id: uuid.UUID, *, client: httpx.AsyncClient | None = None
) -> dict[str, Any]:
    """Read every feed once. A feed that is down is skipped, never an error for the others."""
    own = client is None
    http = client or httpx.AsyncClient(timeout=15.0)
    totals: dict[str, Any] = {
        "funding": 0,
        "layoff": 0,
        "hiring": 0,
        "feeds_failed": 0,
        "research": 0,
    }
    try:
        for source, url in FEEDS:
            data = await _get(http, url, market.MAX_FEED_BYTES)
            if data is None:
                totals["feeds_failed"] += 1
                continue
            stored = await _store(session, org_id, source, market.parse_feed(data))
            for row in stored:
                totals[row.kind] += 1
            totals["research"] += await research.enqueue_shortlisted(session, org_id, stored)
        listing = await _get(http, HN_SEARCH, MAX_HN_BYTES)
        if listing is None:
            totals["feeds_failed"] += 1
        else:
            import json

            hits = json.loads(listing).get("hits") or []
            thread = next(
                (h for h in hits if "who is hiring" in str(h.get("title", "")).lower()), None
            )
            body = (
                await _get(http, HN_ITEM.format(id=thread["objectID"]), MAX_HN_BYTES)
                if thread
                else None
            )
            if body is not None:
                items = market.parse_hn_hiring(json.loads(body))
                totals["hiring"] += len(await _store(session, org_id, "hn-hiring", items))
                await _hiring_to_postings(session, org_id, items)
    finally:
        if own:
            await http.aclose()
    return totals
