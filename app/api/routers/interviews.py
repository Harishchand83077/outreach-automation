"""The Interview Room API (ADR-102): interviews, packs, mock sessions, reports, progress.

**Nothing on this router sends mail, approves a draft or changes a send setting**, and it imports
nothing that can; a structural test asserts both. The only costs it can start are free-chain
model calls and, when the owner has switched voice on and set caps, a voice session --
refused here with a sentence when it is off.
"""

# ruff: noqa: E501 -- user-facing sentences and seed questions are kept whole, unbroken.

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import CurrentUserDep, SessionDep, SettingsDep
from app.db import interview as interview_db
from app.db import queue
from app.db.models import (
    ExperienceReport,
    Interview,
    Interviewer,
    Job,
    JobPost,
    MockSession,
    MockTurn,
    PracticeItem,
    RubricScore,
)
from app.db.queue import JobKind
from app.domain import knowledge as kdomain
from app.domain.interview import (
    ROLE_FAMILIES,
    ROUND_TYPES,
    IllegalInterviewTransition,
    InterviewStatus,
    delivery_metrics,
    infer_role_family,
    lens_views,
    playbook_for,
    sensitive_hit,
)
from app.services.interview import jobs as interview_jobs
from app.services.interview import knowledge as kb_service
from app.services.interview import pack as pack_service
from app.services.interview import session as mock
from app.services.llm.router import build_router
from app.services.llm.usage import DbUsageStore
from app.services.speech import groq_whisper as transcribe_service
from app.services.voice import check_caps

router = APIRouter(tags=["interviews"])

MAX_NOTES = 8000
MAX_PASTE = 8000


# --------------------------------------------------------------------------- shapes


class InterviewIn(BaseModel):
    company_name: str = Field(min_length=1, max_length=300)
    role_title: str = Field(min_length=1, max_length=300)
    role_family: str | None = None
    round_type: str = "hiring_manager"
    company_domain: str | None = Field(default=None, max_length=253)
    scheduled_at: datetime | None = None
    format: str = "unknown"
    notes: str | None = Field(default=None, max_length=MAX_NOTES)
    job_post_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None
    source: str = "manual"


class InterviewerIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    title: str | None = Field(default=None, max_length=300)
    profile_url: str | None = Field(default=None, max_length=2000)
    pasted_text: str | None = Field(default=None, max_length=MAX_PASTE)


class ReportIn(BaseModel):
    question: str = Field(min_length=5, max_length=600)
    source_url: str | None = Field(default=None, max_length=2000)


class SessionIn(BaseModel):
    interview_id: uuid.UUID | None = None
    role_family: str | None = None
    round_type: str | None = None
    minutes: int = Field(default=30, ge=10, le=45)
    persona: str = "neutral"
    mode: str = "text"
    pressure: str = "neutral"


class TurnIn(BaseModel):
    text: str = Field(min_length=1, max_length=6000)
    seconds_spoken: float | None = Field(default=None, ge=0, le=3600)
    #: Milliseconds since the session began, from the browser's clock. Delivery metrics only.
    start_ms: int | None = Field(default=None, ge=0, le=10_800_000)
    end_ms: int | None = Field(default=None, ge=0, le=10_800_000)


def _iv(row: Interview) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "company_name": row.company_name,
        "company_domain": row.company_domain,
        "role_title": row.role_title,
        "role_family": row.role_family,
        "round_type": row.round_type,
        "scheduled_at": row.scheduled_at.isoformat() if row.scheduled_at else None,
        "format": row.format,
        "status": row.status,
        "source": row.source,
        "job_post_id": str(row.job_post_id) if row.job_post_id else None,
        "opportunity_id": str(row.opportunity_id) if row.opportunity_id else None,
        "notes": row.notes,
        "created_at": row.created_at.isoformat(),
    }


def _person(row: Interviewer) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "name": row.name,
        "title": row.title,
        "profile_url": row.profile_url,
        "identity_status": row.identity_status,
        "card": row.card,
        "has_text": bool(row.pasted_text),
    }


