"""Campaigns and their leads.

`ARCHITECTURE_TARGET.md` §14. Every list is cursor-paginated and every list row is a *summary*.

That second rule is issue C7. The prototype's `GET /api/leads` returned each lead's full
insights, draft body and reply text, and the dashboard polled it every 2.5 seconds — so the whole
contents of the pipeline crossed the wire continuously, to anyone who asked, because there was no
authentication either. Here a list row carries what a list needs to render: who, where they are,
when they next move. The bodies live behind `GET /leads/{id}`, which is one lead at a time and
therefore one lead's worth of exposure.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import (
    APIRouter,
    Body,
    Depends,
    File,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    CurrentUser,
    CurrentUserDep,
    SessionDep,
    SettingsDep,
    require_role,
)
from app.api.pagination import Cursor, build_page, clamp_limit
from app.db import attachments as attachment_store
from app.db import outbox
from app.db.models import (
    MAX_MAILBOX_WEIGHT,
    MIN_EXPLORATION_SHARE,
    MIN_MAILBOX_WEIGHT,
    Campaign,
    CampaignMailbox,
    Draft,
    Event,
    Experiment,
    Lead,
    LeadNote,
    Mailbox,
    MailCredential,
    Message,
    Org,
    Research,
)
from app.db.repo import OrgContext
from app.db.state import record_event
from app.domain.attachment import MAX_BYTES, AttachmentRejected
from app.domain.attachment import check as check_attachment
from app.domain.campaign import CampaignSettings
from app.domain.campaign_schedule import schedule_note, scheduled_status
from app.domain.experiment import (
    EXPLORATION_SHARE,
    ExperimentSpec,
    effective_share,
)
from app.domain.health import compute as _compute_health
from app.domain.kinds import KINDS, CandidateProfile, defaults_for, load_sender, sender_for
from app.domain.persona import Persona
from app.domain.template import CampaignTemplates
from app.services.brief import build as brief_build
from app.services.brief import phrase as brief_phrase
from app.services.experiments import store as experiments
from app.services.llm.router import build_router
from app.services.llm.usage import DbUsageStore
from app.services.mail.connection import unavailable_reason
from app.services.mail.expiry import grant_status
from app.services.mail.smtp import effective_send_mode
from app.services.mailboxes import pool
from app.services.privacy import erase_lead

router = APIRouter(tags=["campaigns"])

#: Mirrors `ck_campaigns_status`. Checked here so a bad value is a 422 with the allowed list
#: rather than a check-constraint violation surfacing as a 500.
CAMPAIGN_STATUSES = ("draft", "running", "paused", "completed", "archived")


def _field_errors(exc: ValidationError, *, fallback: str) -> list[dict[str, str]]:
    """Pydantic errors, flattened to what a form can display.

    `ctx` is dropped deliberately: it holds the original exception object, which is not
    JSON-serialisable and turned a 422 into a 500 the first time this was written.
    """
    return [
        {
            "field": ".".join(str(part) for part in error["loc"]) or fallback,
            "message": error["msg"],
            "type": error["type"],
        }
        for error in exc.errors(include_url=False)
    ]


def _contains(term: str) -> str:
    """A `LIKE` pattern matching `term` anywhere, with its metacharacters neutralised.

    `%` and `_` are wildcards. Unescaped, a search for `%` matches every row — so the one
    character somebody is most likely to type when probing a search box would quietly return
    the whole table. The callers pair this with `escape="\\"`.
    """
    escaped = term.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _settings_or_defaults(campaign: Campaign) -> CampaignSettings:
    """This campaign's sending rules, or the product defaults if the row cannot be read.

    Never silently *used* for sending: `SendLoop` validates the same row itself and skips the
    campaign, and `blockers` names the offending fields. This is only so a screen can render.
    """
    try:
        return CampaignSettings.model_validate(campaign.settings or {})
    except ValidationError:
        return CampaignSettings()


def _persona_fields_changed(current: Any, incoming: dict[str, Any], kind: str) -> set[str]:
    """Which persona fields `incoming` would change, compared after the same validation.

    Both sides go through `sender_for` so a stored row written before a field existed does not
    read as changed just because the default has now been filled in. A stored persona that cannot
    be read counts as everything changing: nobody but the owner replaces a broken one.
    """
    try:
        existing = sender_for(current, kind)
        existing = existing.profile if hasattr(existing, "profile") else existing
        before = existing.model_dump(mode="json")
    except (ValidationError, ValueError, TypeError):
        return set(incoming) | {"__unreadable__"}
    return {key for key in set(before) | set(incoming) if before.get(key) != incoming.get(key)}


def campaign_summary(campaign: Campaign) -> dict[str, Any]:
    persona = campaign.persona or {}
    return {
        "id": str(campaign.id),
        "name": campaign.name,
        "status": campaign.status,
        "paused": campaign.paused,
        "mailbox_id": str(campaign.mailbox_id) if campaign.mailbox_id else None,
        "mode": campaign.mode,
        # Whether a persona exists is what the UI needs to know; its contents are not list data.
        "has_persona": bool(persona),
        # Same reasoning for the templates: a list screen needs to know a template-mode campaign
        # has its emails, not to carry a few kilobytes of them per row.
        "has_templates": bool(campaign.templates),
        "sender_name": persona.get("sender_name"),
        # Rendered through `CampaignSettings` rather than returned raw, so the client is shown
        # the values the worker will actually use -- defaults included -- instead of whatever
        # subset happens to be stored. A row written before a field existed reads correctly.
        #
        # **Falling back to the defaults rather than raising.** An unreadable row made this
        # function raise, which made `GET /campaigns/{id}` a 500 -- so the one campaign an
        # operator most needs to open, the broken one, was the only one they could not. The
        # fault is reported properly by `blockers`; this is a screen, and it has to render.
        "settings": _settings_or_defaults(campaign).model_dump(mode="json"),
        "starts_at": campaign.starts_at.isoformat() if campaign.starts_at else None,
        "ends_at": campaign.ends_at.isoformat() if campaign.ends_at else None,
        # A sentence rather than two timestamps, because "Starts on 2026-11-03" is what somebody
        # wants from a list row and `2026-11-03T04:30:00+00:00` is a timezone puzzle.
        "schedule_note": schedule_note(
            status=campaign.status, starts_at=campaign.starts_at, ends_at=campaign.ends_at
        ),
        "created_at": campaign.created_at.isoformat(),
    }


def lead_summary(lead: Lead) -> dict[str, Any]:
    """What a list row needs. Deliberately no draft, insights or reply text (C7)."""
    return {
        "id": str(lead.id),
        "email": lead.email_norm,
        "full_name": lead.full_name,
        "company_name": lead.company_name,
        "job_title": lead.job_title,
        "state": lead.state,
        "next_action_at": lead.next_action_at.isoformat() if lead.next_action_at else None,
        "created_at": lead.created_at.isoformat(),
    }


@router.get("/campaigns")
async def list_campaigns(
    user: CurrentUserDep,
    session: SessionDep,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int | None, Query(ge=1, le=200)] = None,
) -> dict[str, Any]:
    size = clamp_limit(limit)
    stmt = (
        select(Campaign)
        .where(Campaign.org_id == user.org_id)
        .order_by(Campaign.created_at.desc(), Campaign.id.desc())
        .limit(size + 1)
    )
    position = Cursor.decode(cursor)
    if position is not None:
        stmt = stmt.where(Campaign.created_at < position.created_at)

    rows = list((await session.execute(stmt)).scalars())
    return build_page(rows, size, campaign_summary).body("campaigns")


async def _blockers(session: AsyncSession, campaign: Campaign) -> list[dict[str, str]]:
    """Every reason this campaign cannot send, in the order an operator should fix them.

    This exists because "I approved a draft and no email arrived" was unanswerable from the
    dashboard. The reasons lived in the worker's tick report, which reaches the log and nothing
    else, so the screen showed a running campaign with approved drafts and no explanation --
    while the actual cause was a persona the send loop could not read.

    **Computed from the same Pydantic models the worker validates with**, not from a parallel
    set of rules. A second implementation of "is this sendable" would answer differently the
    first time either side changed, and then the screen would be confidently wrong, which is
    worse than silent.

    Field names only, never stored values: this travels to a browser and into screenshots.
    """
    found: list[dict[str, str]] = []

    if campaign.mailbox_id is None:
        found.append(
            {
                "code": "no_mailbox",
                "message": "No mailbox is attached, so there is no address to send from.",
            }
        )

    if campaign.status != "running":
        found.append(
            {
                "code": "not_running",
                "message": (
                    f"The campaign is {campaign.status}, and only a running campaign sends."
                ),
            }
        )
    if campaign.paused:
        found.append({"code": "paused", "message": "The campaign is paused."})

    try:
        sender_for(campaign.persona, campaign.kind)
    except ValidationError as exc:
        fields = sorted({".".join(str(p) for p in e["loc"]) for e in exc.errors()})
        found.append(
            {
                "code": "persona_unreadable",
                "message": (
                    "The sender persona cannot be read, so nothing can be signed: "
                    + ", ".join(fields[:6])
                ),
            }
        )

    if campaign.mode == "research" and campaign.persona:
        try:
            undraftable = sender_for(campaign.persona, campaign.kind).missing_for_drafting()
        except ValidationError:
            undraftable = []  # already reported above as unreadable
        if undraftable:
            found.append(
                {
                    "code": "persona_incomplete",
                    "message": (
                        "This campaign asks a model to write each email and the persona does "
                        "not say enough for that: " + ", ".join(field for field, _ in undraftable)
                    ),
                }
            )

    try:
        CampaignSettings.model_validate(campaign.settings or {})
    except ValidationError as exc:
        fields = sorted({".".join(str(p) for p in e["loc"]) for e in exc.errors()})
        found.append(
            {
                "code": "settings_unreadable",
                "message": (
                    "The sending rules cannot be read, so this campaign is skipped: "
                    + ", ".join(fields[:6])
                ),
            }
        )

    if campaign.mode == "template":
        try:
            CampaignTemplates.model_validate(campaign.templates or {})
        except ValidationError as exc:
            fields = sorted({".".join(str(p) for p in e["loc"]) for e in exc.errors()})
            found.append(
                {
                    "code": "templates_unreadable",
                    "message": (
                        "This campaign writes from a fixed template and the template cannot be "
                        "read: " + ", ".join(fields[:6])
                    ),
                }
            )

    # **Asked of the same function the send loop authenticates with**, not of a second rule that
    # would drift from it. `login_for` is the one place that decides whether a mailbox can log in
    # at all; anything else here would be this project's signature defect again -- a correct
    # producer and a correct consumer with nothing checking that they agreed.
    #
    # **Asked of every pool member, not only the primary** (F7, ADR-044). A pool with one broken
    # member keeps sending from the others, so an unavailable member is reported *by address* and
    # only becomes a blocker when it is the last one -- a pool reporting itself blocked because
    # one of three mailboxes needs reconnecting would have somebody stop a campaign that is
    # sending perfectly well.
    members = await pool.pool_for(session, org_id=campaign.org_id, campaign=campaign)
    unavailable: list[str] = []
    usable = 0
    for member in members:
        mailbox = await session.get(Mailbox, member.mailbox_id)
        if mailbox is None:
            continue
        # Paused is asked here rather than inside `unavailable_reason`, which answers a
        # different question -- whether the credential can log in. ADR-034 pauses a mailbox that
        # is bouncing badly, and from a campaign's point of view a paused member and a member
        # that cannot authenticate are the same thing: it is not sending today.
        reason = (
            f"paused ({mailbox.pause_reason or 'no reason given'})"
            if mailbox.paused
            else await unavailable_reason(session, mailbox=mailbox)
        )
        if reason:
            unavailable.append(f"{mailbox.from_email}: {reason}")
        else:
            usable += 1
    if unavailable and usable == 0:
        found.append({"code": "mailbox_unavailable", "message": "; ".join(unavailable[:4])})
    elif unavailable:
        found.append(
            {
                "code": "pool_member_unavailable",
                "message": (
                    f"{usable} of {len(members)} mailboxes in this campaign's pool can send. "
                    "The rest need attention: " + "; ".join(unavailable[:4])
                ),
            }
        )

    org = await session.get(Org, campaign.org_id)
    if org is not None and org.paused:
        found.append(
            {
                "code": "org_paused",
                "message": "The whole organisation is paused. Nothing sends until that is off.",
            }
        )

    mode = effective_send_mode(override=org.send_mode if org else None)
    if mode == "disabled":
        found.append(
            {
                "code": "send_mode_disabled",
                "message": (
                    "Sending is switched off, so approved drafts are logged and never sent. "
                    "The owner changes this under Settings."
                ),
            }
        )

    return found


@router.get("/campaigns/overview")
async def campaigns_overview(
    user: CurrentUserDep,
    session: SessionDep,
) -> dict[str, Any]:
    """One aggregate row per campaign: leads, emails sent, replied, meetings booked.

    **Grouped queries, not N+1 over /stats.** Every figure is counted from the record
    (messages for sends, events.to_state for 'ever reached') so the semantics match
    GET /campaigns/{id}/stats exactly.

    **No opened or clicked columns** — locked product rule (no tracking pixels, no link
    rewriting).  A structural test asserts this. ADR-064.
    """
    campaigns_result = await session.execute(
        select(Campaign).where(Campaign.org_id == user.org_id).order_by(Campaign.created_at)
    )
    campaigns_list = list(campaigns_result.scalars())
    if not campaigns_list:
        return {"campaigns": []}

    campaign_ids = [c.id for c in campaigns_list]

    # Leads total per campaign
    leads_rows = await session.execute(
        select(Lead.campaign_id, func.count().label("n"))
        .where(Lead.org_id == user.org_id, Lead.campaign_id.in_(campaign_ids))
        .group_by(Lead.campaign_id)
    )
    leads_by_campaign = {row.campaign_id: row.n for row in leads_rows}

    # Emails sent per campaign (messages direction=out, status=sent)
    sent_rows = await session.execute(
        select(Lead.campaign_id, func.count().label("n"))
        .select_from(Message)
        .join(Lead, Lead.id == Message.lead_id)
        .where(
            Message.org_id == user.org_id,
            Lead.campaign_id.in_(campaign_ids),
            Message.direction == "out",
            Message.status == "sent",
        )
        .group_by(Lead.campaign_id)
    )
    sent_by_campaign = {row.campaign_id: row.n for row in sent_rows}

    # "Ever reached" counts from the events audit trail
    async def ever_reached_all(state: str) -> dict[object, int]:
        rows = await session.execute(
            select(Event.campaign_id, func.count(func.distinct(Event.lead_id)).label("n"))
            .where(
                Event.org_id == user.org_id,
                Event.campaign_id.in_(campaign_ids),
                Event.type == "lead.state_changed",
                Event.to_state == state,
            )
            .group_by(Event.campaign_id)
        )
        return {row.campaign_id: row.n for row in rows}

    replied = await ever_reached_all("REPLIED")
    bounced = await ever_reached_all("BOUNCED")
    opted_out = await ever_reached_all("OPTED_OUT")
    meetings = await ever_reached_all("MEETING_BOOKED")

    result = []
    for c in campaigns_list:
        sent = sent_by_campaign.get(c.id, 0)
        health = _compute_health(
            sent=sent,
            replied=replied.get(c.id, 0),
            meetings=meetings.get(c.id, 0),
            bounced=bounced.get(c.id, 0),
            opted_out=opted_out.get(c.id, 0),
        )
        result.append(
            {
                "id": str(c.id),
                "name": c.name,
                "status": c.status,
                "created_at": c.created_at.isoformat(),
                "leads_total": leads_by_campaign.get(c.id, 0),
                "emails_sent": sent,
                "replied": replied.get(c.id, 0),
                "bounced": bounced.get(c.id, 0),
                "opted_out": opted_out.get(c.id, 0),
                "meetings_booked": meetings.get(c.id, 0),
                "health": {
                    "grade": health.grade,
                    "reason": health.reason,
                    "reply_rate": health.reply_rate,
                    "bounce_rate": health.bounce_rate,
                },
            }
        )

    return {"campaigns": result}


@router.get("/campaigns/{campaign_id}")
async def get_campaign(
    campaign_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    campaign = await _owned_campaign(session, user, campaign_id)
    counts = await _state_counts(session, user, campaign_id)
    return {
        **campaign_summary(campaign),
        "persona": campaign.persona,
        "settings": campaign.settings,
        "templates": campaign.templates,
        "lead_counts": counts,
        # Empty means nothing is in the way. Anything here is a reason an approved draft will
        # sit still, which the dashboard previously had no way to show.
        "blockers": await _blockers(session, campaign),
    }


@router.get("/campaigns/{campaign_id}/leads")
async def list_leads(
    campaign_id: uuid.UUID,
    user: CurrentUserDep,
    session: SessionDep,
    state: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    email: Annotated[str | None, Query(max_length=320)] = None,
    name: Annotated[str | None, Query(max_length=200)] = None,
    company: Annotated[str | None, Query(max_length=200)] = None,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int | None, Query(ge=1, le=200)] = None,
) -> dict[str, Any]:
    """A page of leads, narrowed by any combination of filters.

    `q` searches email, name and company together — one box, for when you do not know which
    field the thing you remember is in. `email`, `name` and `company` are separate because a
    reviewer usually does: "Globex" is a company and "Rao" is a person, and a single box cannot
    tell you which it matched.

    **Filters combine as AND**, which is what somebody reading two filled-in boxes expects.

    Every one of them matches identity only. Searching bodies would turn a search box into an
    export of everything anybody has ever written to or about a lead (C7).
    """
    await _owned_campaign(session, user, campaign_id)
    size = clamp_limit(limit)

    stmt = (
        select(Lead)
        .where(Lead.org_id == user.org_id, Lead.campaign_id == campaign_id)
        .order_by(Lead.created_at.desc(), Lead.id.desc())
        .limit(size + 1)
    )
    if state:
        stmt = stmt.where(Lead.state == state)
    if q:
        pattern = _contains(q)
        stmt = stmt.where(
            Lead.email_norm.ilike(pattern, escape="\\")
            | Lead.full_name.ilike(pattern, escape="\\")
            | Lead.company_name.ilike(pattern, escape="\\")
        )
    if email:
        stmt = stmt.where(Lead.email_norm.ilike(_contains(email), escape="\\"))
    if name:
        stmt = stmt.where(Lead.full_name.ilike(_contains(name), escape="\\"))
    if company:
        stmt = stmt.where(Lead.company_name.ilike(_contains(company), escape="\\"))
    position = Cursor.decode(cursor)
    if position is not None:
        stmt = stmt.where(Lead.created_at < position.created_at)

    rows = list((await session.execute(stmt)).scalars())
    return build_page(rows, size, lead_summary).body("leads")


#: Which kind of email a lead is waiting for, by the state it is in. Mirrors `outbox._VALID_FROM`
#: from the other side: that says which states a kind may be sent from, this says which kind a
#: state is waiting for. Only the states where something is actually pending appear.
_AWAITING_KIND = {
    "APPROVED": "initial",
    "SENT": "followup",
    "FOLLOWUP_SENT": "followup",
    "REPLIED": "reply",
    "IN_CONVERSATION": "reply",
}


async def _send_block(
    session: AsyncSession, user: CurrentUser, lead: Lead
) -> dict[str, Any] | None:
    """Why this lead is not moving, in the send loop's own words — or `None` if it is fine.

    **The question this answers used to be unanswerable.** A lead sat `APPROVED` for eight days
    with "next action: —" on screen, which is indistinguishable from "waiting its turn"; the real
    reason was that another campaign in the same org was already in conversation with that
    person, and the send loop had been computing exactly that sentence once a minute and writing
    it to a log nobody reads.

    Two halves, because two different things can hold a lead up:

    - **stored state** — `outbox.why_not_sendable`, the same function `claim_send` calls, so the
      screen and the send loop cannot drift apart;
    - **the clock** — an approved draft whose follow-up is simply not due yet is not blocked, it
      is waiting, and saying "blocked" about it would send somebody looking for a fault that is
      not there.

    Returns `None` when nothing is wrong, so the UI draws nothing. A panel that appears only when
    there is something to say is one people read.
    """
    kind = _AWAITING_KIND.get(lead.state)
    if kind is None:
        # A terminal lead, or one still being researched or drafted. Neither is stuck in a way
        # the send loop could explain, and the state itself already says so.
        return None

    # A draft has to exist and be approved before any of this is the lead's problem.
    approved = await session.scalar(
        select(Draft.id)
        .where(
            Draft.org_id == user.org_id,
            Draft.lead_id == lead.id,
            Draft.kind == kind,
            Draft.status == "approved",
        )
        .limit(1)
    )
    if approved is None:
        return None

    now = datetime.now(tz=UTC)
    if kind == "followup" and (lead.next_action_at is None or lead.next_action_at > now):
        # Due later. Waiting is not blocked.
        return None

    reason = await outbox.why_not_sendable(
        session, org_id=user.org_id, lead=lead, kind=kind, now=now
    )
    if reason is None:
        return None
    return {"kind": kind, "reason": reason}


@router.get("/leads/{lead_id}")
async def get_lead(lead_id: uuid.UUID, user: CurrentUserDep, session: SessionDep) -> dict[str, Any]:
    """One lead, with its bodies and its timeline. One lead's worth of exposure at a time."""
    lead = await session.get(Lead, lead_id)
    if lead is None or lead.org_id != user.org_id:
        # 404 rather than 403: confirming that an id exists in another org is itself a leak.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found.")

    research = await session.scalar(
        select(Research)
        .where(Research.org_id == user.org_id, Research.lead_id == lead.id)
        .order_by(Research.created_at.desc())
        .limit(1)
    )
    drafts = list(
        (
            await session.execute(
                select(Draft)
                .where(Draft.org_id == user.org_id, Draft.lead_id == lead.id)
                .order_by(Draft.created_at.desc())
                .limit(10)
            )
        ).scalars()
    )
    messages = list(
        (
            await session.execute(
                select(Message)
                .where(Message.org_id == user.org_id, Message.lead_id == lead.id)
                .order_by(Message.created_at)
                .limit(50)
            )
        ).scalars()
    )
    timeline = list(
        (
            await session.execute(
                select(Event)
                .where(Event.org_id == user.org_id, Event.lead_id == lead.id)
                .order_by(Event.at.desc())
                .limit(50)
            )
        ).scalars()
    )

    return {
        **lead_summary(lead),
        # `None` when nothing is wrong. The screen draws this only when there is something to
        # say, because a panel that is usually empty is a panel nobody reads.
        "send_block": await _send_block(session, user, lead),
        "notes": lead.notes,
        "linkedin_url": lead.linkedin_url,
        "company_url": lead.company_url,
        "research": {
            "hooks": list(research.hooks or []) if research else [],
            "confidence": research.confidence if research else 0.0,
            "thin": research.thin if research else True,
        },
        "drafts": [
            {
                "id": str(draft.id),
                "kind": draft.kind,
                "version": draft.version,
                "status": draft.status,
                "subject": draft.subject,
                "body": draft.body,
                "created_at": draft.created_at.isoformat(),
            }
            for draft in drafts
        ],
        "messages": [
            {
                "id": str(message.id),
                "direction": message.direction,
                "kind": message.kind,
                "status": message.status,
                "subject": message.subject,
                "body_text": message.body_text,
                "created_at": message.created_at.isoformat(),
            }
            for message in messages
        ],
        "timeline": [
            {
                "type": event.type,
                "at": event.at.isoformat(),
                "actor": event.actor,
                "data": event.data,
            }
            for event in timeline
        ],
    }


