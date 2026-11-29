"""What is configured, what is working, and what is broken, from stored rows only (ADR-097).

**Setup used to read *configured*, never *working*.** It showed a sending account as Done while the
alerts table held eleven critical "connection expired" rows, and a booking step as Done while a
draft job was dead because the campaign's booking link was the inbound webhook URL. This module
answers the second question.

**It is read-only by construction.** It selects rows. It calls no provider, makes no DNS lookup,
opens no SMTP connection, enqueues nothing, and decides nothing about the send mode (the one
function that does is in `mail/smtp.py`, and `test_send_guard.py` asserts that structurally). A
source test fails if this file imports an HTTP client, a provider adapter or the SMTP module.

**A step with no backing field is `unknown`, never guessed.**

States, in the order a reader should worry about them:

- `attention`: configured or not, something is open against it (an alert, a dead job, a bad link).
- `verified`: configured and there is a recent real success (a sent message, a worker heartbeat).
- `configured`: configured, and nothing says whether it works. Not the same as working.
- `off`: not set up.
- `unknown`: the stored state could not be read.

**"Open" alert means unacknowledged, unresolved and recent.** Alerts now close themselves when
their cause clears (`resolved_at`, ADR-098), but rows from before that were never closed and some
kinds have no resolver yet. So only rows raised inside `ALERT_WINDOW` still count: the checks that
raise them re-raise on every cool-down while a condition holds, so a live problem always has a
recent row and a cleared one ages out.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import ops
from app.db.models import (
    CONTACT_PROVIDERS,
    SEARCH_PROVIDERS,
    Alert,
    AnswerBankEntry,
    ApiToken,
    AutopilotSettings,
    BookingWebhook,
    Campaign,
    Connection,
    Document,
    Job,
    Mailbox,
    Message,
    ProfileFact,
    ProviderCredential,
    WatchedBoard,
)
from app.db.repo import OrgContext
from app.domain.booking import why_it_books_nothing

STATES = ("attention", "verified", "configured", "off", "unknown")

#: How far back an unacknowledged alert still counts as open. See the module docstring.
ALERT_WINDOW = timedelta(days=3)
#: A success older than this is not evidence that something works today.
FRESH = timedelta(days=14)
MAX_TEXT = 200


@dataclass(frozen=True)
class Probe:
    """Everything known about one step, before it becomes a state."""

    id: str
    #: None means "could not tell", which becomes `unknown`.
    configured: bool | None
    verified_at: datetime | None = None
    problems: tuple[str, ...] = field(default_factory=tuple)
    #: Where the fix lives, when it is somewhere more specific than the step's own screen: the
    #: campaign whose booking link is wrong, say. A dashboard path, never a URL from outside.
    fix_to: str | None = None


def derive(probe: Probe, *, now: datetime | None = None) -> dict[str, Any]:
    """One step's state. Pure: the same probe and clock always give the same answer."""
    moment = now or datetime.now(tz=UTC)
    if probe.configured is None:
        state = "unknown"
    elif probe.problems:
        state = "attention"
    elif not probe.configured:
        state = "off"
    elif probe.verified_at is not None and moment - probe.verified_at <= FRESH:
        state = "verified"
    else:
        state = "configured"
    return {
        "id": probe.id,
        "state": state,
        "configured": probe.configured,
        "verified_at": probe.verified_at.isoformat() if probe.verified_at else None,
        "problems": [text[:MAX_TEXT] for text in probe.problems],
        "fix_to": probe.fix_to,
    }


def _alert_problems(alerts: list[Alert], *prefixes: str) -> tuple[str, ...]:
    return tuple(
        alert.message
        for alert in alerts
        if any(alert.kind.startswith(prefix) for prefix in prefixes)
    )


async def _count(session: AsyncSession, statement: Any) -> int:
    return int(await session.scalar(statement) or 0)


