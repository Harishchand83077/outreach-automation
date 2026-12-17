"""Provider keys and proposed hiring contacts (F9, ADR-041).

Four things a person does: save their own key, run one lookup, review what came back, and turn
one of them into a lead.

**Every network call on this router is a `POST` somebody pressed.** No `GET` here talks to a
provider -- the same rule as `GET /mailboxes`, which is non-networked because refreshing it would
mint OAuth tokens. Here the stake is higher: a `GET` that called a provider would spend the
user's own credits every time somebody pressed F5.
"""

from __future__ import annotations

import json
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy import select

from app.api.deps import CurrentUser, CurrentUserDep, SessionDep, SettingsDep, require_role
from app.db.models import (
    CONTACT_PROVIDERS,
    ContactCandidate,
    ProviderCredential,
    SavedPerson,
)
from app.db.queue import QueueFull
from app.domain import connections, profile_match
from app.services import credentials
from app.services.candidate import profile as candidate_profile
from app.services.contacts import importing, keys, lookup, providers
from app.services.contacts.waterfall import ordered_providers
from app.services.credentials import CredentialError
from app.services.importer.sheet import SheetError

router = APIRouter(tags=["contacts"])


def _serialise(row: ContactCandidate) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "company_domain": row.company_domain,
        "provider": row.provider,
        "full_name": row.full_name,
        "title": row.title,
        "email": row.email,
        # The screen needs this more than it needs the confidence number: a guess is a naming
        # pattern somebody inferred, and mailing one is how a bounce rate rises.
        "email_status": row.email_status,
        "confidence": row.confidence,
        "profile_url": row.profile_url,
        "state": row.state,
        "job_post_id": str(row.job_post_id) if row.job_post_id else None,
        "lead_id": str(row.lead_id) if row.lead_id else None,
        "created_at": row.created_at.isoformat(),
    }


@router.get("/provider-keys")
async def list_provider_keys(user: CurrentUserDep, session: SessionDep) -> dict[str, Any]:
    """Which providers this workspace can look up with.

    Every provider is listed, not every stored row: the question is "what can I look up?", and a
    provider with no key is an answer to it. No secret and no `invalid_reason` -- a provider's
    own sentence can reach a browser and a screenshot, so a row carries a boolean `usable`
    instead, exactly as `GET /mailboxes` does.
    """
    statuses = await keys.statuses(session, user.ctx, family="contact")
    return {
        "providers": [
            {
                "provider": status_.provider,
                "kind": status_.kind,
                "label": status_.label,
                "connected": status_.connected,
                "usable": status_.usable,
                "last_used_at": status_.last_used_at.isoformat() if status_.last_used_at else None,
                "added_by": status_.added_by,
                # **How this one is connected, and where its key comes from** (ADR-060). Sent
                # with the row rather than hard-coded in the screen, so adding a provider --
                # or Apollo becoming a redirect once they approve a partner integration -- is
                # a catalogue entry and not a second screen.
                **connections.describe(status_.provider),
            }
            for status_ in statuses
        ],
        "daily_lookup_budget": lookup.DAILY_LOOKUP_BUDGET,
        "used_today": await lookup.used_today(session, org_id=user.org_id),
    }


#: Per-provider credit cost notes, from docs/CONTACT_PROVIDERS.md.  Declared here rather than
#: invented: a note that is wrong is worse than no note.
_CREDIT_NOTE: dict[str, str] = {
    "hunter": "1 search credit per 1-10 emails per domain",
    "snov": "API on premium plans only; check your plan",
    "apollo": "search is credit-free; each email reveal spends 1 enrichment credit",
}


@router.get("/contact-lookup/preview")
async def lookup_waterfall_preview(user: CurrentUserDep, session: SessionDep) -> dict[str, Any]:
    """The providers this workspace would try, in waterfall order.

    Returns only providers that have a live, non-invalid key.  ``credit_note`` is
    the documented cost from ``docs/CONTACT_PROVIDERS.md`` — never invented.
    Priority is set via ``PUT /provider-keys/{provider}`` (the ``priority`` field).
    """
    from sqlalchemy import select as _select

    rows = list(
        (
            await session.execute(
                _select(ProviderCredential).where(
                    ProviderCredential.org_id == user.org_id,
                    ProviderCredential.revoked_at.is_(None),
                )
            )
        ).scalars()
    )
    ordered = ordered_providers(rows)
    return {
        "providers": [
            {
                "provider": c.provider,
                "priority": c.priority,
                "credit_note": _CREDIT_NOTE.get(c.provider),
                **connections.describe(c.provider),
            }
            for c in ordered
        ],
        "daily_budget": lookup.DAILY_LOOKUP_BUDGET,
        "used_today": await lookup.used_today(session, org_id=user.org_id),
    }