@router.post("/leads/{lead_id}/pause")
async def pause_lead(
    lead_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    """Stop this one lead progressing, without losing where it had got to (E8).

    **A flag, never a state.** Moving a paused lead into a `PAUSED` state would mean inventing a
    way back out of it, and the way back would have to guess what it was doing before. The flag
    leaves the state machine alone, so resuming puts the lead back exactly where it was.

    This is the missing third option between approving a draft and erasing a person: somebody
    mentions they are on leave, or a company is mid-acquisition, and you want this one to stop
    without affecting the campaign or losing the research.
    """
    return await _set_lead_paused(lead_id, user, session, paused=True)


@router.post("/leads/{lead_id}/resume")
async def resume_lead(
    lead_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    """Let a paused lead progress again, from wherever it was."""
    return await _set_lead_paused(lead_id, user, session, paused=False)


async def _set_lead_paused(
    lead_id: uuid.UUID, user: CurrentUserDep, session: SessionDep, *, paused: bool
) -> dict[str, Any]:
    lead = await session.get(Lead, lead_id)
    if lead is None or lead.org_id != user.org_id:
        # 404 rather than 403, as everywhere else: confirming an id exists in another org leaks.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found.")
    lead.paused = paused
    await record_event(
        session,
        org_id=user.org_id,
        campaign_id=lead.campaign_id,
        lead_id=lead.id,
        # `actor` is the *kind* of actor, not the identity: a person did this, and `actor_id`
        # says which one. Pausing a lead is a human judgement and the audit trail should show
        # that rather than attributing it to the system.
        actor="user",
        actor_id=user.email or user.user_id,
        type="lead.paused" if paused else "lead.resumed",
    )
    await session.commit()
    return {"lead_id": str(lead.id), "paused": lead.paused, "state": lead.state}


@router.get("/campaigns/{campaign_id}/activity")
async def campaign_activity(
    campaign_id: uuid.UUID,
    user: CurrentUserDep,
    session: SessionDep,
    days: Annotated[int, Query(ge=7, le=90)] = 30,
) -> dict[str, Any]:
    """Sends and replies per day, for the campaign screen's chart.

    Every number on that screen is a snapshot: 1 reply tells you nothing about whether this
    campaign is working, only that it once did. A shape answers the question the totals cannot
    -- is this accelerating, did it stall last Tuesday, is the follow-up doing anything.

    **Bucketed in the campaign's own timezone**, not UTC. A send at 23:40 IST belongs to that
    operator's day; bucketing by UTC would move a sixth of India's working hours into the
    previous day's bar and nobody would ever notice it was wrong.

    Days with nothing in them are returned as zeros rather than omitted. A sparse series is a
    chart with invisible gaps -- a quiet week should *look* like a quiet week.
    """
    campaign = await _owned_campaign(session, user, campaign_id)
    settings = _settings_or_defaults(campaign)
    zone = settings.zone

    now = datetime.now(tz=UTC)
    start_local = (now.astimezone(zone) - timedelta(days=days - 1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    start = start_local.astimezone(UTC)

    # `date_trunc` with a timezone argument does the conversion in the database, so the bucket
    # boundaries are the operator's midnights rather than the server's.
    bucket = func.date_trunc("day", func.timezone(str(settings.timezone), Message.created_at))

    rows = (
        await session.execute(
            select(
                bucket.label("day"),
                Message.direction,
                func.count().label("total"),
            )
            .join(Lead, Lead.id == Message.lead_id)
            .where(
                Message.org_id == user.org_id,
                Lead.campaign_id == campaign_id,
                Message.created_at >= start,
                Message.status.in_(("sent", "sending", "received")),
            )
            .group_by(bucket, Message.direction)
        )
    ).all()

    sent: dict[str, int] = {}
    received: dict[str, int] = {}
    for day, direction, total in rows:
        key = day.date().isoformat()
        (sent if direction == "out" else received)[key] = int(total)

    series = []
    for offset in range(days):
        key = (start_local + timedelta(days=offset)).date().isoformat()
        series.append({"day": key, "sent": sent.get(key, 0), "replies": received.get(key, 0)})

    return {"days": days, "timezone": str(settings.timezone), "series": series}


@router.get("/campaigns/{campaign_id}/stats")
async def campaign_stats(
    campaign_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    """What this campaign has actually done — counted from the record, not the current state.

    **This is issue NEW-3.** The prototype counted `emails_sent` as the number of leads whose
    *current* status was `EMAIL_SENT`, so every lead that then replied or booked a meeting
    silently decremented it. The better a campaign did, the worse its headline number looked,
    and nobody could tell whether sending had stalled or simply succeeded.

    A count of things that happened has to come from the record of what happened. So:

    - `emails_sent` counts **messages**, not leads. Two sends to one person are two emails, and
      a `failed` or `sending` row is neither.
    - `replied`, `bounced` and `opted_out` count leads that **ever reached** that state, read
      from the append-only `events` table. A lead that replied and later booked a meeting is
      still a reply that happened.
    - `by_state` is the only figure that is a snapshot, and it is labelled as one: it answers
      "what is in flight right now", which is a different question.
    """
    await _owned_campaign(session, user, campaign_id)

    sent = await session.scalar(
        select(func.count())
        .select_from(Message)
        .join(Lead, Lead.id == Message.lead_id)
        .where(
            Message.org_id == user.org_id,
            Lead.campaign_id == campaign_id,
            Message.direction == "out",
            Message.status == "sent",
        )
    )
    leads_emailed = await session.scalar(
        select(func.count(func.distinct(Message.lead_id)))
        .select_from(Message)
        .join(Lead, Lead.id == Message.lead_id)
        .where(
            Message.org_id == user.org_id,
            Lead.campaign_id == campaign_id,
            Message.direction == "out",
            Message.status == "sent",
        )
    )

    async def ever_reached(state: str) -> int:
        """Leads that passed through a state at any point, from the audit trail."""
        return int(
            await session.scalar(
                select(func.count(func.distinct(Event.lead_id))).where(
                    Event.org_id == user.org_id,
                    Event.campaign_id == campaign_id,
                    Event.type == "lead.state_changed",
                    Event.to_state == state,
                )
            )
            or 0
        )

    return {
        "leads_total": int(
            await session.scalar(
                select(func.count())
                .select_from(Lead)
                .where(Lead.org_id == user.org_id, Lead.campaign_id == campaign_id)
            )
            or 0
        ),
        "emails_sent": int(sent or 0),
        "leads_emailed": int(leads_emailed or 0),
        "replied": await ever_reached("REPLIED"),
        "bounced": await ever_reached("BOUNCED"),
        "opted_out": await ever_reached("OPTED_OUT"),
        # Set only by a human click or a booking webhook, never inferred from a positive reply,
        # so the current state is the right source for this one.
        "meetings_booked": await ever_reached("MEETING_BOOKED"),
        "by_state": await _state_counts(session, user, campaign_id),
    }


async def _owned_campaign(
    session: SessionDep, user: CurrentUserDep, campaign_id: uuid.UUID
) -> Campaign:
    campaign = await session.get(Campaign, campaign_id)
    if campaign is None or campaign.org_id != user.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found.")
    return campaign


async def _state_counts(
    session: SessionDep, user: CurrentUserDep, campaign_id: uuid.UUID
) -> dict[str, int]:
    from sqlalchemy import func

    rows = await session.execute(
        select(Lead.state, func.count())
        .where(Lead.org_id == user.org_id, Lead.campaign_id == campaign_id)
        .group_by(Lead.state)
    )
    return {state: count for state, count in rows.all()}


@router.delete("/leads/{lead_id}", status_code=status.HTTP_200_OK)
async def erase_lead_endpoint(
    lead_id: uuid.UUID,
    session: SessionDep,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
    keep_suppressed: Annotated[bool, Query()] = True,
) -> dict[str, Any]:
    """Erase one lead and everything personal attached to it (§17, issue D6).

    This is the data-subject request route, and it is a real delete rather than a flag: the
    lead, its drafts, its messages, its research and its events all go.

    **`keep_suppressed` defaults to true and should almost always stay true.** It leaves a
    hashed suppression behind so the address stays unreachable without being stored. Without
    it, erasing somebody who had opted out makes them contactable again on the next import of
    the same sheet — a privacy request producing the exact harm it was meant to prevent.

    Restricted to `admin` and above. It is the one irreversible action in the API, and a
    reviewer who may approve drafts has no reason to need it.
    """
    ctx = OrgContext(org_id=user.org_id, actor_id=user.email or user.user_id)
    try:
        result = await erase_lead(session, ctx, lead_id, keep_suppressed=keep_suppressed)
    except LookupError as exc:
        # 404 rather than 403, as everywhere else: confirming an id exists elsewhere is a leak.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lead not found.") from exc

    return {
        "erased": True,
        "lead_id": str(result.lead_id),
        "rows_removed": result.rows,
        "detail": {
            "drafts": result.drafts,
            "messages": result.messages,
            "research": result.research,
            "events": result.events,
        },
        "suppression_kept": result.suppression_kept,
    }


@router.get("/mailboxes")
async def list_mailboxes(session: SessionDep, user: CurrentUserDep) -> dict[str, Any]:
    """Every sending account this workspace holds, with whether each one actually works.

    **The question this answers is "which address shall this campaign send from?"** It had no
    answer: a mailbox could only be created, never listed, so the New campaign form asked for an
    address every time and quietly made a second row for anybody who meant the account they had
    already connected. The data model always allowed one workspace to hold several and a campaign
    to pick one -- `campaigns.mailbox_id` and `PATCH /campaigns/{id}` have accepted it since
    Phase 2 -- and nothing produced the list in between. The signature defect once more.

    Connection state travels with each row rather than being fetched per mailbox afterwards,
    because the choice is meaningless without it: an address that cannot authenticate is not an
    option, it is a thing to fix, and a picker that presents the two identically is a picker that
    sends somebody down a dead end.

    **Non-networked.** `grant_status` is arithmetic over a stored column and nothing here calls
    Google -- this is a `GET`, and a read path that mints tokens is one anybody can fire by
    pressing F5.
    """
    mailboxes = (
        await session.scalars(
            select(Mailbox).where(Mailbox.org_id == user.org_id).order_by(Mailbox.created_at)
        )
    ).all()
    if not mailboxes:
        return {"mailboxes": []}

    ids = [mailbox.id for mailbox in mailboxes]
    credentials = {
        credential.mailbox_id: credential
        for credential in (
            await session.scalars(select(MailCredential).where(MailCredential.mailbox_id.in_(ids)))
        ).all()
    }
    # One grouped query rather than one per mailbox: "is this address in use?" decides whether
    # changing a campaign's sender is a quiet edit or a thing to warn about.
    in_use = dict(
        (
            await session.execute(
                select(Campaign.mailbox_id, func.count())
                .where(Campaign.org_id == user.org_id, Campaign.mailbox_id.in_(ids))
                .group_by(Campaign.mailbox_id)
            )
        ).all()
    )

    rows: list[dict[str, Any]] = []
    for mailbox in mailboxes:
        credential = credentials.get(mailbox.id)
        grant = grant_status(credential)
        # **One answer, three views of it.** These were computed separately and disagreed: a
        # lapsed grant carries no `invalid_reason`, so `connected` was true and `usable` was
        # true beside a `days_left` of 0 and an `expiry_notice` saying it had expired. One row
        # contradicting itself in three fields is worse than any of them being wrong alone,
        # because whoever reads it believes the reassuring one.
        reason = await unavailable_reason(session, mailbox=mailbox)
        rows.append(
            {
                "id": str(mailbox.id),
                "from_name": mailbox.from_name,
                "from_email": mailbox.from_email,
                "daily_cap": mailbox.daily_cap,
                "paused": mailbox.paused,
                "pause_reason": mailbox.pause_reason,
                "connected": credential is not None and reason is None,
                "needs_reconnect": credential is not None and reason is not None,
                "account_email": credential.account_email if credential else None,
                "days_left": grant.days_left,
                "expiry_notice": grant.notice,
                # Never `invalid_reason` verbatim: it can quote a provider's reply, and this
                # travels to a browser and into screenshots.
                "usable": reason is None,
                "campaigns": int(in_use.get(mailbox.id, 0)),
            }
        )
    return {"mailboxes": rows}


@router.post("/mailboxes", status_code=status.HTTP_201_CREATED)
async def create_mailbox(
    session: SessionDep,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
    payload: Annotated[dict[str, Any], Body()],
    response: Response,
) -> dict[str, Any]:
    """Register the mailbox a campaign sends from.

    **No credentials are stored here.** `secret_ref` names which set of SMTP/IMAP credentials in
    the environment to use, and the credentials themselves stay in `.env` where the operator put
    them. A mailbox row is the *policy* — who it is from, how fast it may send, whether it is
    paused — not the login.

    `from_email` should match the authenticated SMTP account: it is what recipients see and what
    SPF, DKIM and DMARC are published for.
    """
    from_name = str(payload.get("from_name") or "").strip()
    from_email = str(payload.get("from_email") or "").strip().lower()
    if not from_name or not from_email:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "from_name and from_email are both required."
        )
    if "@" not in from_email:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "from_email is not an address.")

    # `payload.get("daily_cap") or 100` would turn an explicit 0 into 100 and accept it, because
    # 0 is falsy — and the database's `daily_cap > 0` check would then never be the thing that
    # caught it. Absent means "use the default"; present means "use exactly this".
    raw_cap = payload.get("daily_cap")
    try:
        daily_cap = 100 if raw_cap is None else int(raw_cap)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "daily_cap must be a whole number."
        ) from exc
    if daily_cap < 1:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "daily_cap must be positive.")

    # **Idempotent on the address, which is the mailbox's identity.** `uq_mailboxes_org_from_email`
    # already said two rows cannot share an address within an org; this route did not, so the
    # second attempt reached the database and came back as a 500. The New campaign form posts a
    # mailbox before the campaign, so anybody creating a second campaign from the same address
    # hit it -- and because an unhandled 500 is produced above the CORS middleware, the browser
    # could not read the reply and reported the backend as unreachable instead.
    #
    # Returning the existing row rather than refusing: there is nothing else to create. The
    # address *is* the thing, and a 409 would only make the caller ask for the id it already
    # described. `created` says which happened, so a caller that cares can tell.
    existing = await session.scalar(
        select(Mailbox).where(Mailbox.org_id == user.org_id, Mailbox.from_email == from_email)
    )
    if existing is not None:
        response.status_code = status.HTTP_200_OK
        return _mailbox_summary(existing, created=False)

    mailbox = Mailbox(
        org_id=user.org_id,
        from_name=from_name,
        from_email=from_email,
        reply_to=str(payload.get("reply_to") or "").strip().lower() or from_email,
        secret_ref=str(payload.get("secret_ref") or "default"),
        daily_cap=daily_cap,
        paused=False,
    )
    session.add(mailbox)
    await session.commit()
    return _mailbox_summary(mailbox, created=True)


def _mailbox_summary(mailbox: Mailbox, *, created: bool) -> dict[str, Any]:
    return {
        "id": str(mailbox.id),
        "from_name": mailbox.from_name,
        "from_email": mailbox.from_email,
        "daily_cap": mailbox.daily_cap,
        "created": created,
    }


def _kind_settings(kind: str) -> dict[str, Any]:
    """The settings a campaign of this kind starts with.

    Only the values that actually differ. Everything else comes from `CampaignSettings`'
    defaults, which stay the single definition of what a campaign setting means -- this chooses
    among them, it does not add a second set.
    """
    defaults = defaults_for(kind)
    return {"daily_cap": defaults.daily_cap, "max_followups": defaults.max_followups}


def _refuse_if_undraftable(sender: Any) -> None:
    """Refuse a research campaign whose sender a model could not write from.

    Takes the *sender* rather than a `Persona`, because the requirements differ by kind and only
    the sender knows which it is: an agency must name itself and its offer, a candidate must list
    at least one thing they have actually done. Asking a job seeker to name their agency is
    ADR-013's bug, and it would come straight back if this took the compiled persona.

    The fields are reported with *why each one matters*, not merely named. "agency_name is
    required" sends somebody back to a form to type anything that passes; "name the company you
    are writing on behalf of -- it signs the email" tells them what the field is for, and a
    persona filled in to get past a validator is a persona the drafter will quote.
    """
    missing = sender.missing_for_drafting()
    if not missing:
        return
    raise HTTPException(
        status.HTTP_422_UNPROCESSABLE_ENTITY,
        {
            "message": (
                "A research campaign asks a model to write each email, so it needs to know who "
                "it is writing for."
            ),
            "errors": [{"field": f"persona.{field}", "message": why} for field, why in missing],
        },
    )


def _templates_or_422(raw: Any, *, mode: str) -> dict[str, Any]:
    """Validate a `template`-mode campaign's fixed emails, or refuse the campaign.

    A `research`-mode campaign carries `{}`: storing templates it will never render would leave
    two sources of truth for what the email says, and the mode is the one that decides.

    `template` mode without templates is refused outright rather than created empty. An empty
    one looks healthy -- a campaign in `draft`, a mailbox attached, leads imported -- and then
    drafts nothing, which is this project's most repeated failure and the one hardest to see
    from outside.
    """
    if mode != "template":
        if raw:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "templates only apply to a campaign in 'template' mode.",
            )
        return {}

    if not raw:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            {
                "message": "A template-mode campaign needs its emails.",
                "errors": [
                    {
                        "field": "templates.initial",
                        "message": "write the first email, with merge fields like "
                        "{{first_name}} where each lead's own details go",
                    }
                ],
            },
        )

    try:
        validated = CampaignTemplates.model_validate(raw)
    except ValidationError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            {
                "message": "The templates are not valid.",
                "errors": _field_errors(exc, fallback="templates"),
            },
        ) from exc
    return validated.model_dump(mode="json")


