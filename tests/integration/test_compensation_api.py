"""`POST /compensation/estimate` reads saved postings and pasted benchmarks (ADR-122)."""

# ruff: noqa: F811 -- the shared api/owner fixtures are imported and used as test parameters.
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.db.models import JobPost

from .test_api_settings import api, keypair, member, owner  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _post(db, org, n, body, title="Backend Engineer"):
    now = datetime.now(tz=UTC)
    db.add(
        JobPost(
            org_id=org.id,
            source="pasted",
            external_id=f"c{n}",
            title=title,
            apply_url=f"https://x.example.com/{n}",
            body_text=body,
            first_seen_at=now,
            fetched_at=now,
            created_at=now,
        )
    )


async def test_saved_postings_become_the_evidence(api, owner, db, org):
    for n, rng in enumerate(["12-18 LPA", "14-20 LPA", "16-24 LPA", "18-26 LPA"]):
        await _post(db, org, n, f"Great role. CTC {rng}.")
    await _post(db, org, 9, "CTC 40-60 LPA", title="Senior Backend Engineer")
    await db.commit()

    body = api.post(
        "/api/v1/compensation/estimate",
        json={"role_title": "Backend Engineer", "years": 3, "offer": 1_000_000},
        headers=owner,
    ).json()

    assert body["count"] == 4  # the senior posting is a different level
    assert body["floor"] == 1_500_000
    assert body["offer_position"] == "below"
    assert "Nothing is estimated" in body["how"]


async def test_no_evidence_says_what_to_paste_instead_of_guessing(api, owner):
    body = api.post(
        "/api/v1/compensation/estimate", json={"role_title": "Data Scientist"}, headers=owner
    ).json()

    assert body["floor"] is None
    assert "paste at least 3" in body["missing"][0]


async def test_pasted_benchmarks_count_only_with_a_source(api, owner):
    good = [
        {"source": "https://example.com/a", "low": 1_000_000, "high": 1_600_000},
        {"source": "https://example.com/b", "low": 1_200_000, "high": 1_800_000},
        {"source": "https://example.com/c", "low": 1_400_000, "high": 2_000_000},
        {"source": "", "low": 5_000_000, "high": 6_000_000},
    ]

    body = api.post(
        "/api/v1/compensation/estimate",
        json={"role_title": "Data Scientist", "benchmarks": good},
        headers=owner,
    ).json()

    assert body["count"] == 3 and body["floor"] == 1_200_000
