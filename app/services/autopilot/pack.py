"""Everything needed to go after one posting, assembled from rows already stored (ADR-087).

**Nothing here is networked, spends a credit or calls a model.** It reads this workspace's own
tables, so opening a posting is free and a refresh cannot cost anything. The ways in:

1. **A recruiter or hiring manager**: people already proposed by a lookup or saved from a page
   for that company, each with a connection note for the user to paste into LinkedIn themselves.
   Nobody is contacted and no profile is fetched (hard rule 4, ADR-084).
2. **People the user already knows there**, from their own connections upload.
3. **An email route**, which is a lookup the user presses; the pack says whether one was done.

The connection note is built by rules from stored values, for the reason `referrals.finder` gives:
it is sent under the user's own name, so nothing in it is generated.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ContactCandidate, JobPost, SavedPerson
from app.db.repo import OrgContext
from app.services.autopilot import scoring
from app.services.autopilot import settings as autopilot_settings
from app.services.candidate import fit_store
from app.services.jobposts import company as jobcompany
from app.services.referrals import finder
from app.services.referrals.parsing import normalise_company

#: LinkedIn limits the note on a connection request (200 characters on a free account), so the
#: note is built to fit rather than cut mid-word by the site.
NOTE_LIMIT = 200


def connection_note(
    *, first_name: str, role_title: str, company: str, sender_name: str = ""
) -> str:
    """A short connection note, trimmed by dropping optional parts, never by cutting words."""
    first = first_name.strip() or "there"
    sign = f" - {sender_name.strip()}" if sender_name.strip() else ""
    role = role_title.strip() or "a role"
    options = [
        f"Hi {first}, I'm applying for {role} at {company}. Glad to connect and share my "
        f"background.{sign}",
        f"Hi {first}, I'm applying for {role} at {company}. Would love to connect.{sign}",
        f"Hi {first}, I'm applying for {role} at {company}. Would love to connect.",
        f"Hi {first}, applying for {role} at {company}. Would love to connect.",
    ]
    for text in options:
        if len(text) <= NOTE_LIMIT:
            return text
    return options[-1][:NOTE_LIMIT].rsplit(" ", 1)[0]


def _first_name(full_name: str) -> str:
    return full_name.split(" ")[0].strip() if full_name.strip() else ""


async def build(
    session: AsyncSession, ctx: OrgContext, post: JobPost, *, sender_name: str = ""
) -> dict[str, Any]:
    ref = await jobcompany.resolve(session, post)
    fit_row = await fit_store.latest(session, ctx, job_post_id=post.id)
    config = await autopilot_settings.get(session, ctx)
    fit = fit_store.as_dict(fit_row, post=post) if fit_row is not None else None
    passed = fit_row is not None and scoring.clears(fit_row.score, config.fit_threshold)
    label = ref.label

    query = select(ContactCandidate).where(
        ContactCandidate.org_id == ctx.org_id, ContactCandidate.state != "dismissed"
    )
    if ref.domain:
        query = query.where(
            (ContactCandidate.job_post_id == post.id)
            | (ContactCandidate.company_domain == ref.domain)
        )
    else:
        query = query.where(ContactCandidate.job_post_id == post.id)
    candidates = (await session.scalars(query.limit(20))).all()

    recruiters: list[dict[str, Any]] = [
        {
            "source": "lookup",
            "id": str(row.id),
            "full_name": row.full_name,
            "title": row.title,
            "email": row.email,
            "email_status": row.email_status,
            "profile_url": row.profile_url,
            "state": row.state,
            "lead_id": str(row.lead_id) if row.lead_id else None,
            "note": connection_note(
                first_name=_first_name(row.full_name or ""),
                role_title=post.title,
                company=label,
                sender_name=sender_name,
            ),
        }
        for row in candidates
    ]

    wanted = normalise_company(label.split(".")[0])
    if wanted:
        people = (
            await session.scalars(
                select(SavedPerson)
                .where(SavedPerson.org_id == ctx.org_id, SavedPerson.state != "dismissed")
                .limit(200)
            )
        ).all()
        for person in people:
            theirs = normalise_company(person.company_name or "")
            if theirs and (wanted in theirs or theirs in wanted):
                recruiters.append(
                    {
                        "source": "saved",
                        "id": str(person.id),
                        "full_name": person.full_name,
                        "title": person.headline,
                        "email": person.email,
                        "email_status": None,
                        "profile_url": person.profile_url,
                        "state": person.state,
                        "lead_id": None,
                        "note": connection_note(
                            first_name=_first_name(person.full_name),
                            role_title=post.title,
                            company=label,
                            sender_name=sender_name,
                        ),
                    }
                )

    referrals, _ = await finder.find(session, ctx, job_post_id=post.id, sender_name=sender_name)

    steps: list[str] = []
    if fit_row is None:
        steps.append("Score it: nothing is known about the fit yet.")
    elif not passed:
        steps.append("Below your threshold. Open it only if you want to override.")
    if not ref.known:
        steps.append("Type the company's domain so a recruiter lookup can run.")
    elif not any(r["source"] == "lookup" for r in recruiters):
        steps.append("Look up a recruiter's email (one provider credit, on your press).")
    if referrals:
        steps.append(f"Ask {referrals[0].full_name}: you already know someone there.")

    return {
        "job_post_id": str(post.id),
        "title": post.title,
        "apply_url": post.apply_url,
        "company": {"label": label, "domain": ref.domain, "via": ref.via},
        "fit": fit,
        "threshold": config.fit_threshold,
        "shortlisted": passed,
        "recruiters": recruiters,
        "referrals": [
            {
                "connection_id": str(one.connection_id),
                "full_name": one.full_name,
                "position": one.position,
                "profile_url": one.profile_url,
                "why": one.why,
                "note": one.note,
            }
            for one in referrals
        ],
        "next_steps": steps,
        "note": (
            "Notes are text for you to paste. Nothing here contacts anybody, fetches a profile "
            "or spends a credit."
        ),
    }


async def build_by_id(
    session: AsyncSession, ctx: OrgContext, post_id: uuid.UUID, *, sender_name: str = ""
) -> dict[str, Any] | None:
    post = await scoring.post_for(session, ctx, post_id)
    if post is None:
        return None
    return await build(session, ctx, post, sender_name=sender_name)