@router.post("/campaigns", status_code=status.HTTP_201_CREATED)
async def create_campaign(
    session: SessionDep,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
    payload: Annotated[dict[str, Any], Body()],
) -> dict[str, Any]:
    """Create a campaign, with its sender persona.

    **The persona is validated here, not at drafting time.** It is the list of things a draft is
    allowed to assert about us — everything else must come from cited research about the
    recipient (hard rule 6). A malformed persona discovered while generating would either block
    the lead or, worse, quietly produce a weaker draft, so it is rejected at the door.

    A campaign starts `draft` and paused-by-omission: it has no mailbox until one is attached,
    and `status` only becomes `running` when somebody says so. Nothing is sent as a side effect
    of creating anything.
    """
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "name is required.")

    mode = str(payload.get("mode") or "research").strip().lower()
    if mode not in ("research", "template"):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "mode must be 'research' (research the company and draft with a model) or "
            "'template' (render your own text with merge fields).",
        )

    # What the campaign is *for*. Orthogonal to `mode`: four combinations, one pipeline.
    kind = str(payload.get("kind") or "outreach").strip().lower()
    if kind not in {k.value for k in KINDS}:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "kind must be 'outreach' (an agency or team selling) or 'job_hunt' (a candidate "
            "looking for work).",
        )

    persona_in = payload.get("persona") or {}
    try:
        # The kind decides which schema applies: today's `Persona` for outreach, a
        # `CandidateProfile` for a job hunt -- which compiles into the same `Persona`, so
        # nothing downstream has to know either exists.
        sender = load_sender(persona_in, kind=kind)
        persona = sender if isinstance(sender, Persona) else sender.persona
    except ValidationError as exc:
        # The field errors are returned: this is the owner's own form, and "persona is invalid"
        # with no indication of which field would make it unusable.
        #
        # Only `loc`, `msg` and `type` are passed on. Pydantic's raw error dicts carry a `ctx`
        # holding the original exception *object*, which is not JSON-serialisable — returning
        # them whole turned a 422 into a 500, hiding the very message the caller needed.
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            {
                "message": "The persona is not valid.",
                "errors": _field_errors(exc, fallback="persona"),
            },
        ) from exc

    # **Checked here rather than in the model.** A model validator would apply the same rule
    # to every persona that exists, including a `template`-mode campaign's -- which never calls
    # a model and may legitimately have no agency and no offer, because somebody job-hunting has
    # neither. The requirement belongs to the drafter that has it (ADR-013).
    if mode == "research":
        _refuse_if_undraftable(sender)

    mailbox_id: uuid.UUID | None = None
    if raw_mailbox := payload.get("mailbox_id"):
        try:
            mailbox_id = uuid.UUID(str(raw_mailbox))
        except ValueError as exc:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, "mailbox_id is not a uuid."
            ) from exc
        owned = await session.scalar(
            select(Mailbox.id).where(Mailbox.id == mailbox_id, Mailbox.org_id == user.org_id)
        )
        if owned is None:
            # 404, as everywhere: a mailbox in another org must look like one that is not there.
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Mailbox not found.")

    # Validated at the door for the same reason as the persona, and with more force: a
    # template-mode campaign has no model to fall back on, so a template discovered to be
    # malformed at drafting time is a campaign that silently drafts nothing at all.
    templates = _templates_or_422(payload.get("templates"), mode=mode)

    campaign = Campaign(
        org_id=user.org_id,
        name=name,
        status="draft",
        mode=mode,
        mailbox_id=mailbox_id,
        kind=kind,
        # Stored as given, so a candidate profile round-trips as a candidate profile. The
        # compiled persona is a read-time view, never what is written back.
        persona=(
            persona.model_dump(mode="json")
            if isinstance(sender, Persona)
            else CandidateProfile.model_validate(persona_in).model_dump(mode="json")
        ),
        # The kind's defaults underneath whatever the caller sent, so a job hunt starts at 25
        # a day without anybody having to know to ask for it -- and an explicit value still
        # wins, because these are defaults rather than a second place caps are decided.
        settings={**_kind_settings(kind), **dict(payload.get("settings") or {})},
        templates=templates,
        paused=False,
    )
    session.add(campaign)
    await session.commit()
    return campaign_summary(campaign)