def _session(ms: MockSession) -> dict[str, Any]:
    return {
        "id": str(ms.id),
        "interview_id": str(ms.interview_id) if ms.interview_id else None,
        "role_family": ms.role_family,
        "round_type": ms.round_type,
        "mode": ms.mode,
        "persona": ms.persona,
        "minutes": ms.minutes,
        "status": ms.status,
        "plan": ms.plan,
        "started_at": ms.started_at.isoformat() if ms.started_at else None,
        "ended_at": ms.ended_at.isoformat() if ms.ended_at else None,
        "cost_estimate_usd": ms.cost_estimate_usd,
        "rubric_version": ms.rubric_version,
    }


async def _iv_or_404(
    session: SessionDep, user: CurrentUserDep, interview_id: uuid.UUID
) -> Interview:
    row = await session.scalar(
        select(Interview).where(Interview.id == interview_id, Interview.org_id == user.org_id)
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview not found.")
    return row


async def _ms_or_404(
    session: SessionDep, user: CurrentUserDep, session_id: uuid.UUID
) -> MockSession:
    row = await session.scalar(
        select(MockSession).where(MockSession.id == session_id, MockSession.org_id == user.org_id)
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
    return row


# --------------------------------------------------------------------------- interviews


@router.get("/interviews/options")
async def options(user: CurrentUserDep) -> dict[str, Any]:
    """The round types, role families and personas the forms offer, and the rubric in use."""
    return {
        "round_types": list(ROUND_TYPES),
        "role_families": list(ROLE_FAMILIES),
        "personas": list(mock.PERSONAS),
        "playbook_version": playbook_for("backend_engineer").version,
        "transcription": transcribe_service.available(),
    }


@router.post("/interviews", status_code=status.HTTP_201_CREATED)
async def create_interview(
    body: InterviewIn, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    if body.round_type not in ROUND_TYPES:
        raise HTTPException(
            status_code=422, detail=f"round_type must be one of: {', '.join(ROUND_TYPES)}"
        )
    if body.format not in ("video", "phone", "onsite", "unknown"):
        raise HTTPException(
            status_code=422, detail="format must be video, phone, onsite or unknown"
        )
    if body.source not in ("booking", "application", "email", "manual"):
        raise HTTPException(status_code=422, detail="unknown source")
    family = body.role_family or infer_role_family(body.role_title)
    if family not in ROLE_FAMILIES:
        raise HTTPException(
            status_code=422, detail=f"role_family must be one of: {', '.join(ROLE_FAMILIES)}"
        )
    if body.job_post_id is not None:
        post = await session.get(JobPost, body.job_post_id)
        if post is None or post.org_id != user.org_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No such job posting.")
    row = Interview(
        org_id=user.org_id,
        company_name=body.company_name.strip(),
        company_domain=(body.company_domain or "").strip().lower() or None,
        role_title=body.role_title.strip(),
        role_family=family,
        round_type=body.round_type,
        scheduled_at=body.scheduled_at,
        format=body.format,
        notes=body.notes,
        job_post_id=body.job_post_id,
        opportunity_id=body.opportunity_id,
        source=body.source,
        status=InterviewStatus.PROPOSED.value,
    )
    session.add(row)
    await session.commit()
    return _iv(row)


@router.get("/interviews")
async def list_interviews(user: CurrentUserDep, session: SessionDep) -> dict[str, Any]:
    rows = (
        await session.scalars(
            select(Interview)
            .where(Interview.org_id == user.org_id)
            .order_by(Interview.scheduled_at.asc().nullslast(), Interview.created_at.desc())
            .limit(200)
        )
    ).all()
    return {"interviews": [_iv(r) for r in rows]}


@router.get("/interviews/{interview_id}")
async def get_interview(
    interview_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    row = await _iv_or_404(session, user, interview_id)
    people = (
        await session.scalars(
            select(Interviewer).where(
                Interviewer.interview_id == row.id,
                Interviewer.org_id == user.org_id,
                Interviewer.deleted_at.is_(None),
            )
        )
    ).all()
    sessions = (
        await session.scalars(
            select(MockSession)
            .where(MockSession.interview_id == row.id, MockSession.org_id == user.org_id)
            .order_by(MockSession.started_at.desc())
            .limit(20)
        )
    ).all()
    return {
        **_iv(row),
        "interviewers": [_person(p) for p in people],
        "sessions": [_session(s) for s in sessions],
    }


class InterviewPatch(BaseModel):
    """What can be corrected after an interview is added. Absent fields are left alone."""

    company_domain: str | None = Field(default=None, max_length=253)
    role_family: str | None = None
    role_title: str | None = Field(default=None, min_length=1, max_length=300)
    round_type: str | None = None
    notes: str | None = Field(default=None, max_length=MAX_NOTES)
    job_post_id: uuid.UUID | None = None


@router.patch("/interviews/{interview_id}")
async def update_interview(
    interview_id: uuid.UUID, body: InterviewPatch, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    """Correct an interview's company domain, role family, title, round or notes.

    The domain is what ties an interview to the knowledge saved for that company, and the role
    family picks the rubric, so both need to be fixable. The status is not editable here.
    """
    row = await _iv_or_404(session, user, interview_id)
    sent = body.model_fields_set
    if "role_family" in sent and body.role_family not in ROLE_FAMILIES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown role family.")
    if "round_type" in sent and body.round_type not in ROUND_TYPES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown round type.")
    if "company_domain" in sent:
        row.company_domain = kdomain.normalise_domain(body.company_domain)
    if "role_family" in sent and body.role_family:
        row.role_family = body.role_family
    if "role_title" in sent and body.role_title:
        row.role_title = body.role_title
    if "round_type" in sent and body.round_type:
        row.round_type = body.round_type
    if "notes" in sent:
        row.notes = body.notes
    if "job_post_id" in sent:
        if body.job_post_id is not None:
            post = await session.get(JobPost, body.job_post_id)
            if post is None or post.org_id != user.org_id:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "No such job posting.")
        row.job_post_id = body.job_post_id
    await session.commit()
    return _iv(row)


@router.post("/interviews/{interview_id}/interviewers", status_code=status.HTTP_201_CREATED)
async def add_interviewer(
    interview_id: uuid.UUID, body: InterviewerIn, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    iv = await _iv_or_404(session, user, interview_id)
    if body.profile_url and not body.profile_url.startswith(("http://", "https://")):
        raise HTTPException(
            status_code=422,
            detail="profile_url must be an http(s) link. It is stored, never fetched.",
        )
    if body.title and sensitive_hit(body.title):
        raise HTTPException(
            status_code=422, detail="Only professional details are kept about an interviewer."
        )
    row = Interviewer(
        org_id=user.org_id,
        interview_id=iv.id,
        name=body.name.strip(),
        title=body.title,
        profile_url=body.profile_url,
        pasted_text=body.pasted_text,
        identity_status="unconfirmed",
    )
    session.add(row)
    await session.commit()
    return {
        **_person(row),
        "note": "Saved. Run prep to build their card from the text you pasted. Nothing is fetched from their profile link.",
    }


@router.delete("/interviewers/{interviewer_id}")
async def delete_interviewer(
    interviewer_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    """A real clear, not a flag: the pasted text and the card are removed from the row."""
    row = await session.scalar(
        select(Interviewer).where(
            Interviewer.id == interviewer_id, Interviewer.org_id == user.org_id
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Interviewer not found.")
    row.pasted_text = None
    row.card = None
    row.profile_url = None
    row.title = None
    row.name = "(deleted)"
    row.deleted_at = datetime.now(tz=UTC)
    await session.commit()
    return {"deleted": True}


@router.post("/interviewers/{interviewer_id}/confirm")
async def confirm_interviewer(
    interviewer_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    """Only the user says this is the right person; the app never decides it."""
    row = await session.scalar(
        select(Interviewer).where(
            Interviewer.id == interviewer_id, Interviewer.org_id == user.org_id
        )
    )
    if row is None or row.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Interviewer not found.")
    row.identity_status = "confirmed"
    await session.commit()
    return _person(row)


@router.post("/interviews/{interview_id}/reports", status_code=status.HTTP_201_CREATED)
async def add_report(
    interview_id: uuid.UUID, body: ReportIn, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    """Paste a question someone reported being asked. Stored as an unverified claim."""
    iv = await _iv_or_404(session, user, interview_id)
    if not iv.company_domain:
        raise HTTPException(
            status_code=422,
            detail="Add the company's domain to the interview first, so reports can be grouped.",
        )
    row = ExperienceReport(
        org_id=user.org_id,
        company_domain=iv.company_domain,
        role_family=iv.role_family,
        question_paraphrase=body.question.strip(),
        source_url=body.source_url,
        origin="pasted",
    )
    session.add(row)
    await session.commit()
    return {"id": str(row.id), "verified": False}


@router.post("/interviews/{interview_id}/prep", status_code=status.HTTP_202_ACCEPTED)
async def prep(
    interview_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    """Queue pack building. Free: retrieval and rules, plus one cheap call per pasted card."""
    iv = await _iv_or_404(session, user, interview_id)
    try:
        if iv.status != InterviewStatus.PREPARING.value:
            await interview_db.transition(
                session, org_id=user.org_id, interview_id=iv.id, to_status=InterviewStatus.PREPARING
            )
    except IllegalInterviewTransition as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await queue.enqueue(
        session,
        org_id=user.org_id,
        kind=JobKind.BUILD_PREP_PACK,
        payload={"interview_id": str(iv.id)},
        dedupe_key=f"prep:{iv.id}",
        priority=40,
    )
    await session.commit()
    return {"queued": True, "status": InterviewStatus.PREPARING.value}


@router.get("/interviews/{interview_id}/pack")
async def get_pack(
    interview_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    iv = await _iv_or_404(session, user, interview_id)
    row = await pack_service.latest(session, user.ctx, iv.id)
    if row is None:
        return {"pack": None, "gaps": [], "status": iv.status}
    return {
        "pack": row.pack,
        "gaps": list(row.gaps or []),
        "source_urls": list(row.source_urls or []),
        "playbook_version": row.playbook_version,
        "generated_at": row.generated_at.isoformat(),
        "status": iv.status,
    }


# --------------------------------------------------------------------------- sessions


async def _start(
    body: SessionIn, user: CurrentUserDep, session: SessionDep, settings: SettingsDep
) -> dict[str, Any]:
    iv: Interview | None = None
    if body.interview_id:
        iv = await _iv_or_404(session, user, body.interview_id)
    family = body.role_family or (iv.role_family if iv else "backend_engineer")
    round_type = body.round_type or (iv.round_type if iv else "hiring_manager")
    if family not in ROLE_FAMILIES or round_type not in ROUND_TYPES:
        raise HTTPException(status_code=422, detail="unknown role_family or round_type")
    if body.persona not in mock.PERSONAS:
        raise HTTPException(
            status_code=422, detail=f"persona must be one of: {', '.join(mock.PERSONAS)}"
        )
    if body.mode not in ("text", "voice"):
        raise HTTPException(status_code=422, detail="mode must be text or voice")

    estimate = 0.0
    minutes = body.minutes
    if body.mode == "voice":
        used = await session.scalar(
            select(func.coalesce(func.sum(MockSession.minutes), 0)).where(
                MockSession.org_id == user.org_id,
                MockSession.mode == "voice",
                MockSession.started_at
                >= datetime.now(tz=UTC).replace(hour=0, minute=0, second=0, microsecond=0),
            )
        )
        spent = await session.scalar(
            select(func.coalesce(func.sum(MockSession.cost_estimate_usd), 0.0)).where(
                MockSession.org_id == user.org_id,
                MockSession.mode == "voice",
                MockSession.started_at
                >= datetime.now(tz=UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0),
            )
        )
        decision = check_caps(
            enabled=settings.VOICE_ENABLED,
            provider_configured=bool(settings.VOICE_PROVIDER and settings.VOICE_API_KEY),
            requested_minutes=body.minutes,
            session_max=settings.VOICE_SESSION_MAX_MIN,
            daily_cap=settings.VOICE_DAILY_MINUTES,
            minutes_used_today=int(used or 0),
            monthly_cap_usd=settings.VOICE_MONTHLY_USD_CAP,
            spent_this_month_usd=float(spent or 0.0),
        )
        if not decision.allowed:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=decision.reason)
        minutes, estimate = decision.minutes, decision.estimate_usd

    fit_gaps: list[str] = []
    if iv is not None:
        latest = await pack_service.latest(session, user.ctx, iv.id)
        if latest is not None:
            fit_gaps = [
                x["text"].split("'")[1]
                for x in latest.pack.get("fit_gaps", [])
                if "'" in x.get("text", "")
            ]
    router_ = build_router(settings, DbUsageStore(session, user.org_id))
    ms, opening = await mock.start(
        session,
        user.ctx,
        interview=iv,
        role_family=family,
        round_type=round_type,
        minutes=minutes,
        persona=body.persona,
        mode=body.mode,
        pressure=body.pressure,
        router=router_,
        fit_gaps=fit_gaps,
    )
    ms.cost_estimate_usd = estimate
    await session.commit()
    return {"session": _session(ms), "interviewer_says": opening}


@router.post("/interviews/{interview_id}/sessions", status_code=status.HTTP_201_CREATED)
async def start_for_interview(
    interview_id: uuid.UUID,
    body: SessionIn,
    user: CurrentUserDep,
    session: SessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await _start(
        body.model_copy(update={"interview_id": interview_id}), user, session, settings
    )


@router.post("/mock-sessions", status_code=status.HTTP_201_CREATED)
async def start_standalone(
    body: SessionIn, user: CurrentUserDep, session: SessionDep, settings: SettingsDep
) -> dict[str, Any]:
    """General practice with no interview attached."""
    return await _start(body, user, session, settings)


@router.get("/mock-sessions/{session_id}")
async def get_session(
    session_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    ms = await _ms_or_404(session, user, session_id)
    turns = (
        await session.scalars(
            select(MockTurn)
            .where(MockTurn.session_id == ms.id, MockTurn.org_id == user.org_id)
            .order_by(MockTurn.idx)
        )
    ).all()
    return {
        "session": _session(ms),
        "turns": [
            {"idx": t.idx, "speaker": t.speaker, "text": t.text, "plan_item": t.plan_item}
            for t in turns
        ],
    }


@router.post("/mock-sessions/{session_id}/turns")
async def post_turn(
    session_id: uuid.UUID,
    body: TurnIn,
    user: CurrentUserDep,
    session: SessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    ms = await _ms_or_404(session, user, session_id)
    if ms.status != "active":
        raise HTTPException(status_code=409, detail="This session has ended.")
    router_ = build_router(settings, DbUsageStore(session, user.org_id))
    reply = await mock.answer(
        session,
        user.ctx,
        ms,
        body.text,
        router=router_,
        seconds_spoken=body.seconds_spoken,
        start_ms=body.start_ms,
        end_ms=body.end_ms,
    )
    if reply.done:
        await mock.finish(session, user.ctx, ms)
    await session.commit()
    return {"interviewer_says": reply.text, "done": reply.done, "status": ms.status}


@router.post("/mock-sessions/{session_id}/end", status_code=status.HTTP_202_ACCEPTED)
async def end_session(
    session_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    ms = await _ms_or_404(session, user, session_id)
    await mock.finish(session, user.ctx, ms)
    await session.commit()
    return {"status": ms.status}


@router.post("/mock-sessions/{session_id}/transcribe")
async def transcribe_answer(
    session_id: uuid.UUID, request: Request, user: CurrentUserDep, session: SessionDep
) -> dict[str, str]:
    """Turn one recorded answer into text. The audio is forwarded and dropped, never stored."""
    ms = await _ms_or_404(session, user, session_id)
    if ms.status != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "This session has ended.")
    audio = await request.body()
    try:
        text = await transcribe_service.transcribe(audio, request.headers.get("content-type", ""))
    except transcribe_service.TranscribeUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except transcribe_service.TranscribeFailed as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return {"text": text}


SCORE_NOW_TIMEOUT_S = 55.0


@router.post("/mock-sessions/{session_id}/score-now")
async def score_now(
    session_id: uuid.UUID, user: CurrentUserDep, session: SessionDep, settings: SettingsDep
) -> dict[str, Any]:
    """Score a finished session in this request, so a failure is shown instead of waiting unseen.

    The queued job stays as the fallback: on any failure the reason is returned and the job is
    (re)queued, so the worker still finishes it later.
    """
    ms = await _ms_or_404(session, user, session_id)
    if ms.status == "scored":
        return {"status": "scored", "error": None}
    if ms.status != "scoring":
        raise HTTPException(status.HTTP_409_CONFLICT, "This session is not waiting to be scored.")
    router_ = build_router(settings, DbUsageStore(session, user.org_id))
    try:
        await asyncio.wait_for(
            interview_jobs.score(session, user.org_id, ms.id, router_), SCORE_NOW_TIMEOUT_S
        )
        await session.commit()
        return {"status": "scored", "error": None}
    except Exception as exc:  # reported to the person; the queued job remains as a fallback
        await session.rollback()
        reason = (str(exc) or type(exc).__name__)[:240]
        await queue.enqueue(
            session,
            org_id=user.org_id,
            kind=JobKind.SCORE_SESSION,
            payload={"session_id": str(session_id)},
            dedupe_key=f"score_session:{session_id}",
            priority=50,
        )
        await session.commit()
        return {"status": "scoring", "error": reason}


@router.post("/mock-sessions/{session_id}/rescore", status_code=status.HTTP_202_ACCEPTED)
async def rescore_session(
    session_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    """Queue scoring again for a session stuck in `scoring`. A live job is left alone."""
    ms = await _ms_or_404(session, user, session_id)
    if ms.status != "scoring":
        raise HTTPException(status.HTTP_409_CONFLICT, "This session is not waiting to be scored.")
    job = await queue.enqueue(
        session,
        org_id=user.org_id,
        kind=JobKind.SCORE_SESSION,
        payload={"session_id": str(ms.id)},
        dedupe_key=f"score_session:{ms.id}",
        priority=50,
    )
    await session.commit()
    return {"queued": job is not None}


@router.get("/mock-sessions/{session_id}/report")
async def get_report(
    session_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    ms = await _ms_or_404(session, user, session_id)
    if ms.status != "scored" or ms.report is None:
        job = await session.scalar(
            select(Job)
            .where(
                Job.org_id == user.org_id,
                Job.kind == JobKind.SCORE_SESSION,
                Job.dedupe_key == f"score_session:{ms.id}",
            )
            .order_by(Job.created_at.desc())
            .limit(1)
        )
        turns = await mock.load_turns(session, ms.id, user.org_id)
        return {
            "ready": False,
            "status": ms.status,
            "quick": delivery_metrics(turns),
            "job": (
                {
                    "status": job.status,
                    "attempts": job.attempts,
                    "last_error": (job.last_error or "")[:300] or None,
                }
                if job
                else None
            ),
        }
    scorecard = (ms.report or {}).get("scorecard") or []
    return {
        "ready": True,
        "status": ms.status,
        "report": ms.report,
        "lenses": lens_views(scorecard),
    }


# --------------------------------------------------------------------------- progress and drills


@router.get("/interviews-progress")
async def progress(user: CurrentUserDep, session: SessionDep) -> dict[str, Any]:
    """Per-competency history, always with the session count beside it: two sessions are a hint."""
    rows = (
        await session.execute(
            select(RubricScore.competency, RubricScore.score, RubricScore.created_at)
            .where(RubricScore.org_id == user.org_id)
            .order_by(RubricScore.created_at)
        )
    ).all()
    by: dict[str, list[int]] = {}
    for comp, score, _ in rows:
        by.setdefault(comp, []).append(int(score))
    return {
        "competencies": [
            {
                "competency": c,
                "scores": s,
                "sessions": len(s),
                "latest": s[-1],
                "trend_is_reliable": len(s) >= 4,
            }
            for c, s in by.items()
        ],
        "note": "Two sessions are a hint, not a trend. This never predicts an offer.",
    }


@router.get("/practice-items")
async def practice_items(user: CurrentUserDep, session: SessionDep) -> dict[str, Any]:
    rows = (
        await session.scalars(
            select(PracticeItem)
            .where(PracticeItem.org_id == user.org_id, PracticeItem.done_at.is_(None))
            .order_by(PracticeItem.created_at.desc())
            .limit(50)
        )
    ).all()
    return {
        "items": [{"id": str(r.id), "competency": r.competency, "prompt": r.prompt} for r in rows]
    }


@router.post("/practice-items/{item_id}/done")
async def practice_done(
    item_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    row = await session.scalar(
        select(PracticeItem).where(PracticeItem.id == item_id, PracticeItem.org_id == user.org_id)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Practice item not found.")
    row.done_at = datetime.now(tz=UTC)
    await session.commit()
    return {"done": True}


# --------------------------------------------------------------------------- knowledge (ADR-105)


class PassageBody(BaseModel):
    kind: str
    role_family: str
    text: str = Field(min_length=1, max_length=20_000)
    source_url: str = Field(min_length=1, max_length=2000)
    company_domain: str | None = Field(default=None, max_length=253)
    round_type: str | None = None
    competency: str | None = Field(default=None, max_length=40)
    source_name: str | None = Field(default=None, max_length=60)


class KnowledgeIn(BaseModel):
    """Pasted text is split into passages here; each is cleaned and checked on its own."""

    items: list[PassageBody] = Field(min_length=1, max_length=kdomain.MAX_BATCH)


def _owner(user: Any) -> None:
    if getattr(user, "role", None) != "owner":
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only the workspace owner can change interview knowledge."
        )


@router.post("/interview-knowledge", status_code=status.HTTP_201_CREATED)
async def add_knowledge(body: KnowledgeIn, user: CurrentUserDep, session: SessionDep) -> Any:
    """Save passages the owner read, each with the address it came from. Owner only.

    There is no crawler behind this: a passage exists because a person saved it. Long text is cut
    into passages; emails and phone numbers are redacted; LinkedIn addresses are refused.
    """
    _owner(user)
    items: list[kdomain.PassageIn] = []
    for b in body.items:
        for piece in kdomain.chunk(b.text) or [b.text]:
            items.append(
                kdomain.PassageIn(
                    kind=b.kind,
                    role_family=b.role_family,
                    text=piece,
                    source_url=b.source_url,
                    company_domain=b.company_domain,
                    round_type=b.round_type,
                    competency=b.competency,
                    source_name=b.source_name,
                )
            )
    result = await kb_service.add(session, user.ctx, items[: kdomain.MAX_BATCH * 5])
    await session.commit()
    return {"added": result.added, "duplicates": result.duplicates, "refused": result.refused}


@router.get("/interview-knowledge/coverage")
async def knowledge_coverage(user: CurrentUserDep, session: SessionDep) -> Any:
    return {
        **await kb_service.coverage(session, user.ctx),
        "kinds": list(kdomain.KINDS),
        "role_families": list(ROLE_FAMILIES),
    }


@router.get("/interview-knowledge")
async def search_knowledge(
    user: CurrentUserDep,
    session: SessionDep,
    role_family: str,
    company_domain: str | None = None,
    round_type: str | None = None,
    q: str = "",
) -> Any:
    hits = await kb_service.search(
        session,
        user.ctx,
        role_family=role_family,
        company_domain=kdomain.normalise_domain(company_domain),
        round_type=round_type,
        query=q,
    )
    return {"passages": [h.__dict__ for h in hits]}


@router.delete("/interview-knowledge")
async def delete_company_knowledge(
    company_domain: str, user: CurrentUserDep, session: SessionDep
) -> dict[str, int]:
    """Owner only: remove everything saved for one company (for example test data)."""
    _owner(user)
    domain = kdomain.normalise_domain(company_domain)
    if not domain:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Give a company domain.")
    removed = await kb_service.remove_company(session, user.ctx, domain)
    await session.commit()
    return {"removed": removed}


@router.delete("/interview-knowledge/{passage_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_knowledge(
    passage_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> None:
    _owner(user)
    if not await kb_service.remove(session, user.ctx, passage_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such passage.")
    await session.commit()


@router.get("/interviews/{interview_id}/capture-checklist")
async def checklist(interview_id: uuid.UUID, user: CurrentUserDep, session: SessionDep) -> Any:
    """Pages worth reading before this interview, given what is already stored. Fetches nothing."""
    iv = await session.scalar(
        select(Interview).where(Interview.id == interview_id, Interview.org_id == user.org_id)
    )
    if iv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interview not found.")
    return {"items": await kb_service.checklist_for(session, user.ctx, iv)}
