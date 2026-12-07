"""The interview context pack (ADR-102): one cited object per interview.

`compose` is pure and tested directly; `build` gathers the inputs. **Every line carries a source
or is dropped** (`verify_pack`), and what could not be cited is returned as `gaps` so the user
sees what is guesswork. No model is called here: the pack is retrieval and rules, which makes it
free, reproducible and testable, and keeps the model to the two places it earns its cost (the
interviewer card and the scorer).
"""

# ruff: noqa: E501 -- user-facing sentences and seed questions are kept whole, unbroken.

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    CompanyProfile,
    ExperienceReport,
    FitScoreRow,
    Interview,
    Interviewer,
    JobPost,
    Opportunity,
    PrepPack,
    ResumeVersion,
)
from app.db.repo import OrgContext
from app.domain.interview import (
    PackLine,
    Playbook,
    playbook_for,
    round_competencies,
    verify_pack,
)
from app.domain.knowledge import Hit
from app.services.candidate.profile import list_facts
from app.services.interview import knowledge as kb

MAX_NOTE_LINES = 6
MAX_KB_COMPANY = 8
MAX_KB_ROLE = 5
_KB_LABEL = {
    "process": "How the loop runs",
    "review": "A candidate reported",
    "company_insight": "About the company",
}


@dataclass
class PackInputs:
    facts: list[tuple[str, str]] = field(default_factory=list)  # (fact_id, statement)
    resume_version_id: str | None = None
    resume_excerpt: str | None = None
    fit_missing: list[str] = field(default_factory=list)
    job_post_id: str | None = None
    job_title: str | None = None
    company_summary: str | None = None
    company_source: str | None = None
    notes: str | None = None
    interviewer_cards: list[tuple[str, list[dict[str, Any]]]] = field(default_factory=list)
    reported: list[tuple[str, str | None]] = field(default_factory=list)  # (paraphrase, url)
    knowledge: list[Hit] = field(default_factory=list)  # ADR-105: cited passages, best first
    company_domain: str | None = None
    scheduled_at: str | None = None
    fmt: str = "unknown"


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


def count_reports(reports: list[tuple[str, str | None]]) -> list[dict[str, Any]]:
    """Group reported questions. One report is 'single report', three or more 'recurring'.

    Each report is an unverified claim from a stranger; independent URLs are what count, so the
    same link pasted twice is one report.
    """
    groups: dict[str, dict[str, Any]] = {}
    for paraphrase, url in reports:
        k = _key(paraphrase)
        if not k:
            continue
        g = groups.setdefault(k, {"text": paraphrase.strip(), "urls": set(), "n": 0})
        marker = url or f"anon:{g['n']}"
        if marker not in g["urls"]:
            g["urls"].add(marker)
            g["n"] += 1
    out = []
    for g in groups.values():
        label = "recurring" if g["n"] >= 3 else "single report" if g["n"] == 1 else "reported twice"
        out.append({"text": g["text"], "reports": g["n"], "label": label, "verified": False})
    return sorted(out, key=lambda x: -x["reports"])


