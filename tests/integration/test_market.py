"""The market feed end to end, with fake feeds and no network (ADR-123)."""

# ruff: noqa: F811, E501 -- shared fixtures are imported and used as test parameters.
from __future__ import annotations

import httpx
import pytest
from sqlalchemy import select

from app.db.models import JobPost, MarketEvent, WatchlistEntry
from app.services.market import poll

from .test_api_settings import api, keypair, member, owner  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Kara raises $8.2M to cool AI chips</title><link>https://x.example.com/1</link><guid>g1</guid></item>
<item><title>Vanta lays off 16% of staff</title><link>https://x.example.com/4</link></item>
</channel></rss>"""
SEARCH = b'{"hits":[{"title":"Ask HN: Who is hiring? (December 2026)","objectID":"42"}]}'
THREAD = b'{"children":[{"id":7,"text":"Acme | Backend Engineer | Bengaluru | REMOTE<p>Python, Postgres"},{"id":8,"text":"Globex | SRE | Berlin"}]}'


def _transport():
    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "search_by_date" in url:
            return httpx.Response(200, content=SEARCH)
        if "/items/42" in url:
            return httpx.Response(200, content=THREAD)
        if "inc42" in url:
            return httpx.Response(200, content=RSS)
        return httpx.Response(500)

    return httpx.MockTransport(handle)


async def test_a_poll_stores_events_once_and_only_indian_hiring_becomes_postings(db, org):
    async with httpx.AsyncClient(transport=_transport()) as client:
        first = await poll.run(db, org.id, client=client)
        second = await poll.run(db, org.id, client=client)
    await db.commit()

    assert first["funding"] == 1 and first["layoff"] == 1 and first["hiring"] == 2
    assert first["feeds_failed"] == 3  # the other three feeds answered 500 and were skipped
    assert second["funding"] == 0 and second["hiring"] == 0
    posts = list(await db.scalars(select(JobPost).where(JobPost.org_id == org.id)))
    assert [p.title.split("|")[0].strip() for p in posts] == ["Acme"]


async def test_watching_a_funded_company_adds_it_to_the_watchlist(api, owner, db, org):
    db.add(
        MarketEvent(
            org_id=org.id,
            kind="funding",
            source="inc42",
            external_id="g9",
            company_name="Kara",
            title="Kara raises $8.2M",
            url="https://x.example.com/9",
        )
    )
    await db.commit()
    listing = api.get("/api/v1/market/events", headers=owner).json()["events"]
    assert [e["company_name"] for e in listing] == ["Kara"]

    bad = api.post(
        f"/api/v1/market/events/{listing[0]['id']}/watch",
        json={"domain": "nonsense"},
        headers=owner,
    )
    ok = api.post(
        f"/api/v1/market/events/{listing[0]['id']}/watch",
        json={"domain": "https://www.kara.example.com/about"},
        headers=owner,
    )

    assert bad.status_code == 422
    assert ok.json()["state"] == "watched" and ok.json()["company_domain"] == "example.com"
    entry = await db.scalar(select(WatchlistEntry).where(WatchlistEntry.org_id == org.id))
    assert entry is not None and entry.domain == "example.com"
    assert api.get("/api/v1/market/events", headers=owner).json()["events"] == []


# --- ADR-126: shortlist by profile, find the site and board, watch it -----------------------

from datetime import UTC, datetime  # noqa: E402

from app.db.models import Job, ProfileFact, WatchedBoard  # noqa: E402
from app.services.market import research  # noqa: E402
from app.services.research.fetcher import FetchResult  # noqa: E402

STORY = '<a href="https://inc42.com/x">more</a><a href="https://www.karachips.in/">Kara Chips</a>'
HOME = '<title>Kara Chips - cool AI chips</title><a href="/careers">Careers</a>'
CAREERS = '<a href="https://boards.greenhouse.io/karachips">Open roles</a>'


class FakeFetcher:
    def __init__(self, pages: dict[str, str]) -> None:
        self.pages, self.asked = pages, []

    async def fetch(self, url: str) -> FetchResult:
        self.asked.append(url)
        html = self.pages.get(url)
        if html is None:
            return FetchResult(url=url, error="not found")
        return FetchResult(url=url, status=200, html=html)


async def _funding(db, org, name="Kara Chips", title="Kara Chips raises $8.2M for AI chips"):
    row = MarketEvent(
        org_id=org.id,
        kind="funding",
        source="inc42",
        external_id=title,
        company_name=name,
        title=title,
        url="https://inc42.com/story",
        observed_at=datetime.now(tz=UTC),
    )
    db.add(row)
    await db.flush()
    return row


async def test_a_matching_item_leads_to_a_watched_job_board(db, org):
    row = await _funding(db, org)
    fetcher = FakeFetcher(
        {
            "https://inc42.com/story": STORY,
            "https://karachips.in/": HOME,
            "https://karachips.in/careers": CAREERS,
        }
    )

    result = await research.run(db, org.id, row.id, fetcher=fetcher)
    await db.commit()

    assert result["outcome"] == "watching_board" and result["domain"] == "karachips.in"
    board = await db.scalar(
        select(WatchedBoard).where(WatchedBoard.org_id == org.id, WatchedBoard.slug == "karachips")
    )
    assert board is not None and board.source == "greenhouse"
    assert (await db.get(MarketEvent, row.id)).company_domain == "karachips.in"
    assert (await research.outcomes(db, org.id))[str(row.id)]["outcome"] == "watching_board"


async def test_a_site_that_does_not_name_the_company_is_not_trusted(db, org):
    row = await _funding(db, org, title="Kara Chips raises $9M")
    fetcher = FakeFetcher(
        {"https://inc42.com/story": STORY, "https://karachips.in/": "<title>A bakery</title>"}
    )

    result = await research.run(db, org.id, row.id, fetcher=fetcher)

    assert result["outcome"] == "no_site"
    assert await db.scalar(select(WatchedBoard).where(WatchedBoard.org_id == org.id)) is None


async def test_only_items_matching_the_profile_are_queued(db, org):
    db.add(
        ProfileFact(
            org_id=org.id,
            fact_id="pp1",
            kind="skill",
            statement="Built AI chips firmware in C",
            confirmed_at=datetime.now(tz=UTC),
        )
    )
    match = await _funding(db, org, title="Kara Chips raises $8M for AI chips firmware")
    other = await _funding(db, org, name="Bakery Co", title="Bakery Co raises $1M for bread")

    queued = await research.enqueue_shortlisted(db, org.id, [match, other])
    await db.commit()

    assert queued == 1
    jobs = list(
        await db.scalars(
            select(Job).where(Job.org_id == org.id, Job.kind == "research_market_company")
        )
    )
    assert [j.payload["event_id"] for j in jobs] == [str(match.id)]


async def test_without_profile_facts_nothing_is_researched(db, org):
    row = await _funding(db, org)

    assert await research.enqueue_shortlisted(db, org.id, [row]) == 0


async def test_saved_people_are_ranked_by_the_owners_profile(api, owner, db, org):
    from app.db.models import SavedPerson

    db.add(
        ProfileFact(
            org_id=org.id,
            fact_id="pp1",
            kind="skill",
            statement="Built payments systems in Python",
            confirmed_at=datetime.now(tz=UTC),
        )
    )
    for name, headline in (("Bea", "Baker at a bakery"), ("Ravi", "Head of payments engineering")):
        db.add(
            SavedPerson(
                org_id=org.id,
                full_name=name,
                headline=headline,
                profile_url=f"https://example.com/{name}",
                state="to_look_up",
            )
        )
    await db.commit()

    body = api.get("/api/v1/people?state=to_look_up", headers=owner).json()

    assert [p["full_name"] for p in body["people"]] == ["Ravi", "Bea"]
    assert body["people"][0]["relevance"] > 0 and body["has_profile"] is True
