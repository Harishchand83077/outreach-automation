"""From a market headline to scored job postings, without a press (ADR-126).

The chain, each step cheap before the next:

1. **Shortlist by the owner's profile.** `domain.profile_match` compares the headline with the
   owner's *confirmed* facts; only a match is researched, and only a few per feed read.
2. **Find the company's own site** from the story's links, and accept it only if its homepage
   actually names the company (a wrong domain would watch a stranger's job board).
3. **Read the site and its careers page** for links to a Greenhouse, Lever or Ashby board.
4. **Watch the board.** The existing daily poll then stores its postings and the existing scorer
   puts the ones that fit on Matches, exactly like a posting added by hand.

Public company pages only, through the same polite, SSRF-safe, robots-respecting `Fetcher` the
research engine uses. LinkedIn is never fetched by the server (hard rule 4). No provider credit is
spent; looking up a person stays a press (ADR-041).
"""

from __future__ import annotations

import uuid
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import queue
from app.db.models import Event, MarketEvent
from app.db.queue import JobKind
from app.db.repo import OrgContext
from app.db.state import record_event
from app.domain import discovery, profile_match
from app.services.candidate import profile as candidate_profile
from app.services.research.fetcher import Fetcher
from app.services.signals import watchlist
from app.services.signals.watchlist import WatchRefused

EVENT_TYPE = "market_researched"
#: At most this many items are researched per feed read, so a busy day cannot become a crawl.
PER_READ = 5
MAX_BOARDS = 2
RESEARCHED_KINDS = ("funding", "hiring")


async def profile_words(session: AsyncSession, ctx: OrgContext) -> list[str]:
    facts = await candidate_profile.confirmed_facts(session, ctx)
    return profile_match.keywords([f.text for f in facts])


def relevance_of(row: MarketEvent, words: list[str]) -> profile_match.Relevance:
    return profile_match.relevance(f"{row.company_name} {row.title} {row.summary or ''}", words)


async def enqueue_shortlisted(
    session: AsyncSession, org_id: uuid.UUID, rows: list[MarketEvent]
) -> int:
    """Queue research for the new items that match the profile. Returns how many were queued."""
    words = await profile_words(session, OrgContext(org_id=org_id))
    if not words:
        return 0
    queued = 0
    for row in rows:
        if queued >= PER_READ:
            break
        if row.kind not in RESEARCHED_KINDS or not relevance_of(row, words).shortlisted:
            continue
        job = await queue.enqueue(
            session,
            org_id=org_id,
            kind=JobKind.RESEARCH_MARKET_COMPANY,
            payload={"event_id": str(row.id)},
            dedupe_key=f"market-research:{row.id}",
            priority=160,
        )
        queued += 1 if job is not None else 0
    return queued


def _names_company(html: str, name: str) -> bool:
    text = html.lower()
    words = [w for w in discovery._tokens(name)]
    return bool(words) and all(w in text for w in words)


async def _fetch(fetcher: Fetcher, url: str) -> str:
    result = await fetcher.fetch(url)
    return result.html if result.ok else ""


async def run(
    session: AsyncSession,
    org_id: uuid.UUID,
    event_id: uuid.UUID,
    *,
    fetcher: Fetcher | None = None,
) -> dict[str, Any]:
    """Research one market item. Records what happened and never raises for a quiet site."""
    row = await session.get(MarketEvent, event_id)
    if row is None or row.org_id != org_id:
        return {"outcome": "gone"}
    ctx = OrgContext(org_id=org_id)

    owned = fetcher is None
    client = httpx.AsyncClient(timeout=10.0) if owned else None
    fetch = fetcher or Fetcher(client=client)  # type: ignore[arg-type]
    try:
        domain = row.company_domain
        if not domain:
            story = await _fetch(fetch, row.url)
            for candidate in discovery.candidate_domains(story, row.company_name, row.url):
                home = await _fetch(fetch, f"https://{candidate}/")
                if home and _names_company(home, row.company_name):
                    domain = candidate
                    break
        if not domain:
            return await _record(session, row, "no_site", None, [])

        home_html = await _fetch(fetch, f"https://{domain}/")
        boards = discovery.find_boards(home_html, f"https://{domain}/")
        if not boards:
            for link in discovery.careers_links(home_html, f"https://{domain}/"):
                page = await _fetch(fetch, link)
                boards = discovery.find_boards(page, link)
                if boards:
                    break
        watched: list[str] = []
        for source, slug in boards[:MAX_BOARDS]:
            try:
                await watchlist.add(
                    session,
                    ctx,
                    domain=domain,
                    label=row.company_name,
                    ats_source=source,
                    ats_slug=slug,
                )
                watched.append(f"{source}:{slug}")
            except WatchRefused:
                continue
        row.company_domain = domain
        if watched:
            row.state = "watched"
        return await _record(
            session, row, "watching_board" if watched else "site_only", domain, watched
        )
    finally:
        if owned and client is not None:
            await client.aclose()


async def _record(
    session: AsyncSession, row: MarketEvent, outcome: str, domain: str | None, boards: list[str]
) -> dict[str, Any]:
    data = {"event_id": str(row.id), "outcome": outcome, "domain": domain, "boards": boards}
    await record_event(session, org_id=row.org_id, type=EVENT_TYPE, actor="system", data=data)
    return data


async def outcomes(session: AsyncSession, org_id: uuid.UUID) -> dict[str, dict[str, Any]]:
    """The latest research result per market item, for the screen."""
    rows = await session.scalars(
        select(Event)
        .where(Event.org_id == org_id, Event.type == EVENT_TYPE)
        .order_by(Event.at.desc())
        .limit(500)
    )
    out: dict[str, dict[str, Any]] = {}
    for event in rows:
        key = str((event.data or {}).get("event_id") or "")
        if key and key not in out:
            out[key] = dict(event.data)
    return out