@router.patch("/campaigns/{campaign_id}")
async def update_campaign(
    campaign_id: uuid.UUID,
    session: SessionDep,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
    payload: Annotated[dict[str, Any], Body()],
) -> dict[str, Any]:
    """Change a campaign's name, status, pause flag, mailbox, persona or sending rules.

    **Attaching a mailbox after the fact is the reason this exists.** Creation allowed a campaign
    with no mailbox, and nothing could add one afterwards — so a campaign created without one
    could never send and could never be repaired, only abandoned.

    `status` is not a free field: `running` is what lets the send loop consider this campaign's
    leads, so it is set deliberately and never as a side effect of editing a name.

    `settings` is validated through `CampaignSettings` and merged into what is already stored.
    **`SEND_MODE` is not among them and cannot be set here or anywhere else in the API** -- it
    comes from the environment and is checked in one function (hard rule 1). `GET
    /admin/sending-config` reports it; nothing changes it.
    """
    campaign = await session.get(Campaign, campaign_id)
    if campaign is None or campaign.org_id != user.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Campaign not found.")

    if "name" in payload:
        name = str(payload["name"] or "").strip()
        if not name:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "name cannot be empty.")
        campaign.name = name

    if "status" in payload:
        new_status = str(payload["status"] or "").strip()
        if new_status not in CAMPAIGN_STATUSES:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                f"status must be one of: {', '.join(CAMPAIGN_STATUSES)}.",
            )
        campaign.status = new_status

    if "paused" in payload:
        campaign.paused = bool(payload["paused"])

    if "mailbox_id" in payload:
        raw = payload["mailbox_id"]
        if raw in (None, ""):
            campaign.mailbox_id = None
        else:
            try:
                mailbox_id = uuid.UUID(str(raw))
            except ValueError as exc:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_ENTITY, "mailbox_id is not a uuid."
                ) from exc
            owned = await session.scalar(
                select(Mailbox.id).where(Mailbox.id == mailbox_id, Mailbox.org_id == user.org_id)
            )
            if owned is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Mailbox not found.")
            campaign.mailbox_id = mailbox_id

    if "templates" in payload:
        # Editing the template changes what every *future* draft says and nothing about a draft
        # already written -- drafts are rows, never regenerated behind a reviewer's back. An
        # operator who wants the new wording rejects the old drafts, which already regenerates
        # them.
        campaign.templates = _templates_or_422(payload["templates"], mode=campaign.mode)

    if "persona" in payload:
        try:
            replacement = sender_for(payload["persona"], campaign.kind)
            if campaign.mode == "research":
                _refuse_if_undraftable(replacement)
            # `model_dump` on the adapter reaches the compiled persona, which is not what was
            # sent and would lose the candidate's own fields. The profile is what is stored.
            stored = replacement.profile if hasattr(replacement, "profile") else replacement
            incoming = stored.model_dump(mode="json")
            # **Only the owner rewrites what the emails may claim** (ADR-104). The persona is the
            # list of things a draft is allowed to assert about the sender (hard rule 6), so an
            # admin, who can pause and tune a campaign, cannot change it. The one exception keeps
            # ADR-097: the booking link alone stays an admin's to fix, because it was reachable
            # by admins before and a wrong one sends people to a page that books nothing.
            if user.role != "owner" and _persona_fields_changed(
                campaign.persona, incoming, campaign.kind
            ) - {"booking_url"}:
                raise HTTPException(
                    status.HTTP_403_FORBIDDEN,
                    "Only the workspace owner can edit a campaign's sender persona.",
                )
            campaign.persona = incoming
        except ValidationError as exc:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                {
                    "message": "The persona is not valid.",
                    "errors": _field_errors(exc, fallback="persona"),
                },
            ) from exc

    if "settings" in payload:
        # **Validated here so the worker never has to cope with an unreadable row.** `SendLoop`
        # parses `campaigns.settings` on every cycle; until this route existed the only way to
        # change a send window was raw SQL, and one `UPDATE` that put weekday *names* in
        # `send_days` stopped sending for every mailbox with the reason visible only as a
        # traceback in the worker log.
        #
        # **Merged, not replaced.** A form that posts one field must not reset the rest to
        # their defaults -- silently narrowing a send window is exactly the kind of change
        # nobody notices until mail stops going out.
        incoming = payload["settings"]
        if not isinstance(incoming, dict):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "settings must be an object.")
        merged = {**(campaign.settings or {}), **incoming}
        try:
            validated = CampaignSettings.model_validate(merged)
        except ValidationError as exc:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                {
                    "message": "These settings are not valid.",
                    "errors": _field_errors(exc, fallback="settings"),
                },
            ) from exc
        # Stored fully rendered, so the row is always complete and always parseable. `SEND_MODE`
        # is not in this model and cannot arrive this way: an unknown key is rejected by
        # `extra="forbid"` above.
        campaign.settings = validated.model_dump(mode="json")

    await session.commit()
    return campaign_summary(campaign)


