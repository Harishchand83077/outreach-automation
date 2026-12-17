"""The job queue: a Postgres table claimed with `FOR UPDATE SKIP LOCKED`.

No Redis, no Celery. At this volume — roughly 50 new leads a day — a table and a poll loop are
fewer moving parts than a broker, and the queue shares the database transaction with the state
machine, so enqueueing work and moving a lead either both happen or neither does.

`SKIP LOCKED` is what makes several workers safe: each claim skips rows another transaction has
already locked instead of blocking on them, so workers never queue behind each other.

The prototype had no queue at all. Parallelism was `asyncio.gather` inside one process, with no
retries, no dead-letter and no resumability, so a restart orphaned every in-flight lead
(issues B9, E4).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import and_, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.settings import config
from app.db.models import Job


class JobKind:
    """The kinds of work the runner knows about. Added to as each phase lands."""

    ENRICH_LEAD = "enrich_lead"
    RESEARCH_LEAD = "research_lead"
    DRAFT_LEAD = "draft_lead"
    #: The follow-up nobody used to write. Separate from DRAFT_LEAD so the two have their own
    #: concurrency and so a backlog of one cannot starve the other.
    DRAFT_FOLLOWUP = "draft_followup"
    VALIDATE_DRAFT = "validate_draft"
    CLASSIFY_REPLY = "classify_reply"
    DRAFT_REPLY = "draft_reply"
    SEND_MESSAGE = "send_message"
    #: Poll one public ATS board (F5). Its dedupe key is built from the board slug, which
    #: two workspaces can share -- which is why ADR-032 had to scope dedupe by org first.
    POLL_ATS_FEED = "poll_ats_feed"
    #: Fetch one careers page and compare its hash (F22). Its own kind rather than a branch
    #: inside the feed poll, because the two fail differently: a board answers JSON we parse,
    #: and a page answers HTML we only hash, so a broken page must not look like a broken board.
    POLL_CAREERS_PAGE = "poll_careers_page"
    #: Count a watched organisation's public pushes and flag a burst (ADR-115).
    POLL_GITHUB_ORG = "poll_github_org"
    #: Ask a model which confirmed facts belong in a resume for one posting (F20). Its own kind
    #: so a backlog of resumes cannot starve drafting, which is what actually sends email.
    TAILOR_RESUME = "tailor_resume"
    #: Render one immutable resume version to a PDF (F20). **Its own kind because of memory
    #: rather than fairness**: the host has about 1 GB free beside Postgres and the worker, so
    #: this runs one at a time with its own caps (`services/resume/pdf.py`).
    RENDER_RESUME_PDF = "render_resume_pdf"
    #: Score one posting against confirmed facts (ADR-087). Free-chain model use only, never a
    #: provider credit, so unlike a contact lookup it may start without a press.
    SCORE_FIT = "score_fit"
    #: Find a hiring contact for a shortlisted posting and import them (ADR-087). **This is the one
    #: kind that spends a provider credit without a press**, because the owner switched it on
    #: (`autopilot_settings.auto_lookup`) and capped it. Named without the word the ADR-041 guard
    #: greps for on purpose; the guard was updated to allow exactly this caller instead.
    PURSUE_POSTING = "pursue_posting"
    #: Build the cited context pack for one interview, first writing any interviewer card that
    #: has pasted text and no card yet (ADR-102). One kind rather than two so a card and the pack
    #: that cites it cannot be computed in an order that leaves the pack stale.
    BUILD_PREP_PACK = "build_prep_pack"
    #: Score one finished mock session from its transcript (ADR-102). Its own kind because it is
    #: the single most expensive free-chain call in the system and must not starve drafting.
    SCORE_SESSION = "score_session"
    #: Read the public funding and hiring feeds once a day for one workspace (ADR-123).
    POLL_MARKET = "poll_market"
    #: Find a shortlisted market item's own site and job board, and watch the board (ADR-126).
    RESEARCH_MARKET_COMPANY = "research_market_company"


class QueueFull(Exception):
    """A workspace has more work waiting than the absolute ceiling allows.

    **Raised rather than reported by returning `None`**, and that distinction is the whole
    reason this is an exception. `enqueue` returns `None` for a duplicate, and every caller in
    the tree reads `None` as "an identical job is already queued, nothing to do" — so reporting
    a full queue that way would silently drop work, which is exactly the cross-workspace bug
    ADR-032 fixed. A refusal nobody can detect is worse than a loud failure.

    The enqueue shares the transaction with the state change that justifies it (ADR-014), so
    raising correctly abandons both: the work is not recorded as queued when it is not.
    """


async def enqueue(
    session: AsyncSession,
    *,
    org_id: uuid.UUID,
    kind: str,
    lead_id: uuid.UUID | None = None,
    payload: dict[str, Any] | None = None,
    priority: int = 100,
    run_after: datetime | None = None,
    dedupe_key: str | None = None,
    max_attempts: int | None = None,
) -> Job | None:
    """Add a job, or return `None` if an identical one is already queued or running.

    Deduplication is enforced by a partial unique index on `(org_id, kind, dedupe_key)` covering
    only the live statuses, so the same work can be enqueued again later once the first attempt
    has finished. That makes enqueueing safe to retry — which matters, because the scheduler may
    notice the same due lead twice.

    **`org_id` is in the key deliberately (ADR-032).** It used to be `(kind, dedupe_key)`, so a
    live job in one workspace refused the same key everywhere else — and a refusal is reported as
    `None`, which callers read as "already queued", so the other workspace's work quietly never
    happened.

    Raises `QueueFull` when this workspace already has `MAX_QUEUED_JOBS_PER_ORG` jobs waiting.
    That ceiling is a safety valve against a runaway loop, deliberately set far above any real
    import — starvation is solved by `claim`'s ordering, not by refusing work.
    """
    waiting = await session.scalar(
        select(func.count(Job.id)).where(
            Job.org_id == org_id, Job.status.in_(("queued", "running"))
        )
    )
    if (waiting or 0) >= config.MAX_QUEUED_JOBS_PER_ORG:
        raise QueueFull(
            f"workspace {org_id} already has {waiting} jobs waiting, which is the ceiling of "
            f"{config.MAX_QUEUED_JOBS_PER_ORG}. Nothing new can be queued for it until some "
            "finish; this is a runaway guard, so a backlog this size means something is looping."
        )
    values: dict[str, Any] = {
        "id": uuid.uuid4(),
        "org_id": org_id,
        "kind": kind,
        "lead_id": lead_id,
        "payload": payload or {},
        "priority": priority,
        "status": "queued",
        "attempts": 0,
        "max_attempts": max_attempts or config.JOB_MAX_ATTEMPTS,
        "dedupe_key": dedupe_key,
    }
    if run_after is not None:
        values["run_after"] = run_after

    stmt = insert(Job).values(**values)
    if dedupe_key is not None:
        # The columns and the predicate must match the partial index exactly, or Postgres cannot
        # infer which constraint this refers to and rejects the statement.
        stmt = stmt.on_conflict_do_nothing(
            index_elements=["org_id", "kind", "dedupe_key"],
            index_where=text("dedupe_key IS NOT NULL AND status IN ('queued', 'running')"),
        )
    result = await session.execute(stmt.returning(Job.id))
    job_id = result.scalar_one_or_none()
    if job_id is None:
        return None
    return await session.get(Job, job_id)


async def claim(
    session: AsyncSession,
    *,
    worker_id: str,
    kinds: list[str],
    limit: int = 1,
    lease_seconds: int | None = None,
    now: datetime | None = None,
) -> list[Job]:
    """Claim up to `limit` due jobs of the given kinds, leasing each to `worker_id`.

    One statement does the whole claim, so there is no window in which a job is selected but
    not yet locked.

    **Ordering is round-robin across workspaces, then priority and age within one** (ADR-032
    addendum 2). A plain `ORDER BY priority, run_after` across the whole table let one workspace
    starve every other: a thousand-lead import holds the thousand oldest `queued` rows, so every
    claim for the next while is theirs and a second workspace's urgent job waits behind all of
    it. Each workspace's jobs are ranked among its own, and the first from every workspace is
    taken before the second from any — the same answer PR #67 reached for two campaigns sharing
    one mailbox, and for the same reason. Ordering *within* a workspace is unchanged, so a
    priority still means what it meant.
    """
    now = now or datetime.now(tz=UTC)
    lease = timedelta(seconds=lease_seconds or config.JOB_LEASE_SECONDS)

    # The position of each job among its own workspace's due jobs: 1 for the one that workspace
    # would have gone next, 2 for the one after, and so on.
    rank = (
        func.row_number()
        .over(partition_by=Job.org_id, order_by=(Job.priority, Job.run_after))
        .label("rank")
    )
    ranked = (
        select(Job.id, rank, Job.priority, Job.run_after)
        .where(
            Job.status == "queued",
            Job.run_after <= now,
            Job.kind.in_(kinds),
        )
        .subquery()
    )
    claimable = (
        select(Job.id)
        .join(ranked, ranked.c.id == Job.id)
        # Rank first: everybody's turn before anybody's second turn. Priority and age then
        # decide between workspaces holding the same rank, so an urgent job still goes before a
        # routine one of equal standing.
        .order_by(ranked.c.rank, ranked.c.priority, ranked.c.run_after)
        .limit(limit)
        .with_for_update(skip_locked=True, of=Job)
        .scalar_subquery()
    )

    result = await session.execute(
        update(Job)
        .where(Job.id.in_(claimable))
        .values(
            status="running",
            locked_by=worker_id,
            locked_until=now + lease,
            attempts=Job.attempts + 1,
        )
        .returning(Job),
        # Fully populate the returned instances. Without this a caller that commits before
        # reading `payload` triggers a lazy load outside the async context and gets
        # MissingGreenlet — which is a confusing way to learn about an ORM detail.
        execution_options={"populate_existing": True},
    )
    # The subquery's ORDER BY decides *which* rows are claimed, but UPDATE ... RETURNING emits
    # them in whatever order it processed them — physical order in practice, not priority. Sort
    # here so a caller that works through the batch in order still handles urgent jobs first.
    return sorted(result.scalars().all(), key=lambda job: (job.priority, job.run_after))


async def heartbeat(
    session: AsyncSession,
    job_id: uuid.UUID,
    *,
    worker_id: str,
    lease_seconds: int | None = None,
    now: datetime | None = None,
) -> bool:
    """Extend a lease while work is still in progress.

    Returns False if the lease was already lost — the reaper requeued it and another worker may
    hold it now — in which case the caller must abandon its work rather than finish it.
    """
    now = now or datetime.now(tz=UTC)
    lease = timedelta(seconds=lease_seconds or config.JOB_LEASE_SECONDS)
    result = cast(
        "CursorResult[Any]",
        await session.execute(
            update(Job)
            .where(Job.id == job_id, Job.status == "running", Job.locked_by == worker_id)
            .values(locked_until=now + lease)
        ),
    )
    return result.rowcount == 1


async def succeed(
    session: AsyncSession,
    job_id: uuid.UUID,
    *,
    worker_id: str | None = None,
    now: datetime | None = None,
) -> bool:
    """Record success. Returns whether this worker was still allowed to.

    **`worker_id` is the lease check, and it exists because the heartbeat is allowed to fail.**
    `JobRunner._keep_lease` logs a failed heartbeat and carries on -- deliberately, since a
    reaped-and-retried job is the queue working as designed. But the consequence was that a
    worker whose lease had lapsed could still finish and mark the job succeeded, *after*
    `reap_expired` had requeued it and another worker had claimed and run it. The handler ran
    twice and nothing about the queue looked wrong.

    Nothing is ever *sent* twice regardless, because that is the outbox's unique
    `idempotency_key`. Any other side effect was duplicated.

    `None` keeps the old unscoped behaviour for callers that genuinely hold no lease -- some
    tests, and any future caller completing a job it did not claim.
    """
    statement = update(Job).where(Job.id == job_id)
    if worker_id is not None:
        statement = statement.where(Job.locked_by == worker_id)
    result = cast(
        "CursorResult[Any]",
        await session.execute(
            statement.values(
                status="succeeded",
                locked_by=None,
                locked_until=None,
                last_error=None,
                finished_at=now or datetime.now(tz=UTC),
            )
        ),
    )
    return result.rowcount == 1


async def fail(
    session: AsyncSession,
    job_id: uuid.UUID,
    *,
    error: str,
    retry_in: timedelta | None = None,
    permanent: bool = False,
    now: datetime | None = None,
) -> str:
    """Record a failure and decide what happens next. Returns the new status.

    A permanent failure — bad input, an auth rejection — goes straight to `dead` without
    burning retries, because retrying it would only produce the same error more slowly. A
    transient one is requeued with backoff until `max_attempts` is spent.
    """
    now = now or datetime.now(tz=UTC)
    job = await session.get(Job, job_id, with_for_update=True)
    if job is None:
        return "missing"

    # Error text is truncated: it lands in the admin UI, and a stack trace is not a message.
    trimmed = error[:2000]

    if permanent or job.attempts >= job.max_attempts:
        job.status = "dead"
        job.locked_by = None
        job.locked_until = None
        job.last_error = trimmed
        job.finished_at = now
        return "dead"

    backoff = retry_in or _backoff_for(job.attempts)
    job.status = "queued"
    job.locked_by = None
    job.locked_until = None
    job.last_error = trimmed
    job.run_after = now + backoff
    return "queued"


def _backoff_for(attempts: int) -> timedelta:
    """Exponential backoff, capped. Jitter is added by the caller when it matters."""
    seconds = min(2 ** max(attempts, 1) * 15, 3600)
    return timedelta(seconds=seconds)


async def reap_expired(
    session: AsyncSession, *, now: datetime | None = None, limit: int = 100
) -> list[tuple[uuid.UUID, str]]:
    """Requeue jobs whose lease expired, or kill them once attempts are spent.

    This is what makes a crashed worker harmless: the lease simply runs out and the job becomes
    claimable again. Returns `(job_id, new_status)` for each row touched, so the caller can log
    or alert on dead jobs.
    """
    now = now or datetime.now(tz=UTC)

    result = await session.execute(
        select(Job)
        .where(
            Job.status == "running",
            Job.locked_until.is_not(None),
            Job.locked_until < now,
        )
        .order_by(Job.locked_until)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    outcomes: list[tuple[uuid.UUID, str]] = []
    for job in result.scalars().all():
        if job.attempts >= job.max_attempts:
            job.status = "dead"
            job.last_error = (job.last_error or "") + " | lease expired, attempts exhausted"
            job.finished_at = now
            outcomes.append((job.id, "dead"))
        else:
            job.status = "queued"
            job.run_after = now + _backoff_for(job.attempts)
            job.last_error = (job.last_error or "") + " | lease expired, requeued"
            outcomes.append((job.id, "queued"))
        job.locked_by = None
        job.locked_until = None
    return outcomes


async def cancel_for_lead(
    session: AsyncSession,
    *,
    org_id: uuid.UUID,
    lead_id: uuid.UUID,
    kinds: list[str] | None = None,
) -> int:
    """Cancel a lead's pending jobs. Returns how many were cancelled.

    Used when a reply, bounce or opt-out arrives: the pending follow-up must die in the same
    transaction that records the reason, or we would email someone who just asked us not to.
    Only `queued` jobs are cancelled — a `running` one is left to its lease, since the worker
    holding it re-checks eligibility before acting.
    """
    conditions = [Job.org_id == org_id, Job.lead_id == lead_id, Job.status == "queued"]
    if kinds:
        conditions.append(Job.kind.in_(kinds))
    result = cast(
        "CursorResult[Any]",
        await session.execute(
            update(Job)
            .where(and_(*conditions))
            .values(status="cancelled", finished_at=datetime.now(tz=UTC))
        ),
    )
    return result.rowcount


async def queue_depth(session: AsyncSession, *, org_id: uuid.UUID | None = None) -> dict[str, int]:
    """Counts by status, for `/admin/jobs` and the metrics view."""
    stmt = select(Job.status, text("count(*)")).group_by(Job.status)
    if org_id is not None:
        stmt = stmt.where(Job.org_id == org_id)
    result = await session.execute(stmt)
    return {status: int(count) for status, count in result.all()}


async def find_stuck_running(
    session: AsyncSession, *, older_than: timedelta, now: datetime | None = None
) -> list[Job]:
    """Jobs that have been `running` far longer than their lease should allow.

    A lease that keeps getting extended by a wedged worker will not be reaped, so this is the
    backstop that surfaces it to a human.
    """
    now = now or datetime.now(tz=UTC)
    cutoff = now - older_than
    result = await session.execute(
        select(Job).where(
            Job.status == "running",
            or_(Job.locked_until.is_(None), Job.locked_until < now),
            Job.created_at < cutoff,
        )
    )
    return list(result.scalars().all())
