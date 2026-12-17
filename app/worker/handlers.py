"""What the `JobRunner` actually does for each kind of job.

`ARCHITECTURE_TARGET.md` §8. A handler takes the context and a claimed job, does the work, and
either returns (the runner marks the job succeeded) or raises. Raising `PermanentFailure` sends
the job straight to `dead` without burning retries, because retrying a bad payload only produces
the same error more slowly.

Two kinds are deliberately **not** registered here:

- `send_message`. The `SendLoop` is the only code that calls SMTP (hard rule 1), and it decides
  what to send by querying approved drafts, not by draining a queue. A handler that sent mail
  would be a second sender, and the daily cap would become a race between them.
- `classify_reply`. The ingest loop classifies each message inside the transaction that stores
  it, so the label is persisted before anything acts on it (§10.3). Queueing the classification
  separately would reintroduce the window where a reply exists with no label.

Both constants stay in `JobKind` because the queue may still carry rows written before this was
settled; the runner simply never claims them.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import drafts as draft_store
from app.db.models import (
    Campaign,
    Classification,
    Job,
    JobPost,
    Lead,
    Message,
    WatchlistEntry,
)
from app.db.queue import JobKind, enqueue
from app.db.repo import OrgContext
from app.db.state import record_event, transition
from app.domain import early_signals
from app.domain.campaign import CampaignSettings
from app.domain.kinds import sender_for
from app.domain.persona import Persona
from app.domain.reply import ReplyLabel
from app.domain.state import LeadState
from app.domain.template import CampaignTemplates
from app.services import learning
from app.services.autopilot import pursue as autopilot_pursue
from app.services.autopilot import scoring as autopilot_scoring
from app.services.candidate import fit_store
from app.services.drafting.from_template import draft_from_template
from app.services.drafting.generator import DraftResult, generate_draft
from app.services.drafting.prompts import reply_subject
from app.services.experiments import store as experiments
from app.services.interview import jobs as interview_jobs
from app.services.jobposts import pages, terms
from app.services.jobposts.client import fetch_board
from app.services.jobposts.feeds import FeedError
from app.services.jobposts.intake import close_missing, store
from app.services.lifecycle import followup_number
from app.services.market import poll as market_poll
from app.services.market import research as market_research
from app.services.reply.drafter import draft_reply
from app.services.research import chain
from app.services.research.fetcher import Fetcher
from app.services.research.search import SearchBudget
from app.services.research.service import research_lead
from app.services.resume import store as resume_store
from app.services.resume import tailor
from app.services.resume.pdf import PdfTooLarge, render_pdf
from app.services.signals import github as github_signals
from app.services.signals import intake as signal_intake
from app.worker.context import WorkerContext

logger = logging.getLogger(__name__)


class PermanentFailure(Exception):
    """This job will never succeed. Do not retry it."""


class Handler(Protocol):
    async def __call__(self, ctx: WorkerContext, session: AsyncSession, job: Job) -> None: ...


def _payload_uuid(job: Job, key: str) -> uuid.UUID:
    raw = (job.payload or {}).get(key)
    if raw is None:
        raise PermanentFailure(f"job payload has no {key}")
    try:
        return uuid.UUID(str(raw))
    except ValueError as exc:
        raise PermanentFailure(f"job payload {key} is not a uuid: {raw!r}") from exc


async def _lead_and_campaign(session: AsyncSession, job: Job) -> tuple[Lead, Campaign]:
    lead_id = _payload_uuid(job, "lead_id")
    lead = await session.get(Lead, lead_id)
    if lead is None or lead.org_id != job.org_id:
        # Not a retryable condition: a lead deleted or belonging to another org will not appear.
        raise PermanentFailure(f"lead {lead_id} not found in this org")
    campaign = await session.get(Campaign, lead.campaign_id)
    if campaign is None:
        raise PermanentFailure(f"campaign {lead.campaign_id} not found")
    return lead, campaign


def _persona(campaign: Campaign) -> Any:
    """The campaign's sender, validated by the campaign's **own kind**.

    **This used to be `Persona.model_validate(campaign.persona)` for every campaign**, which made
    every `job_hunt` campaign unusable: its persona column holds a `CandidateProfile`, so an
    outreach `Persona` refused it on `sender_name` and on the literal `kind` field, every job
    died, and the review queue stayed empty with no indication that anything had crashed.
    `models.py` already stated the rule -- *"The kind also decides which schema validates
    `persona`"* -- and the create-campaign route already obeyed it. This is the other half.

    `Any` rather than `Persona`, matching `load_sender`'s own signature: a job hunt yields an
    adapter that *is* the compiled persona for every attribute but answers
    `missing_for_drafting()` for the candidate behind it. Asking a job seeker to name their
    agency is what narrowing this type would cost.

    A blob matching neither schema is a bad payload, so it fails **permanently**. Five attempts
    at a row that cannot change produces the same crash five times and an hour's delay before
    anybody sees it on the dead-jobs panel.
    """
    if not campaign.persona:
        raise PermanentFailure("campaign has no persona; nothing may be asserted without one")
    try:
        return sender_for(campaign.persona, campaign.kind)
    except ValidationError as exc:
        raise PermanentFailure(
            f"campaign {campaign.id} is {campaign.kind!r} and its persona does not match that "
            f"schema: {exc}"
        ) from exc


async def handle_research_lead(ctx: WorkerContext, session: AsyncSession, job: Job) -> None:
    """Research one lead from real sources and store the verified hooks."""
    lead, campaign = await _lead_and_campaign(session, job)
    persona = _persona(campaign)
    router = ctx.router_for(session, job.org_id)

    # `NEW -> RESEARCHED` is not a legal transition, and nothing else ever set `ENRICHING`, so
    # every research job died on the final transition after doing all of its work. The state is
    # claimed *before* the work rather than after it, which is also what makes a crash visible:
    # a lead left in `ENRICHING` says "this was being worked on", where `NEW` would say nothing
    # happened at all.
    #
    # Guarded, because a retried job arrives with the lead already `ENRICHING`, and
    # `ENRICHING -> ENRICHING` is not legal either.
    if lead.state == LeadState.NEW.value:
        await transition(
            session,
            org_id=job.org_id,
            lead_id=lead.id,
            to_state=LeadState.ENRICHING,
            data={"job": str(job.id)},
        )

    async with httpx.AsyncClient(follow_redirects=True) as client:
        # **The search chain is built and passed here, and until F17 nothing was.**
        # `research_lead` has taken a `search` and a `budget` since Phase 3, `_try_search` was
        # correct, and `build_provider` and `SearchBudget` existed and were tested -- while
        # this, the only caller in the system, passed neither. So `search` was None on every
        # real research job and the search fallback had never once run outside a test. The
        # project's signature defect in its purest form: a correct producer, a correct consumer
        # and nothing joining them. The same shape as research never queuing a draft, and as
        # nothing ever writing a `Draft(kind="followup")`.
        budget = SearchBudget(
            session, job.org_id, monthly=ctx.settings.TAVILY_MONTHLY_CREDIT_BUDGET
        )
        members = await chain.build_chain(
            session, OrgContext(org_id=job.org_id), client=client, settings=ctx.settings
        )
        outcome = await research_lead(
            session,
            org_id=job.org_id,
            lead=lead,
            offer=persona.offer,
            router=router,
            fetcher=Fetcher(client=client),
            # A chain with no members is still passed, because the cache does not need one: a
            # second lead at a company somebody already searched for is answered without any
            # key being spent, or indeed held.
            search=chain.SearchChain(members, session=session, org_id=job.org_id, budget=budget),
            budget=budget,
        )

    if outcome.skipped_reason:
        # A lead we cannot research is not a failed job — it is a lead a human should look at.
        await transition(
            session,
            org_id=job.org_id,
            lead_id=lead.id,
            to_state=LeadState.SKIPPED,
            data={"reason": outcome.skipped_reason, "job": str(job.id)},
        )
        return

    await transition(
        session,
        org_id=job.org_id,
        lead_id=lead.id,
        to_state=LeadState.RESEARCHED,
        data={"hooks": len(outcome.verified.hooks) if outcome.verified else 0},
    )

    # Queue the draft in the same transaction as the state change that earned it, exactly as the
    # importer queues research beside the insert. Without this the pipeline simply stopped: four
    # leads reached RESEARCHED with findings stored and nothing ever asked for an email, so the
    # review queue stayed empty and looked idle rather than broken.
    #
    # `dedupe_key` makes a retried research job harmless: the second attempt does not queue a
    # second draft for the same lead.
    await enqueue(
        session,
        org_id=job.org_id,
        kind=JobKind.DRAFT_LEAD,
        lead_id=lead.id,
        payload={"lead_id": str(lead.id)},
        dedupe_key=f"draft:{lead.id}",
    )


def _render_for(campaign: Campaign, lead: Lead, persona: Persona) -> DraftResult:
    """Render a `template`-mode campaign's first email for one lead.

    **An unreadable template fails the job, and that is the deliberate choice.** The two
    alternatives are both worse. Skipping the lead would reach a terminal state, so fixing the
    template later would mean hand-recovering every lead it touched. Storing an empty failed
    draft would put a row in front of a reviewer that no editing can rescue, and `save_draft`
    refuses it anyway.

    Failing is contained and it is loud in the right way: the job retries, eventually goes
    `dead`, and the scheduler already alerts on dead jobs -- while the lead stays `NEW`, so
    correcting the template and re-queueing is all the recovery needed. The route refuses to
    create a campaign in this state, so reaching here means the row was edited by hand, which is
    exactly how a hand-edited `send_days` once stopped sending for every mailbox.

    The field names are named and the stored *values* never are: this message reaches the logs.
    """
    try:
        templates = CampaignTemplates.model_validate(campaign.templates or {})
    except ValidationError as exc:
        fields = sorted({".".join(str(part) for part in err["loc"]) for err in exc.errors()})
        raise ValueError(
            f"campaign {campaign.id} is in template mode and its templates are not readable "
            f"({', '.join(fields)}); no email can be rendered until they are fixed"
        ) from exc

    return draft_from_template(
        template=templates.initial,
        persona=persona,
        lead_id=lead.id,
        full_name=lead.full_name,
        email=lead.email_norm,
        company_name=lead.company_name,
        company_url=lead.company_url,
        domain=lead.domain,
        job_title=lead.job_title,
        notes=lead.notes,
        extra=lead.extra,
        kind="initial",
    )


async def handle_draft_lead(ctx: WorkerContext, session: AsyncSession, job: Job) -> None:
    """Write the first email for a lead and queue it for review.

    Who writes it is the campaign's `mode`. `research` asks a model, grounded in the hooks the
    research step verified. `template` renders the operator's own text with this lead's details
    merged in, and calls no model at all. Everything after this point is identical -- the same
    stored draft, the same human approval, the same send loop.
    """
    lead, campaign = await _lead_and_campaign(session, job)
    persona = _persona(campaign)
    ctx_org = OrgContext(org_id=job.org_id)

    # **The arm is chosen here, before anything is written, and once per lead** (F13, ADR-053).
    # Here because this is the point where the arm can still affect the email -- deciding it at
    # send time would mean recording a label on a draft the arm had no hand in. Once per lead
    # because an A first email followed by a B follow-up measures neither, and a regeneration
    # comes back through this same function and must not move the lead between arms.
    _, arm = await experiments.assign(session, ctx_org, lead=lead, campaign_id=campaign.id)

    if campaign.mode == "template":
        result = _render_for(campaign, lead, persona)
    else:
        # A model is about to be asked to write on our behalf, so it has to be told who that is.
        # The route refuses to create a research campaign without this and refuses to patch one
        # into that state, so reaching here means the row was edited by hand -- and an email
        # written from a persona with no offer in it is the exact failure hard rule 6 exists to
        # prevent. Fail the job rather than send something invented.
        if undraftable := persona.missing_for_drafting():
            raise ValueError(
                f"campaign {campaign.id} researches and drafts with a model, and its persona "
                "does not say enough for that: " + ", ".join(field for field, _ in undraftable)
            )
        router = ctx.router_for(session, job.org_id)
        hooks = await _hooks_for(session, job.org_id, lead.id)
        # If this is a regeneration, the reviewer said why. Carry it, or they will reject the
        # same draft twice and conclude the feedback box does nothing.
        reviewer_feedback = await draft_store.latest_rejection_feedback(
            session, ctx_org, lead_id=lead.id, kind="initial"
        )
        result = await generate_draft(
            router=router,
            persona=persona,
            hooks=hooks,
            lead_id=lead.id,
            lead_name=lead.full_name,
            lead_company=lead.company_name,
            job_title=lead.job_title,
            kind="initial",
            reviewer_feedback=reviewer_feedback,
            arm_instruction=arm.instruction if arm else None,
            # Only the lessons somebody approved (F16, ADR-059). A proposal is an observation
            # nobody has agreed with, and the difference between the two states is the whole
            # safety property of that feature.
            lessons=await learning.instructions(session, ctx_org),
        )

    await draft_store.save_draft(session, ctx_org, lead=lead, kind="initial", result=result)

    # DRAFTED first, always — unless the lead is already there, which is what a regeneration
    # looks like. The table is RESEARCHED -> DRAFTED -> AWAITING_APPROVAL, and jumping straight
    # to AWAITING_APPROVAL was refused after the model had been paid for and the draft written.
    # Two steps also leave an honest audit trail: the events row says a draft was produced, and
    # then that it passed validation.
    #
    # **The skip is deliberate, and so is not relaxing the state machine instead.** A rejected
    # lead is put back into DRAFTED by the rejection, so the replacement draft arrives with the
    # lead already in that state and the worker raised `DRAFTED -> DRAFTED is not a legal
    # transition` — after paying for the model. Allowing self-transitions would have fixed this
    # one case and quietly made `SENT -> SENT` legal, which is a second email. The audit trail
    # loses nothing: `save_draft` writes a `draft.created` event for every attempt, which is
    # what actually shows a second draft in the timeline.
    if LeadState(lead.state) is not LeadState.DRAFTED:
        await transition(
            session,
            org_id=job.org_id,
            lead_id=lead.id,
            to_state=LeadState.DRAFTED,
            data={"accepted": result.accepted, "attempts": result.attempt_count},
        )

    # A draft that failed validation is stored but never becomes sendable, so the lead waits for
    # a person either way — the difference is only which queue a human finds it in.
    if result.accepted:
        await transition(
            session,
            org_id=job.org_id,
            lead_id=lead.id,
            to_state=LeadState.AWAITING_APPROVAL,
            data={"attempts": result.attempt_count},
        )


async def handle_draft_followup(ctx: WorkerContext, session: AsyncSession, job: Job) -> None:
    """Write the follow-up for a lead whose follow-up has come due.

    The same split as a first email: `template` mode renders the operator's own follow-up text,
    `research` mode asks a model, reusing the hooks the research step already verified so the
    follow-up can refer to the same specific thing the first email did.

    **The lead stays `SENT`.** A follow-up is sent *from* `SENT` -- `outbox._VALID_FROM` says so
    -- and approving the draft is what makes it eligible, not a state change.
    """
    lead, campaign = await _lead_and_campaign(session, job)
    persona = _persona(campaign)
    ctx_org = OrgContext(org_id=job.org_id)
    number = await followup_number(session, lead_id=lead.id)

    if campaign.mode == "template":
        result = _render_followup_for(campaign, lead, persona, number=number)
    else:
        if undraftable := persona.missing_for_drafting():
            raise ValueError(
                f"campaign {campaign.id} drafts with a model and its persona does not say "
                "enough for that: " + ", ".join(field for field, _ in undraftable)
            )
        result = await generate_draft(
            router=ctx.router_for(session, job.org_id),
            persona=persona,
            hooks=await _hooks_for(session, job.org_id, lead.id),
            lead_id=lead.id,
            lead_name=lead.full_name,
            lead_company=lead.company_name,
            job_title=lead.job_title,
            kind="followup",
            reviewer_feedback=await draft_store.latest_rejection_feedback(
                session, ctx_org, lead_id=lead.id, kind="followup"
            ),
        )

    # **The subject is the thread's, not a new one.** Clients group on `References` first but
    # fall back to the subject, and a reviewer must see the subject that will actually be sent
    # -- so this happens at drafting time rather than being swapped in at send time behind
    # their back. Replies have worked this way since Phase 6; follow-ups did not, which is half
    # of why they arrived as separate conversations.
    parent = await session.scalar(
        select(Message)
        .where(Message.lead_id == lead.id, Message.direction == "out")
        .order_by(Message.created_at)
        .limit(1)
    )
    if parent is not None and parent.subject:
        thread_subject = reply_subject(parent.subject)
        for attempt in result.attempts:
            if attempt.draft is not None:
                attempt.draft.subject = thread_subject
        if result.draft is not None:
            result.draft.subject = thread_subject

    await draft_store.save_draft(session, ctx_org, lead=lead, kind="followup", result=result)


def _render_followup_for(
    campaign: Campaign, lead: Lead, persona: Persona, *, number: int
) -> DraftResult:
    """Render a template campaign's follow-up number `number` (one-based).

    A campaign may allow more follow-ups than it has written templates for -- `max_followups`
    and the template list are set in two different places -- and the smaller has to win, or the
    campaign tries to send an email nobody wrote.
    """
    try:
        templates = CampaignTemplates.model_validate(campaign.templates or {})
    except ValidationError as exc:
        fields = sorted({".".join(str(part) for part in err["loc"]) for err in exc.errors()})
        raise ValueError(
            f"campaign {campaign.id} is in template mode and its templates are not readable "
            f"({', '.join(fields)}); no follow-up can be rendered"
        ) from exc

    template = templates.for_followup(number - 1)
    if template is None:
        raise PermanentFailure(
            f"campaign {campaign.id} has no template for follow-up {number}; "
            "nothing to send, so this is not retryable"
        )

    return draft_from_template(
        template=template,
        persona=persona,
        lead_id=lead.id,
        full_name=lead.full_name,
        email=lead.email_norm,
        company_name=lead.company_name,
        company_url=lead.company_url,
        domain=lead.domain,
        job_title=lead.job_title,
        notes=lead.notes,
        extra=lead.extra,
        kind="followup",
    )


async def handle_draft_reply(ctx: WorkerContext, session: AsyncSession, job: Job) -> None:
    """Propose an answer to an inbound reply. Never sends; produces a draft for review.

    **Both of this job's callers disagreed with this handler, in opposite directions**, and the
    result was that a proposed reply was never written at all:

    - `reply.service` enqueues on ingest with `payload={"message_id", "label"}` and puts the
      lead in the `jobs.lead_id` *column*. The handler read `payload["lead_id"]`, so every
      reply from a real inbound message died on `job payload has no lead_id` -- permanently,
      because a missing key is not retryable. The lead reached `REPLIED` and then nothing
      proposed an answer, which looks from the dashboard exactly like a reply nobody has got to
      yet.
    - `drafts.reject` enqueues a regeneration with `payload={"lead_id"}` and no `message_id`,
      so rejecting a reply draft would have died the same way on the other key.

    So the job is resolved from whatever each caller does provide: the lead from the column
    first (every caller sets it, and `jobs.lead_id` is the FK that makes a deleted lead cascade
    its work away), and the message from the payload or, for a regeneration, the latest inbound
    message for that lead -- which is the message a regenerated reply is answering.
    """
    lead_id = job.lead_id or _payload_uuid(job, "lead_id")
    message_id = await _reply_message_id(session, job, lead_id)
    label = await _reply_label(session, job, message_id)

    await draft_reply(
        session,
        OrgContext(org_id=job.org_id),
        router=ctx.router_for(session, job.org_id),
        lead_id=lead_id,
        message_id=message_id,
        label=label,
    )


async def _reply_message_id(session: AsyncSession, job: Job, lead_id: uuid.UUID) -> uuid.UUID:
    """The inbound message this reply answers.

    From the payload when the caller named one. A regeneration does not: a reviewer rejecting a
    proposed reply is asking for a better answer to the *same* message, so the newest inbound
    one for the lead is the right answer and the only one that is always available.
    """
    raw = (job.payload or {}).get("message_id")
    if raw is not None:
        return _payload_uuid(job, "message_id")

    latest = await session.scalar(
        select(Message.id)
        .where(
            Message.org_id == job.org_id,
            Message.lead_id == lead_id,
            Message.direction == "in",
        )
        .order_by(Message.created_at.desc())
        .limit(1)
    )
    if latest is None:
        # Nothing to answer. Not retryable: an inbound message does not appear later for a job
        # that was queued because one had already arrived.
        raise PermanentFailure(f"lead {lead_id} has no inbound message to reply to")
    return latest


async def _reply_label(session: AsyncSession, job: Job, message_id: uuid.UUID) -> ReplyLabel:
    """What we decided this inbound message was.

    From the payload when the caller named one. Otherwise from `classifications`, which is the
    authoritative record -- written before anything acts on it, precisely so that the answer
    does not depend on re-running a model whose weights may have changed (ADR for issue B17).
    Reading it back beats storing a second copy on the draft, which could disagree with it.

    A regeneration has no label of its own, and there is no safe default: the label decides
    whether a reply may be drafted at all, so guessing could propose an answer to somebody who
    asked to be left alone.
    """
    raw = (job.payload or {}).get("label")
    if raw is None:
        raw = await session.scalar(
            select(Classification.label)
            .where(
                Classification.org_id == job.org_id,
                Classification.message_id == message_id,
            )
            .order_by(Classification.created_at.desc())
            .limit(1)
        )
    if raw is None:
        raise PermanentFailure(f"message {message_id} has no classification to reply from")
    try:
        return ReplyLabel(str(raw))
    except ValueError as exc:
        raise PermanentFailure(f"unknown reply label {raw!r}") from exc


async def _hooks_for(
    session: AsyncSession, org_id: uuid.UUID, lead_id: uuid.UUID
) -> list[dict[str, Any]]:
    from sqlalchemy import select

    from app.db.models import Research

    row = await session.scalar(
        select(Research)
        .where(Research.org_id == org_id, Research.lead_id == lead_id)
        .order_by(Research.created_at.desc())
        .limit(1)
    )
    return list(row.hooks or []) if row is not None else []


def campaign_settings(campaign: Campaign) -> CampaignSettings:
    return CampaignSettings.model_validate(campaign.settings or {})


#: The kinds the runner claims. Anything absent here is never picked up — see the module
#: docstring for why `send_message` and `classify_reply` are not in it.
async def handle_poll_ats_feed(ctx: WorkerContext, session: AsyncSession, job: Job) -> None:
    """Read one public ATS board and upsert its postings (F5).

    The payload names the source and the board slug. A board we cannot read is a `PermanentFailure`
    rather than a retry when the slug is wrong -- retrying a 404 five times will not make the
    board exist -- and a transient network problem raises so the lease reaper requeues it.
    """
    source = str((job.payload or {}).get("source") or "")
    slug = str((job.payload or {}).get("slug") or "")
    if not source or not slug:
        raise PermanentFailure("a feed poll needs a source and a slug")

    # **Checked here as well as at the door** (F22, ADR-054). The route refuses to watch a board
    # on a source whose terms we have not read, and this is the same question asked where the
    # request actually leaves the machine -- a row written before this check existed, or by hand,
    # would otherwise be polled daily for ever on nobody's authority. Hard rule 8.
    if not terms.may_poll(source):
        raise PermanentFailure(f"we do not poll {source}: {terms.terms_for(source).note}")

    try:
        postings = await fetch_board(source, slug)
    except FeedError as exc:
        # The board does not exist, moved, or answered something we cannot parse. None of that
        # is fixed by trying again, and the message says what to correct.
        raise PermanentFailure(str(exc)) from exc

    org_ctx = OrgContext(org_id=job.org_id)
    result = await store(session, org_ctx, postings)

    # **The diff, in the same transaction as the upsert** (F22). `fetch_board` raised above on
    # any failure, so reaching here means this is the board's whole current list and a posting
    # absent from it is genuinely gone. A poll that failed never archives anything.
    diff = await close_missing(
        session,
        org_ctx,
        source=source,
        slug=slug,
        seen={posting.external_id for posting in postings},
    )

    # **The signal producer, in the same transaction as the postings that justify it.** A watched
    # company's new roles become `signal_events` rows -- a reason to write to them today -- and
    # nothing more: no draft, no lead, no send. If no watch reads this board, this does nothing,
    # because a board polled for the job-hunt side and a company watched for outreach are
    # independent uses of one fetch.
    signals = await signal_intake.from_postings(
        session, org_ctx, source=source, slug=slug, postings=result.rows
    )

    await autopilot_scoring.enqueue_scores(session, org_ctx, result.rows)

    logger.info(
        "polled an ats board",
        extra={
            "source": source,
            "slug": slug,
            # `created` is a `LogRecord` attribute -- its own timestamp -- and logging raises
            # rather than overwrite it. This line used to kill every ATS poll *after* the
            # postings were stored, so the job failed, retried five times and died, and a
            # watchlist with companies on it simply showed nothing.
            "postings_created": result.created,
            "updated": result.updated,
            "closed": diff.closed,
            "reopened": diff.reopened,
            "signals": len(signals.created),
        },
    )


async def handle_score_fit(ctx: WorkerContext, session: AsyncSession, job: Job) -> None:
    """Score one posting by itself (ADR-087). A refusal is recorded and the job succeeds.

    "Nothing to score" (no facts yet, no text, no requirements) is a correct answer rather than a
    fault, and retrying would spend quota to hear it again.
    """
    job_post_id = _payload_uuid(job, "job_post_id")
    post = await session.get(JobPost, job_post_id)
    if post is None or post.org_id != job.org_id:
        raise PermanentFailure(f"job posting {job_post_id} not found in this org")
    try:
        await fit_store.compute(
            session,
            OrgContext(org_id=job.org_id),
            router=ctx.router_for(session, job.org_id),
            post=post,
        )
    except fit_store.NothingToScore as refused:
        logger.info(
            "a posting was not auto-scored",
            extra={"job_post_id": str(post.id), "reason": str(refused)[:120]},
        )
        return
    await autopilot_pursue.queue_if_worth_it(session, OrgContext(org_id=job.org_id), post)


async def handle_pursue_posting(ctx: WorkerContext, session: AsyncSession, job: Job) -> None:
    """Look up and import a recruiter for one shortlisted posting (ADR-087)."""
    job_post_id = _payload_uuid(job, "job_post_id")
    post = await session.get(JobPost, job_post_id)
    if post is None or post.org_id != job.org_id:
        raise PermanentFailure(f"job posting {job_post_id} not found in this org")
    outcome = await autopilot_pursue.run(
        session, OrgContext(org_id=job.org_id, actor_id=autopilot_pursue.ACTOR), post, ctx.settings
    )
    logger.info(
        "a posting was pursued",
        extra={"job_post_id": str(post.id), "outcome": outcome[:160]},
    )


async def handle_build_prep_pack(ctx: WorkerContext, session: AsyncSession, job: Job) -> None:
    """Build the cited pack for one interview (ADR-102). A missing interview is permanent."""
    try:
        await interview_jobs.prepare(
            session,
            job.org_id,
            _payload_uuid(job, "interview_id"),
            ctx.router_for(session, job.org_id),
        )
    except interview_jobs.NothingToDo as refused:
        raise PermanentFailure(str(refused)) from refused


async def handle_score_session(ctx: WorkerContext, session: AsyncSession, job: Job) -> None:
    """Score one finished mock session from its transcript (ADR-102)."""
    try:
        await interview_jobs.score(
            session,
            job.org_id,
            _payload_uuid(job, "session_id"),
            ctx.router_for(session, job.org_id),
        )
    except interview_jobs.NothingToDo as refused:
        raise PermanentFailure(str(refused)) from refused


async def handle_tailor_resume(ctx: WorkerContext, session: AsyncSession, job: Job) -> None:
    """Propose a tailored resume for one posting, and store it only if it validates (F20).

    A refusal is **recorded and the job succeeds**, because nothing went wrong with the work: the
    model proposed something the facts do not support and the validator did its job. Retrying
    would spend quota to be refused again, and a dead job is where somebody looks for a fault.
    The reasons go in a `resume.tailor_refused` event so the person sees what to fix -- which is
    usually "confirm this fact" or "the model invented a number".
    """
    version_id_present = (job.payload or {}).get("resume_version_id")
    if version_id_present:
        raise PermanentFailure("a tailoring job does not take a resume version")
    job_post_id = _payload_uuid(job, "job_post_id")
    ctx_org = OrgContext(org_id=job.org_id)

    posting = await session.get(JobPost, job_post_id)
    if posting is None or posting.org_id != job.org_id:
        raise PermanentFailure(f"job posting {job_post_id} not found in this org")

    facts = await resume_store.known_facts(session, ctx_org)
    result = await tailor.propose(
        router=ctx.router_for(session, job.org_id),
        facts=facts,
        posting_title=posting.title,
        posting_text=posting.body_text or "",
        job_post_id=posting.id,
    )
    if not result.accepted:
        await record_event(
            session,
            org_id=job.org_id,
            type="resume.tailor_refused",
            data={
                "job_post_id": str(posting.id),
                "attempts": result.attempts,
                "problems": result.report.messages[:10],
            },
        )
        logger.info(
            "a tailored resume was refused",
            extra={"job_post_id": str(posting.id), "problems": len(result.report.problems)},
        )
        return

    try:
        created = await resume_store.create_version(
            session,
            ctx_org,
            ops=result.ops,
            label=f"{posting.title}"[:200],
            job_post_id=posting.id,
            # Recorded as the model's, so the dataset never counts a machine selection as the
            # person's own choice (ADR-026) and a reviewer knows what they are reading.
            created_by="model",
        )
    except resume_store.ResumeRefused as refused:
        # The second validation -- of the rendered document -- disagreed with the first. That is
        # a bug in this package rather than a bad proposal, so it is recorded loudly.
        logger.warning(
            "a validated proposal was refused at render",
            extra={"job_post_id": str(posting.id), "problems": refused.report.messages[:5]},
        )
        raise PermanentFailure(str(refused)) from refused

    await record_event(
        session,
        org_id=job.org_id,
        type="resume.tailored",
        data={
            "job_post_id": str(posting.id),
            "resume_version_id": str(created.version.id),
            "fact_ids": list(created.version.fact_ids),
        },
    )
    logger.info(
        "tailored a resume",
        extra={
            "job_post_id": str(posting.id),
            "resume_version_id": str(created.version.id),
            "facts": len(created.version.fact_ids),
        },
    )


async def handle_render_resume_pdf(ctx: WorkerContext, session: AsyncSession, job: Job) -> None:
    """Render one immutable version to a PDF (F20).

    Its own job kind for memory rather than fairness: the caps live in `resume/pdf.py` and the
    runner gives this kind a concurrency of one, so the worst case on a 2 GB host is one capped
    document at a time. Past the cap is a `PermanentFailure` -- a resume that is too long will
    still be too long on the fifth attempt -- and the previous render, if there was one, stays
    in place, because a document somebody is about to attach is worse missing than stale.
    """
    version_id = _payload_uuid(job, "resume_version_id")
    ctx_org = OrgContext(org_id=job.org_id)
    version = await resume_store.get_version(session, ctx_org, version_id=version_id)
    if version is None:
        raise PermanentFailure(f"resume version {version_id} not found in this org")

    try:
        content = render_pdf(version.rendered_text, title=version.label)
    except PdfTooLarge as exc:
        raise PermanentFailure(str(exc)) from exc

    row = await resume_store.store_render(session, ctx_org, version_id=version.id, content=content)
    logger.info(
        "rendered a resume pdf",
        extra={"resume_version_id": str(version.id), "size_bytes": row.size_bytes},
    )


async def handle_poll_careers_page(ctx: WorkerContext, session: AsyncSession, job: Job) -> None:
    """Fetch one watched careers page and record only that it changed (F22, ADR-054).

    **A hash change produces a signal and never a graph edge.** "The text of this page is
    different today" is evidence that something happened and no evidence of what, so there is
    nothing to put in `ck_edges_provenance`'s columns beyond the URL -- and an edge saying a
    company is hiring because their careers page changed would be exactly the unsupported claim
    ADR-051 exists to make unstorable. The signal says what we actually know: look at this page.

    **The first fetch never reports a change.** `content_hash` is NULL until there is one, and
    "different from nothing" is not a change -- a watch added today would otherwise announce a
    change tomorrow for every company on it, which is how somebody learns to ignore the list.
    """
    page_id = str((job.payload or {}).get("watchlist_id") or "")
    if not page_id:
        raise PermanentFailure("a careers page poll needs a watchlist id")

    page = await session.get(WatchlistEntry, uuid.UUID(page_id))
    if page is None or page.org_id != job.org_id or not page.careers_url:
        # The watch was forgotten between the enqueue and the run. Nothing to do, and nothing
        # wrong: a permanent failure here would put a dead job in front of somebody for a row
        # they deliberately deleted.
        logger.info("careers page watch is gone", extra={"page_id": page_id})
        return

    try:
        state = await pages.read_page(page.careers_url)
    except pages.PageRefused as exc:
        # Permanent until the site changes its mind, and recorded on the row so the screen can
        # say why nothing arrives. Not a dead job: there is nothing for an operator to fix.
        page.page_refused_reason = str(exc)[:300]
        page.page_polled_at = datetime.now(UTC)
        return
    except pages.PageUnavailable as exc:
        # Transient. Raised so the lease reaper requeues it rather than being swallowed, which
        # would make a page that has been unreachable for a month look like one that never
        # changes.
        raise RuntimeError(str(exc)) from exc

    org_ctx = OrgContext(org_id=job.org_id)
    changed = page.page_hash is not None and page.page_hash != state.content_hash
    first = page.page_hash is None

    page.page_refused_reason = None
    page.page_hash = state.content_hash
    page.page_length = state.length
    page.page_polled_at = state.fetched_at

    created = 0
    if changed:
        page.page_changed_at = state.fetched_at
        signals = await signal_intake.record(
            session,
            org_ctx,
            page,
            [
                signal_intake.Candidate(
                    kind="hiring",
                    source="page",
                    # The date is in the id on purpose: a page that changes twice in one day is
                    # one reason to look, and a page that changes on Tuesday and again on
                    # Thursday is two. Without it the unique key would swallow every change
                    # after the first for ever.
                    external_id=f"{page.id}:{state.fetched_at.date().isoformat()}",
                    title=f"{page.label or page.domain} changed their careers page",
                    url=page.careers_url,
                    observed_at=state.fetched_at,
                )
            ],
        )
        created = len(signals.created)

    logger.info(
        "polled a careers page",
        extra={
            "page_id": page_id,
            "changed": changed,
            "first_fetch": first,
            "signals": created,
        },
    )


async def handle_poll_market(ctx: WorkerContext, session: AsyncSession, job: Job) -> None:
    """Read the public funding and hiring feeds for one workspace (ADR-123)."""
    totals = await market_poll.run(session, job.org_id)
    logger.info("market feeds read", extra=totals)


async def handle_research_market_company(
    ctx: WorkerContext, session: AsyncSession, job: Job
) -> None:
    """Find one shortlisted company's site and job board, and watch it (ADR-126)."""
    raw = str((job.payload or {}).get("event_id") or "")
    if not raw:
        raise PermanentFailure("a market research job needs an event id")
    result = await market_research.run(session, job.org_id, uuid.UUID(raw))
    logger.info("market company researched", extra={"outcome": result.get("outcome")})