@router.delete("/campaigns/{campaign_id}")
async def delete_campaign(
    campaign_id: uuid.UUID,
    session: SessionDep,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
    force: Annotated[bool, Query()] = False,
) -> dict[str, Any]:
    """Delete a campaign.

    **A campaign that has sent anything is archived instead of deleted, unless `force`.** Its
    messages are the record of what left the building, and its leads' suppressions and opt-outs
    hang off that history. Quietly destroying it to tidy a list would erase the evidence that
    somebody was contacted — and, worse, the reason they must not be contacted again.

    An untouched campaign — created by mistake, or to try the form — is simply deleted, together
    with any leads that never went anywhere.

    `force=true` deletes regardless, and each lead goes through the erasure path, so every
    opted-out address is preserved as a hash. That is the one way this is safe to allow.
    """
    campaign = await session.get(Campaign, campaign_id)
    if campaign is None or campaign.org_id != user.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Campaign not found.")

    sent = await session.scalar(
        select(func.count())
        .select_from(Message)
        .join(Lead, Message.lead_id == Lead.id)
        .where(Lead.campaign_id == campaign_id, Message.direction == "out")
    )
    sent = int(sent or 0)

    if sent and not force:
        campaign.status = "archived"
        campaign.paused = True
        await session.commit()
        return {
            "deleted": False,
            "archived": True,
            "messages_sent": sent,
            "detail": (
                f"This campaign has sent {sent} message(s), so it was archived rather than "
                "deleted: its history is the record of who was contacted. Pass force=true to "
                "delete it anyway — every lead is erased through the privacy path, so opt-outs "
                "survive as hashes."
            ),
        }

    ctx = OrgContext(org_id=user.org_id, actor_id=user.email or user.user_id)
    lead_ids = list(
        (await session.execute(select(Lead.id).where(Lead.campaign_id == campaign_id))).scalars()
    )
    for lead_id in lead_ids:
        # Through the erasure path, not a bare delete: it is what preserves the hashed
        # suppression for anyone who had opted out.
        await erase_lead(session, ctx, lead_id)

    await session.delete(campaign)
    await session.commit()
    return {"deleted": True, "archived": False, "leads_erased": len(lead_ids)}