@router.put("/provider-keys/{provider}")
async def save_a_provider_key(
    provider: str,
    session: SessionDep,
    settings: SettingsDep,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
    api_key: Annotated[str, Body(embed=True)],
    client_id: Annotated[str | None, Body(embed=True)] = None,
    label: Annotated[str | None, Body(embed=True)] = None,
) -> dict[str, Any]:
    """Check this workspace's own key with its provider, and store it only if it is real.

    **`admin`, like the send allowlist**, because a key spends the workspace's money and a
    member reviews drafts rather than deciding what the workspace pays for.

    **A key is checked before it is called connected** (ADR-125). The check is each provider's
    own free call, so it spends no credit. A key the provider does not recognise is refused
    with a sentence and nothing is stored; a provider that cannot be reached right now is also
    refused ("could not check"), because "connected" must mean the provider said so.
    """
    secret = api_key.strip()
    try:
        name = keys.check_provider(provider, allowed=CONTACT_PROVIDERS)
        payload = secret
        if name == "snov":
            if not (client_id or "").strip():
                raise keys.ProviderKeyError("snov needs a client id as well as a client secret")
            payload = json.dumps({"client_id": (client_id or "").strip(), "client_secret": secret})
        if not secret:
            raise keys.ProviderKeyError("the key is empty")
    except keys.ProviderKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    try:
        await providers.check_secret(name, payload)
    except providers.ProviderUnauthorised as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Not saved. {exc}",
        ) from exc
    except providers.ProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Not saved: could not check this key right now. {exc}",
        ) from exc
    try:
        row = await keys.store(
            session,
            user.ctx,
            provider=name,
            secret=secret,
            label=label,
            client_id=client_id,
            settings=settings,
            # A *contact* provider only. Both families live in one table and the check
            # constraint accepts either name, so this is the only place that can refuse a
            # search key being handed to a contact adapter -- which would post it to somebody
            # else's endpoint.
            allowed=CONTACT_PROVIDERS,
        )
    except keys.ProviderKeyError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    await session.commit()
    # The response says what was stored and never any part of it.
    return {"provider": row.provider, "kind": row.kind, "connected": True, "verified": True}


@router.delete("/provider-keys/{provider}")
async def revoke_a_provider_key(
    provider: str,
    session: SessionDep,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
) -> dict[str, Any]:
    """Stop using a key. The row is kept, revoked, so the change itself stays auditable."""
    try:
        removed = await keys.revoke(session, user.ctx, provider=provider, allowed=CONTACT_PROVIDERS)
    except keys.ProviderKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    await session.commit()
    return {"provider": provider.lower(), "revoked": removed}


@router.post("/provider-keys/{provider}/verify")
async def verify_a_provider_key(
    provider: str,
    session: SessionDep,
    settings: SettingsDep,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
) -> dict[str, Any]:
    """Check the stored key with its provider, free of charge, and record the verdict.

    This is the provider's own account call, not a lookup: it spends no credit and no part of
    the daily budget. A key the provider refuses is marked not working, so the screen stops
    calling it connected; a key it accepts clears an earlier refusal.
    """
    try:
        credential = await keys.live(
            session, user.ctx, provider=provider, allowed=CONTACT_PROVIDERS
        )
    except keys.ProviderKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    name = provider.strip().lower()
    if credential is None:
        return {
            "provider": name,
            "ok": False,
            "reason": "There is no key stored for this provider.",
        }
    try:
        secret = credentials.unseal(credential.secret, settings)
    except CredentialError:
        return {
            "provider": name,
            "ok": False,
            "reason": "The stored key cannot be decrypted. Save it again.",
        }
    try:
        await providers.check_secret(name, secret)
    except providers.ProviderUnauthorised as exc:
        await keys.mark_invalid(session, credential_id=credential.id, reason=str(exc))
        await session.commit()
        return {"provider": name, "ok": False, "reason": str(exc)}
    except providers.ProviderError as exc:
        return {"provider": name, "ok": False, "reason": f"Could not check right now. {exc}"}
    await keys.clear_invalid(session, credential_id=credential.id)
    await session.commit()
    return {
        "provider": name,
        "ok": True,
        "note": "The provider recognised this key. Checking is free.",
    }


@router.get("/contact-candidates")
async def list_contact_candidates(
    user: CurrentUserDep,
    session: SessionDep,
    state: str | None = None,
) -> dict[str, Any]:
    """Proposed contacts, newest first. Nothing here has been or can be emailed."""
    query = select(ContactCandidate).where(ContactCandidate.org_id == user.org_id)
    if state:
        query = query.where(ContactCandidate.state == state)
    rows = (
        await session.scalars(query.order_by(ContactCandidate.created_at.desc()).limit(200))
    ).all()
    return {"contact_candidates": [_serialise(row) for row in rows]}


