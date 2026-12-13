"""Load the rows, call the pure ranker, build the two messages (ADR-114). Read only."""

from __future__ import annotations

# ruff: noqa: E501 -- user-facing sentences are kept whole.
import json
import logging
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Campaign, Connection, Lead, ProfileFact
from app.db.repo import OrgContext
from app.domain import warmpath
from app.services.referrals.parsing import normalise_company
from app.services.research.net import company_domain

logger = logging.getLogger(__name__)

PORTFOLIO_DIR = Path(__file__).resolve().parents[3] / "data" / "investor_portfolios"
MAX_ROUTES = 5


def load_portfolios(directory: Path = PORTFOLIO_DIR) -> list[warmpath.Portfolio]:
    """Owner-curated files. One without a cited `source_url` is skipped, never guessed at."""
    out: list[warmpath.Portfolio] = []
    if not directory.is_dir():
        return out
    for path in sorted(directory.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            investor = str(data["investor"]).strip()
            source = str(data["source_url"]).strip()
            companies = tuple(str(c).strip().lower() for c in data["companies"] if str(c).strip())
        except (OSError, ValueError, KeyError, TypeError):
            logger.warning("skipping a malformed portfolio file", extra={"file": path.name})
            continue
        norm = normalise_company(investor)
        if not norm or not source.lower().startswith(("http://", "https://")):
            continue
        out.append(warmpath.Portfolio(investor, norm, source, companies))
    return out


def _person(row: Connection) -> warmpath.Person:
    return warmpath.Person(
        id=str(row.id),
        name=row.full_name,
        company_norm=row.company_norm or "",
        company=row.company or "",
        position=row.position or "",
        profile_url=row.profile_url or "",
        strength=row.strength,
        tags=tuple(row.tags or ()),
    )


async def for_lead(
    session: AsyncSession,
    ctx: OrgContext,
    lead_id: uuid.UUID,
    *,
    sender_name: str = "",
    portfolios: list[warmpath.Portfolio] | None = None,
) -> dict[str, Any] | None:
    lead = await session.scalar(select(Lead).where(Lead.id == lead_id, Lead.org_id == ctx.org_id))
    if lead is None:
        return None
    company = lead.company_name or ""
    domain = company_domain(lead.company_url) if lead.company_url else (lead.domain or "")
    label = company or (domain.split(".")[0] if domain else "")
    target_norm = normalise_company(label) or ""

    people = [
        _person(r)
        for r in (
            await session.scalars(
                select(Connection).where(
                    Connection.org_id == ctx.org_id, Connection.company_norm.is_not(None)
                )
            )
        ).all()
    ]
    facts = (
        await session.scalars(
            select(ProfileFact).where(
                ProfileFact.org_id == ctx.org_id, ProfileFact.confirmed_at.is_not(None)
            )
        )
    ).all()
    schools = tuple(f.statement for f in facts if f.kind == "education")

    one_liner = ""
    campaign = await session.get(Campaign, lead.campaign_id)
    sender = sender_name
    if campaign is not None and campaign.kind == "outreach":
        persona = campaign.persona or {}
        sender = sender or str(persona.get("sender_name") or "")
        points = persona.get("proof_points") or []
        if points and isinstance(points[0], dict):
            one_liner = str(points[0].get("text") or "")
    elif facts:
        one_liner = facts[0].statement

    routes = warmpath.find_routes(
        target_norm=target_norm,
        target_domain=domain,
        people=people,
        portfolios=load_portfolios() if portfolios is None else portfolios,
        schools=schools,
    )[:MAX_ROUTES]
    target_name = lead.full_name or ""
    blurb = warmpath.build_blurb(
        target_name=target_name,
        target_company=company or domain,
        sender_name=sender,
        one_liner=one_liner,
    )
    return {
        "lead_id": str(lead.id),
        "company": company or domain,
        "routes": [
            {
                "kind": r.kind,
                "score": r.score,
                "why": r.why,
                "via": r.via,
                "source_url": r.source_url,
                "notes": r.notes,
                "person": {
                    "name": r.person.name,
                    "position": r.person.position,
                    "company": r.person.company,
                    "profile_url": r.person.profile_url or None,
                },
                "ask": warmpath.build_ask(
                    route=r,
                    target_name=target_name,
                    target_company=company or domain,
                    sender_name=sender,
                    one_liner=one_liner,
                ),
            }
            for r in routes
        ],
        "forwardable_blurb": blurb if routes else None,
        "fallback": "cold email" if not routes else None,
        "note": (
            "Routes come from your own LinkedIn export and portfolio pages you cited. Nothing is "
            "sent: both messages are text for you to send yourself. Shared GitHub projects and "
            "alumni of the person you are writing to are not found, because we hold no data on them."
        ),
    }