# --------------------------------------------------------------------------------------
# The campaign's attachment
#
# One file per campaign, carried by the emails that campaign sends. It is a campaign-level
# thing rather than a per-email one because that is what it is for: the same deck, the same
# one-pager, the same CV, going to everybody on the list. A reviewer can still untick it for
# one draft -- `PATCH /review/drafts/{id}/attach` -- and that decision outlives a regeneration.
#
# **Admin-only to upload or remove.** Whatever is here goes out over the org's own domain to
# every recipient of the campaign, which makes it closer to changing the sending rules than to
# editing a draft. Reading the metadata is open to anyone who can see the campaign, because a
# reviewer deciding whether to untick the box has to know what the box means.
# --------------------------------------------------------------------------------------


@router.get("/campaigns/{campaign_id}/attachment")
async def get_attachment(
    campaign_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    """What this campaign attaches, if anything. Never returns the bytes."""
    await _owned_campaign(session, user, campaign_id)
    info = await attachment_store.describe(session, user.ctx, campaign_id=campaign_id)
    return {"attachment": info.as_json() if info else None, "max_bytes": MAX_BYTES}


@router.put(
    "/campaigns/{campaign_id}/attachment",
    dependencies=[Depends(require_role("admin"))],
)
async def put_attachment(
    campaign_id: uuid.UUID,
    user: CurrentUserDep,
    session: SessionDep,
    file: Annotated[UploadFile, File()],
) -> dict[str, Any]:
    """Upload or replace the campaign's attachment.

    `PUT` rather than `POST` because there is exactly one, and uploading twice leaves one file
    rather than two -- the method should say so.

    The size is checked twice: once here against the bytes actually read, and once by
    `check_attachment`. This one exists because a request body that is already in memory has
    already cost us the memory, and the limit is small enough that reading it is cheap. The
    check constraint on the table is the third, and is the one that cannot be bypassed by a
    future caller that forgets the first two.
    """
    campaign = await _owned_campaign(session, user, campaign_id)
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"The file is larger than {MAX_BYTES // (1024 * 1024)} MB.",
        )

    try:
        checked = check_attachment(file.filename or "", data)
    except AttachmentRejected as exc:
        # The operator sees this verbatim, so `app/domain/attachment.py` writes these messages
        # to be read by a person rather than parsed by a caller.
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    info = await attachment_store.put(
        session,
        user.ctx,
        campaign_id=campaign.id,
        checked=checked,
        uploaded_by=user.email or user.user_id,
    )
    await record_event(
        session,
        org_id=user.org_id,
        campaign_id=campaign.id,
        type="campaign.attachment_set",
        actor="user",
        actor_id=user.email or user.user_id,
        data={
            "filename": info.filename,
            "size_bytes": info.size_bytes,
            # The digest, not the contents. Enough to prove later which file went out.
            "sha256": info.sha256,
        },
    )
    await session.commit()
    return {"attachment": info.as_json()}


