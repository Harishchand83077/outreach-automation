"""The answers every application form asks for, entered once (ADR-087).

**Why this exists.** The answer bank only ever offers an *approved* answer, and it started empty:
the person had to invent a question pattern for each field before a single suggestion could
appear, so on a real form nearly every field came back "needs you". That is honest and also useless
on day one. These are the thirteen things nearly every form asks, with the question patterns they
are asked under, so one short form seeds the bank.

**Typed by the person, so approved by the person.** Each value here is something they wrote on the
Application basics card; storing it approved is not a model's guess being waved through. Nothing is
inferred, and a field left blank stores nothing, so it still comes back "needs you".
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repo import OrgContext
from app.services.candidate import profile


@dataclass(frozen=True)
class Basic:
    key: str
    label: str
    #: Question patterns this value answers. Matching is word overlap (`profile.match_question`):
    #: every word of a pattern must appear in the form's label, so keep patterns specific.
    patterns: tuple[str, ...]
    hint: str = ""


BASICS: tuple[Basic, ...] = (
    Basic("full_name", "Full name", ("full name", "your name", "legal name")),
    Basic("email", "Email", ("email", "e-mail")),
    Basic("phone", "Phone", ("phone", "mobile", "contact number")),
    Basic("linkedin", "LinkedIn URL", ("linkedin",)),
    Basic("github", "GitHub URL", ("github",)),
    Basic("portfolio", "Portfolio or website", ("portfolio", "personal website")),
    Basic("location", "Current location", ("current location", "current city", "city")),
    Basic("notice", "Notice period", ("notice period",), "e.g. 30 days"),
    Basic("current_ctc", "Current CTC", ("current ctc", "current salary"), "e.g. 12 LPA"),
    Basic("expected_ctc", "Expected CTC", ("expected ctc", "expected salary"), "e.g. 18 LPA"),
    Basic(
        "experience",
        "Total experience",
        ("years of experience", "total experience"),
        "e.g. 4 years",
    ),
    Basic("relocate", "Open to relocating?", ("relocate", "relocation"), "Yes or No"),
    Basic(
        "authorised",
        "Authorised to work in India?",
        ("authorized to work", "authorised to work", "work authorization"),
        "Yes or No",
    ),
)

_BY_KEY = {one.key: one for one in BASICS}


def _name_parts(full_name: str) -> tuple[str, str]:
    parts = full_name.split()
    return (parts[0], " ".join(parts[1:])) if parts else ("", "")


async def current(session: AsyncSession, ctx: OrgContext) -> dict[str, str]:
    """Each basic's stored value (read back from its first pattern), or an empty string."""
    rows = {row.question_pattern: row for row in await profile.list_answers(session, ctx)}
    values: dict[str, str] = {}
    for one in BASICS:
        row = rows.get(one.patterns[0])
        values[one.key] = row.answer if row is not None else ""
    return values


async def save(session: AsyncSession, ctx: OrgContext, values: dict[str, str]) -> int:
    """Store each non-blank value under all its patterns, approved. Returns entries written."""
    written = 0
    for key, raw in values.items():
        one = _BY_KEY.get(key)
        text = (raw or "").strip()[:500]
        if one is None or not text:
            continue
        patterns = list(one.patterns)
        if key == "full_name":
            first, last = _name_parts(text)
            for pattern, value in (("first name", first), ("last name", last)):
                if value:
                    await profile.add_answer(
                        session, ctx, question_pattern=pattern, answer=value, approve=True
                    )
                    written += 1
        for pattern in patterns:
            await profile.add_answer(
                session, ctx, question_pattern=pattern, answer=text, approve=True
            )
            written += 1
    return written