def compose(
    interview: dict[str, Any], inp: PackInputs, pb: Playbook
) -> tuple[dict[str, Any], list[str]]:
    """The pack and its gaps from plain inputs. Pure."""
    gaps: list[str] = []
    lines: list[PackLine] = []

    for fid, stmt in inp.facts:
        lines.append(PackLine(stmt, f"fact:{fid}", "candidate"))
    if not inp.facts:
        gaps.append(
            "You have no confirmed facts, so the interviewer has nothing of yours to probe."
        )
    if inp.resume_version_id and inp.resume_excerpt:
        lines.append(
            PackLine(
                f"Resume version sent begins: {inp.resume_excerpt[:240]}",
                f"resume:{inp.resume_version_id}",
                "candidate",
            )
        )
    elif not inp.resume_version_id:
        gaps.append(
            "No resume version is linked, so the claim check can only use your confirmed facts."
        )
    for missing in inp.fit_missing[:6]:
        lines.append(
            PackLine(
                f"The job asks for '{missing}'; no confirmed fact covers it.",
                f"job_post:{inp.job_post_id}",
                "gaps",
            )
        )

    if inp.company_summary and inp.company_source and inp.company_source.startswith("http"):
        lines.append(PackLine(inp.company_summary, inp.company_source, "company"))
    elif inp.company_summary:
        gaps.append("A company summary exists but has no source URL, so it was left out.")
    else:
        gaps.append("No stored research on this company. Add the domain, or paste what you know.")
    if inp.job_title and inp.job_post_id:
        lines.append(
            PackLine(
                f"The posting is titled '{inp.job_title}'.",
                f"job_post:{inp.job_post_id}",
                "company",
            )
        )
    if inp.notes:
        for raw in [x.strip() for x in inp.notes.splitlines() if x.strip()][:MAX_NOTE_LINES]:
            lines.append(PackLine(raw[:300], "user:notes", "company"))

    for name, card in inp.interviewer_cards:
        for item in card:
            lines.append(
                PackLine(
                    f"{name}: {item.get('text', '')}",
                    str(item.get("source") or ""),
                    "interviewer",
                    bool(item.get("inferred")),
                )
            )
    if not inp.interviewer_cards:
        gaps.append("No interviewer was added, so the style of the interviewer is generic.")
    elif not any(card for _, card in inp.interviewer_cards):
        gaps.append("An interviewer was added but no usable text was pasted, so there is no card.")

    mine = [
        h for h in inp.knowledge if inp.company_domain and h.company_domain == inp.company_domain
    ]
    for h in [h for h in inp.knowledge if h.kind in _KB_LABEL][:MAX_KB_COMPANY]:
        lines.append(PackLine(f"{_KB_LABEL[h.kind]}: {h.text[:300]}", h.source_url, "company"))
    for h in [h for h in inp.knowledge if h.kind in ("role_expectation", "answer_pattern")][
        :MAX_KB_ROLE
    ]:
        label = "Strong answers" if h.kind == "answer_pattern" else "The role is judged on"
        lines.append(PackLine(f"{label}: {h.text[:300]}", h.source_url, "role"))
    if inp.company_domain and not mine:
        gaps.append(
            "Nothing has been captured about this company's interview loop yet. Save pages you "
            "read about it under Knowledge, and the next pack will use them."
        )

    comps = round_competencies(pb, interview["round_type"])
    for cid in comps:
        c = pb.competency(cid)
        if c:
            lines.append(
                PackLine(
                    f"{c.name}: a 3 sounds like '{c.anchors[3]}'", f"playbook:{pb.version}", "role"
                )
            )

    kept, dropped = verify_pack(lines)
    gaps.extend(dropped)

    sections: dict[str, list[dict[str, Any]]] = {
        s: [] for s in ("candidate", "company", "role", "interviewer", "gaps")
    }
    for line in kept:
        sections.setdefault(line.section or "company", []).append(asdict(line))

    reported = count_reports(inp.reported)
    if not reported:
        gaps.append(
            "No reported interview questions were found for this company and role. Paste any you have seen."
        )

    pack = {
        "candidate": sections["candidate"],
        "company": sections["company"],
        "role": {
            "family": pb.role_family,
            "round_type": interview["round_type"],
            "playbook_version": pb.version,
            "competencies": [pb.name_of(c) for c in comps],
            "lines": sections["role"],
        },
        "interviewer": sections["interviewer"],
        "fit_gaps": sections["gaps"],
        "reported": reported,
        "logistics": {"scheduled_at": inp.scheduled_at, "format": inp.fmt},
    }
    return pack, gaps


def source_urls(pack: dict[str, Any]) -> list[str]:
    urls: set[str] = set()
    for key in ("candidate", "company", "interviewer", "fit_gaps"):
        for line in pack.get(key, []):
            if str(line.get("source", "")).startswith("http"):
                urls.add(line["source"])
    return sorted(urls)