async def handle_poll_github_org(ctx: WorkerContext, session: AsyncSession, job: Job) -> None:
    """Count a watched organisation's public pushes and flag a burst (ADR-115).

    Pure arithmetic over timestamps (`early_signals.commit_burst`); no repository content is read
    or stored. A rate limit is transient (raised so it is retried); an unknown organisation is
    permanent and is noted on the log, not turned into a signal.
    """
    wid = str((job.payload or {}).get("watchlist_id") or "")
    if not wid:
        raise PermanentFailure("a GitHub poll needs a watchlist id")
    entry = await session.get(WatchlistEntry, uuid.UUID(wid))
    if entry is None or entry.org_id != job.org_id or not entry.github_org:
        return
    try:
        times = await github_signals.push_times(entry.github_org)
    except github_signals.GithubRefused as exc:
        logger.info("github org refused", extra={"watchlist_id": wid, "reason": str(exc)})
        return
    except github_signals.GithubUnavailable as exc:
        raise RuntimeError(str(exc)) from exc
    now = datetime.now(UTC)
    burst = early_signals.commit_burst(times, now=now)
    if burst is None:
        return
    await signal_intake.record(
        session,
        OrgContext(org_id=job.org_id),
        entry,
        [
            signal_intake.Candidate(
                kind="commit_burst",
                source="github",
                external_id=f"{entry.github_org}:{burst.week}",
                title=f"{entry.label or entry.domain}: {burst.title}",
                url=f"https://github.com/{entry.github_org}",
                observed_at=now,
            )
        ],
    )


HANDLERS: dict[str, Handler] = {
    JobKind.RESEARCH_LEAD: handle_research_lead,
    JobKind.DRAFT_LEAD: handle_draft_lead,
    JobKind.DRAFT_FOLLOWUP: handle_draft_followup,
    JobKind.DRAFT_REPLY: handle_draft_reply,
    JobKind.POLL_ATS_FEED: handle_poll_ats_feed,
    JobKind.POLL_CAREERS_PAGE: handle_poll_careers_page,
    JobKind.POLL_GITHUB_ORG: handle_poll_github_org,
    JobKind.POLL_MARKET: handle_poll_market,
    JobKind.RESEARCH_MARKET_COMPANY: handle_research_market_company,
    JobKind.TAILOR_RESUME: handle_tailor_resume,
    JobKind.SCORE_FIT: handle_score_fit,
    JobKind.PURSUE_POSTING: handle_pursue_posting,
    JobKind.RENDER_RESUME_PDF: handle_render_resume_pdf,
    JobKind.BUILD_PREP_PACK: handle_build_prep_pack,
    JobKind.SCORE_SESSION: handle_score_session,
}
