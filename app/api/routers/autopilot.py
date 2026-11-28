"""The job-hunt autopilot's three doors: its settings, the shortlist, one posting's pack (ADR-087).

Every route here is a read or a settings write. **None calls a provider, a model or a mailbox**:
a lookup that spends a credit stays on `POST /contact-candidates/lookup`, a button press.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, status

from app.api.deps import CurrentUserDep, SessionDep
from app.services.autopilot import pack, scoring
from app.services.autopilot import settings as autopilot_settings
from app.services.candidate import fit_store

router = APIRouter(tags=["autopilot"])


def _settings_body(current: autopilot_settings.Settings) -> dict[str, Any]:
    return {
        "fit_threshold": current.fit_threshold,
        "auto_score": current.auto_score,
        "auto_lookup": current.auto_lookup,
        "auto_campaign_id": str(current.auto_campaign_id) if current.auto_campaign_id else None,
        "auto_lookups_per_day": autopilot_settings.AUTO_LOOKUPS_PER_DAY,
    }


@router.get("/autopilot/settings")
async def read_settings(user: CurrentUserDep, session: SessionDep) -> dict[str, Any]:
    current = await autopilot_settings.get(session, user.ctx)
    return _settings_body(current)


@router.put("/autopilot/settings")
async def write_settings(
    user: CurrentUserDep,
    session: SessionDep,
    fit_threshold: Annotated[float | None, Body(embed=True)] = None,
    auto_score: Annotated[bool | None, Body(embed=True)] = None,
    auto_lookup: Annotated[bool | None, Body(embed=True)] = None,
    auto_campaign_id: Annotated[uuid.UUID | None, Body(embed=True)] = None,
) -> dict[str, Any]:
    try:
        current = await autopilot_settings.save(
            session,
            user.ctx,
            fit_threshold=fit_threshold,
            auto_score=auto_score,
            auto_lookup=auto_lookup,
            auto_campaign_id=auto_campaign_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    await session.commit()
    return _settings_body(current)


@router.get("/shortlist")
async def read_shortlist(user: CurrentUserDep, session: SessionDep) -> dict[str, Any]:
    """Postings that cleared the threshold, best first. Free: one query, no model."""
    config = await autopilot_settings.get(session, user.ctx)
    rows = await scoring.shortlist(session, user.ctx)
    return {
        "threshold": config.fit_threshold,
        "shortlist": [
            {
                "job_post_id": str(post.id),
                "title": post.title,
                "company_domain": post.company_domain,
                "board_slug": post.board_slug,
                "apply_url": post.apply_url,
                "location": post.location,
                "score": fit.score,
                "matched": len(fit.matched or []),
                "requirements": len(fit.requirements or []),
            }
            for post, fit in rows
        ],
        "note": (
            "Scored by rules over your confirmed facts. Nothing here has been contacted or sent."
        ),
    }


@router.get("/job-posts/{job_post_id}/pack")
async def read_pack(
    job_post_id: uuid.UUID,
    user: CurrentUserDep,
    session: SessionDep,
    sender_name: str = "",
) -> dict[str, Any]:
    built = await pack.build_by_id(
        session, user.ctx, job_post_id, sender_name=sender_name.strip()[:100]
    )
    if built is None:
        # 404 rather than 403: confirming an id exists in another workspace is itself a leak.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job posting not found.")
    return built


@router.post("/job-posts/{job_post_id}/dismiss")
async def not_for_me(
    job_post_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    """Take a posting off the shortlist: archived, never deleted (an application may exist)."""
    post = await scoring.post_for(session, user.ctx, job_post_id)
    if post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job posting not found.")
    post.status = "archived"
    await session.commit()
    return {
        "dismissed": True,
        "has_score": await fit_store.latest(session, user.ctx, job_post_id=post.id) is not None,
    }
