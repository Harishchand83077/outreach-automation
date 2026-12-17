"""What a role pays, from the postings the workspace has saved and what the owner pastes (ADR-122).

Read-only and stateless: nothing is stored, no model is called, no network is touched. The market
evidence is the stated pay ranges in saved job postings for the same kind of role, plus benchmarks
the owner passes in with their source. Hunt mode fills the postings, so this gets better as it runs.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body
from sqlalchemy import select

from app.api.deps import CurrentUserDep, SessionDep
from app.db.models import JobPost
from app.domain import compensation as comp

router = APIRouter(tags=["compensation"])

MAX_POSTS_READ = 400


@router.post("/compensation/estimate")
async def estimate(
    user: CurrentUserDep,
    session: SessionDep,
    role_title: Annotated[str, Body(embed=True)],
    years: Annotated[float | None, Body(embed=True)] = None,
    city: Annotated[str | None, Body(embed=True)] = None,
    currency: Annotated[str, Body(embed=True)] = "INR",
    offer: Annotated[float | None, Body(embed=True)] = None,
    company_stage: Annotated[str | None, Body(embed=True)] = None,
    funding_note: Annotated[str | None, Body(embed=True)] = None,
    benchmarks: Annotated[list[dict[str, Any]] | None, Body(embed=True)] = None,
) -> dict[str, Any]:
    wanted = comp.level_for_years(years) or comp.level_of(role_title)
    evidence: list[comp.Evidence] = []

    rows = (
        await session.execute(
            select(JobPost.title, JobPost.body_text, JobPost.apply_url, JobPost.location)
            .where(JobPost.org_id == user.org_id, JobPost.body_text.is_not(None))
            .order_by(JobPost.fetched_at.desc())
            .limit(MAX_POSTS_READ)
        )
    ).all()
    for title, body, url, location in rows:
        if not comp.same_role(role_title, title) or comp.level_of(title) != wanted:
            continue
        if city and location and city.lower() not in location.lower():
            continue
        for low, high, cur in comp.extract_ranges(body or ""):
            evidence.append(comp.Evidence(url, low, high, cur, "posting", title))

    for item in benchmarks or []:
        try:
            low, high = float(item["low"]), float(item["high"])
            source = str(item["source"]).strip()
        except (KeyError, TypeError, ValueError):
            continue
        if source and 0 < low <= high:
            evidence.append(
                comp.Evidence(
                    source[:500],
                    low,
                    high,
                    str(item.get("currency") or currency).upper(),
                    "benchmark",
                    str(item.get("note") or "")[:200],
                )
            )

    notes = [
        f"Level read as {wanted}"
        + (f" from {years:g} years" if years is not None else " from the title"),
    ]
    if city:
        notes.append(f"City: {city}. Postings that name another location were left out.")
    if company_stage:
        notes.append(
            f"Company stage: {company_stage}. Earlier stages usually pay less cash and more "
            "equity; weigh equity separately."
        )
    if funding_note:
        notes.append(f"Funding: {funding_note[:200]}")

    result = comp.assess(
        evidence=evidence, currency=currency.upper(), offer=offer, notes=tuple(notes)
    )
    return {
        "currency": result.currency,
        "count": result.count,
        "floor": result.floor,
        "mid": result.mid,
        "stretch": result.stretch,
        "offer_position": result.offer_position,
        "confidence": result.confidence,
        "notes": list(result.notes),
        "missing": list(result.missing),
        "left_out": result.left_out,
        "evidence": [
            {"source": e.source, "low": e.low, "high": e.high, "kind": e.kind, "note": e.note}
            for e in result.evidence[:50]
        ],
        "how": "Every number is a range written in a saved posting or a benchmark you pasted. "
        "Nothing is estimated and no currency is converted.",
    }
