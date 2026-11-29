"""Setup's one read: what is configured, and whether it works (ADR-097).

Read-only. It calls no provider, makes no DNS lookup, never touches SMTP and enqueues nothing; see
`app/services/setup_health.py` for why that is asserted by a test rather than promised.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter

from app.api.deps import CurrentUserDep, SessionDep
from app.services import setup_health

router = APIRouter(tags=["setup"])


@router.get("/setup/health")
async def read_setup_health(user: CurrentUserDep, session: SessionDep) -> dict[str, Any]:
    steps = await setup_health.collect(session, user.ctx)
    return {"steps": steps, "generated_at": datetime.now(tz=UTC).isoformat()}