@router.delete(
    "/campaigns/{campaign_id}/attachment",
    dependencies=[Depends(require_role("admin"))],
)
async def delete_attachment(
    campaign_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    """Remove the campaign's attachment.

    Emails already sent are untouched -- they carried the file and that is a fact about the
    past. Drafts waiting for review simply go out without it; refusing to send them would be
    the system breaking a campaign over an absent nicety.
    """
    removed = await attachment_store.remove(session, user.ctx, campaign_id=campaign_id)
    if removed:
        await record_event(
            session,
            org_id=user.org_id,
            campaign_id=campaign_id,
            type="campaign.attachment_cleared",
            actor="user",
            actor_id=user.email or user.user_id,
        )
    await session.commit()
    return {"removed": removed}


@router.put(
    "/campaigns/{campaign_id}/schedule",
    dependencies=[Depends(require_role("admin"))],
)
async def set_schedule(
    campaign_id: uuid.UUID,
    user: CurrentUserDep,
    session: SessionDep,
    starts_at: Annotated[datetime | None, Body(embed=True)] = None,
    ends_at: Annotated[datetime | None, Body(embed=True)] = None,
) -> dict[str, Any]:
    """Set or clear when this campaign starts and stops.

    Both `null` clears the schedule, which returns the campaign to being started and stopped by
    hand. That is the only way out, and it is deliberately the same call: a "clear" button that
    posted to a different route would be a second place for this rule to live.

    **The status moves straight away rather than waiting for the worker.** The `Scheduler` would
    pick it up within a minute anyway, but a screen that still says `running` after somebody set
    an end date in the past reads as the save having failed.
    """
    campaign = await _owned_campaign(session, user, campaign_id)

    if starts_at is not None and ends_at is not None and ends_at <= starts_at:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The end has to be after the start.",
        )

    campaign.starts_at = _as_utc(starts_at)
    campaign.ends_at = _as_utc(ends_at)

    now = datetime.now(tz=UTC)
    target = scheduled_status(
        status=campaign.status,
        starts_at=campaign.starts_at,
        ends_at=campaign.ends_at,
        now=now,
    )
    if target != campaign.status:
        was = campaign.status
        campaign.status = target
        await record_event(
            session,
            org_id=user.org_id,
            campaign_id=campaign.id,
            type="campaign.schedule_moved",
            actor="user",
            actor_id=user.email or user.user_id,
            data={"from": was, "to": target},
        )

    await record_event(
        session,
        org_id=user.org_id,
        campaign_id=campaign.id,
        type="campaign.schedule_set",
        actor="user",
        actor_id=user.email or user.user_id,
        data={
            "starts_at": campaign.starts_at.isoformat() if campaign.starts_at else None,
            "ends_at": campaign.ends_at.isoformat() if campaign.ends_at else None,
        },
    )
    await session.commit()
    return campaign_summary(campaign)


@router.get("/campaigns/{campaign_id}/mailboxes")
async def list_pool(
    campaign_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    """Every mailbox this campaign may send from, with its share and whether it can send.

    **Non-networked**, like `GET /mailboxes` and for the same reason: a refresh of this screen
    would otherwise mint an OAuth token per member.
    """
    campaign = await _owned_campaign(session, user, campaign_id)
    members = await pool.pool_for(session, org_id=user.org_id, campaign=campaign)

    rows: list[dict[str, Any]] = []
    for member in members:
        mailbox = await session.get(Mailbox, member.mailbox_id)
        if mailbox is None:
            continue
        reason = await unavailable_reason(session, mailbox=mailbox)
        rows.append(
            {
                "mailbox_id": str(member.mailbox_id),
                "from_email": mailbox.from_email,
                "weight": member.weight,
                # Which one detaching the campaign's mailbox would remove. Presenting the pool
                # as a flat list would make "remove" look equally safe for all of them.
                "primary": member.primary,
                # The reason itself is deliberately not echoed anywhere a provider's words could
                # travel into a screenshot; `usable` is the answer a picker needs.
                "usable": reason is None,
                "paused": mailbox.paused,
            }
        )

    return {
        "mailboxes": rows,
        "note": (
            "A campaign spreads its sends across these mailboxes in proportion to their "
            "weights. The daily cap stays on each mailbox: a pool shares the work out, it does "
            "not raise anybody's limit. Once a lead has been emailed from one of them, every "
            "later message to that person comes from the same address."
        ),
    }


@router.put("/campaigns/{campaign_id}/mailboxes/{mailbox_id}")
async def set_pool_member(
    campaign_id: uuid.UUID,
    mailbox_id: uuid.UUID,
    session: SessionDep,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
    weight: Annotated[int, Body(embed=True)] = pool.DEFAULT_WEIGHT,
) -> dict[str, Any]:
    """Add a mailbox to the pool, or change its share. Admin, because it changes who sends.

    A row for the campaign's **primary** mailbox is allowed and is how its weight is set to
    anything but 1 -- `pool.pool_for` treats the primary as a member whether or not a row exists,
    so adding one here changes its share rather than its membership.
    """
    campaign = await _owned_campaign(session, user, campaign_id)
    if not MIN_MAILBOX_WEIGHT <= weight <= MAX_MAILBOX_WEIGHT:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"A weight is between {MIN_MAILBOX_WEIGHT} and {MAX_MAILBOX_WEIGHT}. "
                "It is a share relative to the other mailboxes, not a daily limit."
            ),
        )
    mailbox = await session.scalar(
        select(Mailbox).where(Mailbox.id == mailbox_id, Mailbox.org_id == user.org_id)
    )
    if mailbox is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mailbox not found.")

    row = await session.scalar(
        select(CampaignMailbox).where(
            CampaignMailbox.org_id == user.org_id,
            CampaignMailbox.campaign_id == campaign.id,
            CampaignMailbox.mailbox_id == mailbox_id,
        )
    )
    if row is None:
        row = CampaignMailbox(
            org_id=user.org_id, campaign_id=campaign.id, mailbox_id=mailbox_id, weight=weight
        )
        session.add(row)
    else:
        row.weight = weight

    await record_event(
        session,
        org_id=user.org_id,
        campaign_id=campaign.id,
        type="campaign.pool_member_set",
        actor="user",
        actor_id=user.email or user.user_id,
        data={"mailbox_id": str(mailbox_id), "weight": weight},
    )
    await session.commit()
    return {"mailbox_id": str(mailbox_id), "weight": weight}


@router.delete("/campaigns/{campaign_id}/mailboxes/{mailbox_id}")
async def remove_pool_member(
    campaign_id: uuid.UUID,
    mailbox_id: uuid.UUID,
    session: SessionDep,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
) -> dict[str, Any]:
    """Take a mailbox out of the pool.

    **Leads already assigned to it keep it**, and that is the decision rather than an oversight.
    Reassigning them would send somebody's follow-up from an address their first email never
    came from, which is the exact failure the sticky sender exists to prevent -- and it would do
    it to the people furthest along in a conversation. Removing a mailbox stops it taking *new*
    leads; the threads it already owns finish on it.

    The campaign's primary mailbox cannot be removed here, because its membership comes from
    `campaigns.mailbox_id`. Changing that is `PATCH /campaigns/{id}`, which is where the screen
    can explain what it does.
    """
    campaign = await _owned_campaign(session, user, campaign_id)
    if campaign.mailbox_id == mailbox_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "This is the campaign's own mailbox. Point the campaign at a different one to "
                "change it; removing it here would leave the campaign with no sender."
            ),
        )

    row = await session.scalar(
        select(CampaignMailbox).where(
            CampaignMailbox.org_id == user.org_id,
            CampaignMailbox.campaign_id == campaign.id,
            CampaignMailbox.mailbox_id == mailbox_id,
        )
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="That mailbox is not in this pool."
        )
    await session.delete(row)
    assigned = await session.scalar(
        select(func.count())
        .select_from(Lead)
        .where(Lead.org_id == user.org_id, Lead.mailbox_id == mailbox_id)
    )
    await record_event(
        session,
        org_id=user.org_id,
        campaign_id=campaign.id,
        type="campaign.pool_member_removed",
        actor="user",
        actor_id=user.email or user.user_id,
        data={"mailbox_id": str(mailbox_id), "leads_still_assigned": int(assigned or 0)},
    )
    await session.commit()
    return {
        "removed": True,
        # Said rather than left to be discovered: this mailbox will keep sending for a while.
        "leads_still_assigned": int(assigned or 0),
        "note": (
            "No new leads will go to this mailbox. Conversations already started on it finish "
            "on it, because a follow-up from a new address breaks the thread."
        ),
    }


def _as_utc(moment: datetime | None) -> datetime | None:
    """Store everything in UTC (the convention: `timestamptz`, UTC, converted only in
    `domain/scheduling`). A browser sends an offset; a naive value is read as UTC rather than
    guessed at, because guessing a timezone for a send window is how a campaign starts at the
    wrong hour."""
    if moment is None:
        return None
    return moment.astimezone(UTC) if moment.tzinfo else moment.replace(tzinfo=UTC)


# --------------------------------------------------------------------------- lead notes (S21.1)