async def collect(
    session: AsyncSession, ctx: OrgContext, *, now: datetime | None = None
) -> list[dict[str, Any]]:
    """Every step's derived state for one workspace. Reads rows; changes nothing."""
    moment = now or datetime.now(tz=UTC)
    org = ctx.org_id

    # ---- alerts: this org's own, plus the system's (a stalled worker concerns everybody)
    alerts = list(
        (
            await session.scalars(
                select(Alert)
                .where(
                    or_(Alert.org_id == org, Alert.org_id.is_(None)),
                    Alert.acked_at.is_(None),
                    # Closed by the system once its cause cleared (ADR-098).
                    Alert.resolved_at.is_(None),
                    Alert.created_at >= moment - ALERT_WINDOW,
                    Alert.severity.in_(("critical", "warning")),
                )
                .order_by(Alert.created_at.desc())
                .limit(100)
            )
        ).all()
    )

    probes: list[Probe] = []

    # ---- mailbox
    mailboxes = int(
        await _count(
            session, select(func.count()).select_from(Mailbox).where(Mailbox.org_id == org)
        )
    )
    last_sent = await session.scalar(
        select(func.max(Message.sent_at)).where(Message.org_id == org, Message.direction == "out")
    )
    probes.append(
        Probe(
            "mailbox",
            configured=mailboxes > 0,
            verified_at=last_sent,
            problems=_alert_problems(alerts, "mailbox_grant_expiring:", "smtp_auth_failed"),
        )
    )

    # ---- worker (system-wide): a heartbeat is the only evidence the background work runs
    beat = await ops.latest_heartbeat(session, now=moment)
    worker_problems = list(_alert_problems(alerts, "worker_task_stalled", "worker_task_failing:"))
    if beat is not None and beat.stale:
        worker_problems.append(f"No worker heartbeat for {beat.age_seconds // 60} minutes.")
    probes.append(
        Probe(
            "worker",
            configured=beat is not None,
            verified_at=None if beat is None or beat.stale else beat.last_seen_at,
            problems=tuple(worker_problems),
        )
    )

    # ---- the drafting pipeline: dead jobs are work that failed for good
    dead = (
        await session.execute(
            select(Job.kind, func.count(), func.max(Job.last_error))
            .where(Job.org_id == org, Job.status == "dead")
            .group_by(Job.kind)
        )
    ).all()
    probes.append(
        Probe(
            "pipeline",
            configured=True,
            problems=tuple(
                f"{count} {kind} job(s) failed permanently: {(error or 'no error recorded')[:120]}"
                for kind, count, error in dead
            ),
        )
    )

    # ---- booking: the webhook exists, and no campaign's booking link is a bad one
    hook = await session.scalar(
        select(BookingWebhook).where(
            BookingWebhook.org_id == org, BookingWebhook.revoked_at.is_(None)
        )
    )
    link_problems: list[str] = []
    link_fix: str | None = None
    for campaign_id, name, persona in (
        await session.execute(
            select(Campaign.id, Campaign.name, Campaign.persona).where(Campaign.org_id == org)
        )
    ).all():
        url = (persona or {}).get("booking_url")
        reason = why_it_books_nothing(str(url)) if url else None
        if reason:
            link_problems.append(f"Campaign {name}: {reason}")
            # The first offending campaign is where to go; a workspace-relative path only.
            link_fix = link_fix or f"/campaigns/{campaign_id}"
    probes.append(
        Probe(
            "booking",
            configured=hook is not None,
            verified_at=hook.last_used_at if hook is not None else None,
            problems=tuple(link_problems),
            fix_to=link_fix,
        )
    )

    # ---- provider keys (configured only: Setup never calls a provider)
    async def keys(family: tuple[str, ...]) -> int:
        return await _count(
            session,
            select(func.count())
            .select_from(ProviderCredential)
            .where(
                ProviderCredential.org_id == org,
                ProviderCredential.revoked_at.is_(None),
                ProviderCredential.provider.in_(family),
                ProviderCredential.provider != "mock",
            ),
        )

    probes.append(Probe("contact-key", configured=await keys(CONTACT_PROVIDERS) > 0))
    probes.append(Probe("search-key", configured=await keys(SEARCH_PROVIDERS) > 0))

    # ---- the job-hunt side
    probes.append(
        Probe(
            "facts",
            configured=await _count(
                session,
                select(func.count())
                .select_from(ProfileFact)
                .where(ProfileFact.org_id == org, ProfileFact.confirmed_at.is_not(None)),
            )
            > 0,
        )
    )
    probes.append(
        Probe(
            "resume",
            configured=await _count(
                session,
                select(func.count())
                .select_from(Document)
                .where(Document.org_id == org, Document.kind == "resume"),
            )
            > 0,
        )
    )
    boards = (
        await session.execute(
            select(func.count(), func.max(WatchedBoard.last_polled_at)).where(
                WatchedBoard.org_id == org
            )
        )
    ).one()
    board_errors = [
        f"{board.source}/{board.slug}: {board.last_error}"
        for board in (
            await session.scalars(
                select(WatchedBoard).where(
                    WatchedBoard.org_id == org, WatchedBoard.last_error.is_not(None)
                )
            )
        ).all()
    ]
    probes.append(
        Probe(
            "boards",
            configured=boards[0] > 0,
            verified_at=boards[1],
            problems=tuple(board_errors),
        )
    )
    probes.append(
        Probe(
            "threshold",
            configured=await session.get(AutopilotSettings, org) is not None,
        )
    )
    probes.append(
        Probe(
            "basics",
            configured=await _count(
                session,
                select(func.count())
                .select_from(AnswerBankEntry)
                .where(AnswerBankEntry.org_id == org, AnswerBankEntry.approved_at.is_not(None)),
            )
            > 0,
        )
    )
    probes.append(
        Probe(
            "connections",
            configured=await _count(
                session,
                select(func.count()).select_from(Connection).where(Connection.org_id == org),
            )
            > 0,
        )
    )

    # ---- tokens: the owner's own Claude (mcp scopes) and the browser extension
    tokens = list(
        (
            await session.scalars(
                select(ApiToken).where(ApiToken.org_id == org, ApiToken.revoked_at.is_(None))
            )
        ).all()
    )
    mcp = [t for t in tokens if any(str(s).startswith("mcp:") for s in (t.scopes or []))]
    ext = [t for t in tokens if "ext:suggest" in (t.scopes or [])]

    def last_used(rows: list[ApiToken]) -> datetime | None:
        used = [t.last_used_at for t in rows if t.last_used_at]
        return max(used) if used else None

    probes.append(Probe("connector", configured=bool(mcp), verified_at=last_used(mcp)))
    probes.append(Probe("extension", configured=bool(ext), verified_at=last_used(ext)))

    return [derive(probe, now=moment) for probe in probes]