async def gather(session: AsyncSession, ctx: OrgContext, iv: Interview) -> PackInputs:
    inp = PackInputs(
        scheduled_at=iv.scheduled_at.isoformat() if iv.scheduled_at else None,
        fmt=iv.format,
        notes=iv.notes,
    )
    facts = await list_facts(session, ctx, confirmed_only=True)
    inp.facts = [(f.fact_id, f.statement) for f in facts]

    post: JobPost | None = await session.get(JobPost, iv.job_post_id) if iv.job_post_id else None
    if post is not None and post.org_id == ctx.org_id:
        inp.job_post_id, inp.job_title = str(post.id), post.title
        fit = await session.scalar(
            select(FitScoreRow).where(
                FitScoreRow.org_id == ctx.org_id, FitScoreRow.job_post_id == post.id
            )
        )
        if fit is not None:
            inp.fit_missing = list(fit.missing or [])

    if iv.opportunity_id:
        opp = await session.get(Opportunity, iv.opportunity_id)
        if opp is not None and opp.org_id == ctx.org_id and opp.resume_version_id:
            rv = await session.get(ResumeVersion, opp.resume_version_id)
            if rv is not None and rv.org_id == ctx.org_id:
                inp.resume_version_id = str(rv.id)
                inp.resume_excerpt = (getattr(rv, "rendered_text", None) or "")[:400] or None

    inp.company_domain = iv.company_domain
    pb = playbook_for(iv.role_family)
    comps = round_competencies(pb, iv.round_type)
    inp.knowledge = await kb.search(
        session,
        ctx,
        role_family=iv.role_family,
        company_domain=iv.company_domain,
        round_type=iv.round_type,
        query=f"{iv.role_title} {' '.join(pb.name_of(c) for c in comps)}",
        competencies=comps,
    )

    if iv.company_domain:
        prof = await session.scalar(
            select(CompanyProfile).where(CompanyProfile.domain == iv.company_domain)
        )
        if prof is not None and prof.summary:
            inp.company_summary = prof.summary[:500]
            src = (prof.sources or {}).get("summary")
            inp.company_source = (
                src.get("url")
                if isinstance(src, dict)
                else src
                if isinstance(src, str)
                else prof.careers_url
            )
        reports = (
            await session.scalars(
                select(ExperienceReport).where(
                    ExperienceReport.org_id == ctx.org_id,
                    ExperienceReport.company_domain == iv.company_domain,
                    ExperienceReport.role_family == iv.role_family,
                )
            )
        ).all()
        inp.reported = [(r.question_paraphrase, r.source_url) for r in reports]
    inp.reported += [
        (h.text, h.source_url)
        for h in inp.knowledge
        if h.kind == "question" and iv.company_domain and h.company_domain == iv.company_domain
    ]

    people = (
        await session.scalars(
            select(Interviewer).where(
                Interviewer.interview_id == iv.id,
                Interviewer.org_id == ctx.org_id,
                Interviewer.deleted_at.is_(None),
            )
        )
    ).all()
    inp.interviewer_cards = [(p.name, list(p.card or [])) for p in people]
    return inp


async def build(session: AsyncSession, ctx: OrgContext, iv: Interview) -> PrepPack:
    """Compose and store the current pack. Older packs are kept for comparison."""
    pb = playbook_for(iv.role_family)
    inp = await gather(session, ctx, iv)
    pack, gaps = compose({"round_type": iv.round_type}, inp, pb)
    row = PrepPack(
        org_id=ctx.org_id,
        interview_id=iv.id,
        pack=pack,
        source_urls=source_urls(pack),
        gaps=gaps,
        playbook_version=pb.version,
    )
    session.add(row)
    await session.flush()
    return row


async def latest(session: AsyncSession, ctx: OrgContext, interview_id: Any) -> PrepPack | None:
    return await session.scalar(
        select(PrepPack)
        .where(PrepPack.org_id == ctx.org_id, PrepPack.interview_id == interview_id)
        .order_by(PrepPack.generated_at.desc())
        .limit(1)
    )
