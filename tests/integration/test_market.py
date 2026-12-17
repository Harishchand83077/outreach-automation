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
