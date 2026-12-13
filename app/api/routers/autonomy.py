"""Earned autonomy: see offers, grant (owner only), revoke (any admin). ADR-113.

Dark by default. Granting is a deliberate owner action on one campaign, refused unless the
campaign is eligible at that moment, and it never covers replies or follow-ups.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import CurrentUser, CurrentUserDep, SessionDep, require_role
from app.services.autonomy import store

router = APIRouter(tags=["autonomy"])


@router.get("/autonomy")
async def autonomy_overview(user: CurrentUserDep, session: SessionDep) -> dict[str, Any]:
    rows = await store.overview(session, user.ctx)
    await session.commit()
    return {
        "campaigns": rows,
        "granted": sum(1 for r in rows if r["state"] == "granted"),
        "note": (
            "Auto-approval replaces only your click on a first email that already passed "
            "validation and the claim check. Replies and follow-ups always wait for you, and "
            "every send still passes the same guard, window, cap and suppression checks."
        ),
    }


@router.post("/autonomy/{campaign_id}/grant")
async def grant(
    campaign_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(require_role("owner"))],
    session: SessionDep,
) -> dict[str, Any]:
    try:
        row = await store.grant(session, user.ctx, campaign_id=campaign_id, by=user.user_id)
    except LookupError as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    await session.commit()
    return {"state": row.state, "campaign_id": str(row.campaign_id)}


@router.post("/autonomy/{campaign_id}/revoke")
async def revoke(
    campaign_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
    session: SessionDep,
) -> dict[str, Any]:
    done = await store.revoke(
        session,
        user.ctx,
        campaign_id=campaign_id,
        reason="Revoked by a person.",
        actor=user.user_id,
    )
    await session.commit()
    return {"revoked": done}


@router.post("/autonomy/revoke-all")
async def revoke_all(
    user: Annotated[CurrentUser, Depends(require_role("admin"))], session: SessionDep
) -> dict[str, Any]:
    n = await store.revoke_all(session, user.ctx, actor=user.user_id)
    await session.commit()
    return {"revoked": n}