@router.post("/contact-candidates/lookup", status_code=status.HTTP_201_CREATED)
async def run_a_lookup(
    user: CurrentUserDep,
    session: SessionDep,
    settings: SettingsDep,
    provider: Annotated[str, Body(embed=True)],
    domain: Annotated[str | None, Body(embed=True)] = None,
    job_post_id: Annotated[uuid.UUID | None, Body(embed=True)] = None,
    role_hint: Annotated[str | None, Body(embed=True)] = None,
) -> dict[str, Any]:
    """Ask one provider who hires at a company. **The button press** (F9).

    Any member may press it: looking somebody up is the work, and `admin` guards the key rather
    than the use of it -- the same split as adding an allowlist entry against going `live`.
    """
    try:
        result = await lookup.run(
            session,
            user.ctx,
            provider=provider,
            domain=domain,
            job_post_id=job_post_id,
            role_hint=role_hint,
            settings=settings,
        )
    except lookup.LookupRefused as exc:
        await session.rollback()
        # 422 rather than 500: every one of these is a sentence somebody can act on, and a bare
        # exception would reach FastAPI's error middleware *outside* CORS, which is how a
        # duplicate key once looked like an unreachable backend.
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    await session.commit()
    return {
        "provider": result.provider,
        "domain": result.domain,
        "proposed": [_serialise(row) for row in result.proposed],
        # Said explicitly, because an empty list after a lookup that cost a credit reads as a
        # failure when it usually means we already had everybody.
        "already_known": result.already_known,
        "note": (
            "Proposals only. None of these can be emailed until you import one, which creates a "
            "lead that goes through the ordinary research, drafting and approval path."
        ),
    }


@router.post("/contact-candidates/{candidate_id}/dismiss")
async def dismiss_a_candidate(
    candidate_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    try:
        found = await lookup.dismiss(session, user.ctx, candidate_id=candidate_id)
    except lookup.LookupRefused as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    if not found:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
    await session.commit()
    return {"dismissed": True}


@router.post("/contact-candidates/{candidate_id}/import", status_code=status.HTTP_201_CREATED)
async def import_a_candidate(
    candidate_id: uuid.UUID,
    user: CurrentUserDep,
    session: SessionDep,
    campaign_id: Annotated[uuid.UUID, Body(embed=True)],
) -> dict[str, Any]:
    """Turn a proposal into a lead, through the ordinary importer (see `importing`).

    A contact a provider proposed is subject to exactly the rules a contact from a spreadsheet
    is, including that an address somebody opted out of is refused.
    """
    row = await session.scalar(
        select(ContactCandidate).where(
            ContactCandidate.id == candidate_id, ContactCandidate.org_id == user.org_id
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
    try:
        lead_id = await importing.import_candidate(
            session, user.ctx, row=row, campaign_id=campaign_id
        )
    except importing.ImportRefused as exc:
        await session.rollback()
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except SheetError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    except QueueFull as exc:
        await session.rollback()
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    await session.commit()
    return {"lead_id": str(lead_id), "campaign_id": str(campaign_id)}


# ---------------------------------------------------------------------------
# ADR-084 -- people the user saved from a page, waiting for an address
# ---------------------------------------------------------------------------


def _person(row: SavedPerson) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "full_name": row.full_name,
        "headline": row.headline,
        "company_name": row.company_name,
        "profile_url": row.profile_url,
        "email": row.email,
        "state": row.state,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("/people")
async def list_saved_people(
    user: CurrentUserDep, session: SessionDep, state: str | None = None
) -> dict[str, Any]:
    """People saved from the extension, newest first. Listing never fetches a profile."""
    query = select(SavedPerson).where(SavedPerson.org_id == user.org_id)
    if state:
        query = query.where(SavedPerson.state == state)
    rows = (await session.scalars(query.order_by(SavedPerson.created_at.desc()).limit(200))).all()
    # Ranked by the owner's confirmed facts (ADR-126): who is worth a look first. Their headline
    # and company are text the owner saved; nothing is fetched and no credit is spent.
    words = profile_match.keywords(
        [f.text for f in await candidate_profile.confirmed_facts(session, user.ctx)]
    )
    people = []
    for row in rows:
        rel = profile_match.relevance(f"{row.headline or ''} {row.company_name or ''}", words)
        people.append({**_person(row), "relevance": rel.score, "matched": list(rel.matched)})
    people.sort(key=lambda p: -p["relevance"])
    return {"people": people, "has_profile": bool(words)}


async def _own_person(session: SessionDep, user: CurrentUser, person_id: uuid.UUID) -> SavedPerson:
    row = await session.get(SavedPerson, person_id)
    if row is None or row.org_id != user.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
    return row


@router.post("/people/{person_id}/found")
async def record_found_address(
    person_id: uuid.UUID,
    user: CurrentUserDep,
    session: SessionDep,
    email: Annotated[str, Body(embed=True)],
) -> dict[str, Any]:
    """Record an address the user found. It still needs the ordinary import to become a lead."""
    row = await _own_person(session, user, person_id)
    address = email.strip()
    local, _, domain = address.partition("@")
    if not local or "." not in domain or " " in address:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="That is not an email address."
        )
    row.email = address[:320]
    row.state = "found"
    await session.commit()
    return _person(row)


@router.post("/people/{person_id}/dismiss")
async def dismiss_saved_person(
    person_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    row = await _own_person(session, user, person_id)
    row.state = "dismissed"
    await session.commit()
    return _person(row)
