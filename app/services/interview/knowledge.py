"""Storing and retrieving interview knowledge (ADR-105).

Retrieval is Postgres full text plus the written weights in `domain.knowledge.rank_hits`: free,
deterministic, explainable, and no new dependency or paid resource. Vector search is the later
upgrade if measured recall needs it; the interface (`search`) would not change.
"""

# ruff: noqa: E501 -- SQL text is kept whole.

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, delete, func, or_, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Interview, Interviewer, KnowledgePassage
from app.db.repo import OrgContext
from app.domain.interview import capture_checklist
from app.domain.knowledge import (
    Hit,
    PassageIn,
    check,
    content_hash,
    or_query,
    rank_hits,
)


@dataclass
class AddResult:
    added: int = 0
    duplicates: int = 0
    refused: list[dict[str, str]] | None = None

    def __post_init__(self) -> None:
        if self.refused is None:
            self.refused = []


async def add(session: AsyncSession, ctx: OrgContext, items: list[PassageIn]) -> AddResult:
    """Store every acceptable passage; report each refusal with its reason. Idempotent."""
    out = AddResult()
    for item in items:
        clean, why = check(item)
        if clean is None:
            assert out.refused is not None
            out.refused.append({"text": item.text[:80], "reason": why or "refused"})
            continue
        stmt = (
            pg_insert(KnowledgePassage)
            .values(
                org_id=ctx.org_id,
                kind=clean.kind,
                role_family=clean.role_family,
                company_domain=clean.company_domain,
                round_type=clean.round_type,
                competency=clean.competency,
                text=clean.text,
                source_url=clean.source_url,
                source_name=clean.source_name,
                content_hash=content_hash(clean.text, clean.company_domain, clean.role_family),
            )
            .on_conflict_do_nothing(index_elements=["org_id", "content_hash"])
            .returning(KnowledgePassage.id)
        )
        if (await session.execute(stmt)).first() is None:
            out.duplicates += 1
        else:
            out.added += 1
    return out


def _hit(row: KnowledgePassage, relevance: float = 0.0) -> Hit:
    return Hit(
        id=str(row.id),
        kind=row.kind,
        text=row.text,
        source_url=row.source_url,
        company_domain=row.company_domain,
        role_family=row.role_family,
        round_type=row.round_type,
        competency=row.competency,
        relevance=relevance,
    )


async def search(
    session: AsyncSession,
    ctx: OrgContext,
    *,
    role_family: str,
    company_domain: str | None,
    round_type: str | None,
    query: str = "",
    competencies: tuple[str, ...] = (),
    limit: int = 24,
) -> list[Hit]:
    """The passages that fit this interview, best first.

    Candidates are this company's passages plus the role family's generic ones (those with no
    company); other companies' loops are never offered. A text query only adds relevance: with
    none, scope alone decides.
    """
    generic = and_(
        KnowledgePassage.role_family == role_family, KnowledgePassage.company_domain.is_(None)
    )
    fits = (
        or_(generic, KnowledgePassage.company_domain == company_domain)
        if company_domain
        else generic
    )
    where = and_(KnowledgePassage.org_id == ctx.org_id, fits)
    q = or_query(query)
    rows = (await session.scalars(select(KnowledgePassage).where(where).limit(400))).all()
    relevance: dict[str, float] = {}
    if q and rows:
        ranked = await session.execute(
            text(
                "SELECT id::text, ts_rank_cd(to_tsvector('english', text), to_tsquery('english', :q)) "
                "FROM app.interview_knowledge WHERE org_id = :org AND id = ANY(:ids)"
            ),
            {"q": q, "org": ctx.org_id, "ids": [r.id for r in rows]},
        )
        relevance = {i: float(r) for i, r in ranked.all()}
    hits = [_hit(r, relevance.get(str(r.id), 0.0)) for r in rows]
    return rank_hits(
        hits,
        company_domain=company_domain,
        role_family=role_family,
        round_type=round_type,
        competencies=competencies,
    )[:limit]


async def coverage(session: AsyncSession, ctx: OrgContext) -> dict[str, Any]:
    """What the base holds, so the owner can see where it is thin."""
    rows = (
        await session.execute(
            select(
                KnowledgePassage.role_family,
                KnowledgePassage.kind,
                func.count(),
                func.count(func.distinct(KnowledgePassage.company_domain)),
            )
            .where(KnowledgePassage.org_id == ctx.org_id)
            .group_by(KnowledgePassage.role_family, KnowledgePassage.kind)
        )
    ).all()
    by_role: dict[str, dict[str, int]] = {}
    for family, kind, n, _companies in rows:
        by_role.setdefault(family, {})[kind] = int(n)
    companies = (
        await session.execute(
            select(KnowledgePassage.company_domain, func.count())
            .where(
                KnowledgePassage.org_id == ctx.org_id, KnowledgePassage.company_domain.isnot(None)
            )
            .group_by(KnowledgePassage.company_domain)
            .order_by(func.count().desc())
            .limit(50)
        )
    ).all()
    return {
        "total": sum(sum(v.values()) for v in by_role.values()),
        "by_role": by_role,
        "companies": [{"domain": d, "passages": int(n)} for d, n in companies],
    }


async def remove(session: AsyncSession, ctx: OrgContext, passage_id: Any) -> bool:
    res = await session.execute(
        delete(KnowledgePassage).where(
            KnowledgePassage.org_id == ctx.org_id, KnowledgePassage.id == passage_id
        )
    )
    return (res.rowcount or 0) > 0  # type: ignore[attr-defined]


async def remove_company(session: AsyncSession, ctx: OrgContext, domain: str) -> int:
    """Delete every passage saved for one company. Role-general passages are never touched."""
    res = await session.execute(
        delete(KnowledgePassage).where(
            KnowledgePassage.org_id == ctx.org_id, KnowledgePassage.company_domain == domain
        )
    )
    return int(res.rowcount or 0)  # type: ignore[attr-defined]


async def checklist_for(
    session: AsyncSession, ctx: OrgContext, iv: Interview
) -> list[dict[str, Any]]:
    """Pages worth reading before this interview, given what is already stored. Fetches nothing.

    Shared by the dashboard route and the read-only MCP tool so the two cannot disagree.
    """
    people = (
        await session.scalars(
            select(Interviewer.name).where(
                Interviewer.interview_id == iv.id,
                Interviewer.org_id == ctx.org_id,
                Interviewer.deleted_at.is_(None),
            )
        )
    ).all()
    mine = await search(
        session, ctx, role_family=iv.role_family, company_domain=iv.company_domain, round_type=None
    )
    held: dict[str, int] = {}
    for h in mine:
        if iv.company_domain and h.company_domain == iv.company_domain:
            held[h.kind] = held.get(h.kind, 0) + 1
    return capture_checklist(
        company=iv.company_name,
        domain=iv.company_domain,
        role_title=iv.role_title,
        interviewers=list(people),
        held=held,
    )