_NOTE_MAX = 2000


def _validate_note_body(body: str) -> str:
    """Strip and validate a note body. Raises ValueError for empty or overlong text."""
    stripped = (body or "").strip()
    if not stripped:
        raise ValueError("Note body must not be empty.")
    if len(stripped) > _NOTE_MAX:
        raise ValueError(f"Note body must be {_NOTE_MAX} characters or fewer.")
    return stripped


@router.post("/leads/{lead_id}/notes", status_code=status.HTTP_201_CREATED)
async def create_lead_note(
    lead_id: uuid.UUID,
    user: CurrentUserDep,
    session: SessionDep,
    payload: Annotated[dict[str, Any], Body()],
) -> dict[str, Any]:
    """Leave a free-text note on a lead. Notes are immutable after creation (ADR-078)."""
    lead = await session.get(Lead, lead_id)
    if lead is None or lead.org_id != user.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found.")

    try:
        body = _validate_note_body(payload.get("body", ""))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    note = LeadNote(
        org_id=user.org_id,
        lead_id=lead_id,
        author_id=user.user_id,
        body=body,
    )
    session.add(note)
    await session.commit()
    await session.refresh(note)
    return {
        "id": str(note.id),
        "author_id": note.author_id,
        "body": note.body,
        "created_at": note.created_at.isoformat(),
    }


@router.get("/leads/{lead_id}/notes")
async def list_lead_notes(
    lead_id: uuid.UUID,
    user: CurrentUserDep,
    session: SessionDep,
) -> dict[str, Any]:
    """All notes for a lead, newest first."""
    lead = await session.get(Lead, lead_id)
    if lead is None or lead.org_id != user.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found.")

    rows = list(
        (
            await session.execute(
                select(LeadNote)
                .where(LeadNote.org_id == user.org_id, LeadNote.lead_id == lead_id)
                .order_by(LeadNote.created_at.desc())
            )
        ).scalars()
    )
    return {
        "notes": [
            {
                "id": str(n.id),
                "author_id": n.author_id,
                "body": n.body,
                "created_at": n.created_at.isoformat(),
            }
            for n in rows
        ]
    }


# --------------------------------------------------------------------------- the brief (S15.3)


@router.get("/leads/{lead_id}/brief")
async def get_brief(
    lead_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    """Five sections, every line carrying the thing that says so (ADR-052).

    **Deterministic, free and non-networked.** No model is called here, so a refresh costs one
    query set and cannot spend anybody's token budget -- the same rule that keeps `GET
    /mailboxes` from minting an OAuth token and a contact lookup from spending a credit on a
    page load. Improving the wording is a separate, explicit press.
    """
    lead = await session.get(Lead, lead_id)
    if lead is None or lead.org_id != user.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found.")

    built = await brief_build.build(session, user.ctx, lead=lead)
    return {**brief_build.as_dict(built), "refusals": []}


@router.post("/leads/{lead_id}/brief/phrasing")
async def phrase_brief(
    lead_id: uuid.UUID,
    user: CurrentUserDep,
    session: SessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    """Ask a model to tidy the wording of a brief, and refuse whatever it added.

    A press rather than a query parameter, because this spends a model call. What comes back is
    the same five sections with the same sources: a rewording that asserts a number or a named
    thing its own line does not is discarded and reported, and the deterministic sentence stands.
    """
    lead = await session.get(Lead, lead_id)
    if lead is None or lead.org_id != user.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found.")

    built = await brief_build.build(session, user.ctx, lead=lead)
    llm = build_router(settings, DbUsageStore(session, user.org_id))
    reworded, refusals = await brief_phrase.phrase(llm, built)
    return {**brief_build.as_dict(reworded), "refusals": refusals}


# ------------------------------------------------------------------ experiments (F13, ADR-053)


@router.get("/campaigns/{campaign_id}/experiment")
async def get_experiment(
    campaign_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    """The active experiment on a campaign, with each arm's *effective* share.

    Effective rather than the weight an operator typed, because the two are not the same number
    once the exploration floor is applied, and being surprised by that is how somebody concludes
    the allocator is broken.
    """
    campaign = await _campaign_or_404(session, user, campaign_id)
    experiment = await experiments.active_for(session, user.ctx, campaign_id=campaign.id)
    if experiment is None:
        return {
            "experiment": None,
            "exploration_floor": MIN_EXPLORATION_SHARE,
            "note": (
                "No experiment is running, so every message goes out with no arm recorded. "
                "That is the ordinary state: an experiment is worth starting when there is a "
                "question you would change the email over."
            ),
        }

    arms = experiments.arms_of(experiment)
    return {
        "experiment": {
            "id": str(experiment.id),
            "name": experiment.name,
            "exploration_share": experiment.exploration_share,
            "created_at": experiment.created_at.isoformat(),
            "arms": [
                {
                    **arm.model_dump(),
                    "effective_share": round(
                        effective_share(
                            arms, arm.variant, exploration_share=experiment.exploration_share
                        ),
                        4,
                    ),
                }
                for arm in arms
            ],
        },
        "exploration_floor": MIN_EXPLORATION_SHARE,
        "note": (
            "A lead is put in an arm when its first draft is written, and stays there for every "
            "follow-up and reply. Changing the arms does not move a lead that already has one."
        ),
    }


@router.put("/campaigns/{campaign_id}/experiment")
async def start_experiment(
    campaign_id: uuid.UUID,
    payload: dict[str, Any],
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
    session: SessionDep,
) -> dict[str, Any]:
    """Start or replace the experiment on a campaign. `admin`, because it changes what is sent.

    Replacing stops the previous one rather than editing it: the arms are what the labels on
    already-sent messages *mean*, so editing them in place would retroactively change the
    description of emails that have gone out.
    """
    campaign = await _campaign_or_404(session, user, campaign_id)
    try:
        spec = ExperimentSpec.model_validate(payload.get("experiment") or payload)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"errors": _field_errors(exc, fallback="experiment")},
        ) from exc

    # **`or` would swallow an explicit zero**, which is the one value that must be refused:
    # `0 or EXPLORATION_SHARE` is the default, so asking for no exploration at all would be
    # silently granted the floor and the request would look honoured. The identical defect as
    # `daily_cap or 100` turning an explicit 0 into 100, recorded in Phase 8 and caught here by
    # the test for the refusal rather than by somebody noticing an arm was never starved.
    raw_share = payload.get("exploration_share")
    share = EXPLORATION_SHARE if raw_share is None else float(raw_share)
    if share < MIN_EXPLORATION_SHARE or share > 1:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"The exploration share must be between {MIN_EXPLORATION_SHARE} and 1. It is the "
                "share of sends that ignores the weights, and a weighted allocator with nothing "
                "held back can drive an arm to zero."
            ),
        )

    previous = await experiments.active_for(session, user.ctx, campaign_id=campaign.id)
    if previous is not None:
        previous.active = False

    record = Experiment(
        org_id=user.org_id,
        campaign_id=campaign.id,
        name=spec.name,
        arms=[arm.model_dump() for arm in spec.arms],
        exploration_share=share,
        active=True,
    )
    session.add(record)
    await session.commit()

    return {
        "id": str(record.id),
        "stopped": str(previous.id) if previous is not None else None,
        "note": (
            "Running. Leads drafted from now on are allocated; leads that already have an arm "
            "keep it, including the ones in the experiment you just replaced."
        ),
    }


@router.delete("/campaigns/{campaign_id}/experiment")
async def stop_experiment(
    campaign_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
    session: SessionDep,
) -> dict[str, Any]:
    """Stop allocating. **The row and every assignment stay.**

    `active = false` rather than a delete, because `leads.variant` and `messages.variant` keep
    their labels and a funnel built next month has to know what those labels meant. Deleting the
    arms would leave a column of letters nobody can interpret.
    """
    campaign = await _campaign_or_404(session, user, campaign_id)
    experiment = await experiments.active_for(session, user.ctx, campaign_id=campaign.id)
    if experiment is None:
        return {"note": "No experiment was running."}

    experiment.active = False
    experiment.stopped_at = datetime.now(UTC)
    await session.commit()
    return {
        "note": (
            "Stopped. New leads are drafted with no arm; the leads already allocated keep "
            "theirs, and the funnel still reads."
        )
    }


@router.get("/campaigns/{campaign_id}/funnel")
async def get_funnel(
    campaign_id: uuid.UUID,
    user: CurrentUserDep,
    session: SessionDep,
    by: str = "variant",
) -> dict[str, Any]:
    """Outcomes per arm, per weekday, per hour or per warm-up day.

    Counted from `messages` and `lead_outcomes`, never from a counter: a counter incremented at
    send time drifts, and a crash between the send and the increment leaves it wrong for ever
    with nothing to notice. Leads still inside their wait window are **pending**, never a
    failure -- ADR-026's whole design rests on that, and a rate that counted them would make
    every arm look worse the sooner somebody looked.
    """
    await _campaign_or_404(session, user, campaign_id)
    try:
        return await experiments.funnel(session, user.ctx, campaign_id=campaign_id, by=by)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


async def _campaign_or_404(
    session: AsyncSession, user: CurrentUser, campaign_id: uuid.UUID
) -> Campaign:
    campaign = await session.get(Campaign, campaign_id)
    if campaign is None or campaign.org_id != user.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found.")
    return campaign
