"""The shortest warm route to a person, and what to say along it (ADR-114). No I/O (§4).

**Only routes the workspace can ground in its own rows.** A route is a person the user already
knows, plus a reason that is a stored fact: they work at the target company (their own LinkedIn
export), or they work at an investor whose portfolio page, cited by the owner, lists the target.
Not built, and said so rather than faked: shared GitHub projects and school alumni of the *target*
person, because we hold no per-person data for either and a route that is a guess would send the
user to a friend with a reason that is not true.

**The two messages are written by rules, not a model**, because the user sends them under their
own name to somebody who knows them (ADR-042's reasoning). They say only what is in the user's
confirmed facts or a campaign proof point, and the forwardable blurb is capped so it can really be
forwarded.
"""

from __future__ import annotations

# ruff: noqa: E501 -- user-facing sentences are kept whole.
from dataclasses import dataclass, field

BLURB_MAX_WORDS = 70
#: A route's base weight. Working at the company beats knowing someone at an investor.
BASE = {"direct": 100, "investor": 60}
#: An unrated connection is treated as middling, and the output says so.
DEFAULT_STRENGTH = 3


@dataclass(frozen=True)
class Person:
    id: str
    name: str
    company_norm: str
    company: str = ""
    position: str = ""
    profile_url: str = ""
    strength: int | None = None
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Portfolio:
    investor: str
    investor_norm: str
    source_url: str
    companies: tuple[str, ...]


@dataclass(frozen=True)
class Route:
    kind: str  # direct | investor
    person: Person
    score: float
    why: str
    via: str | None = None
    source_url: str | None = None
    notes: list[str] = field(default_factory=list)


def _same_company(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a == b:
        return True
    return (len(b) >= 4 and b in a) or (len(a) >= 4 and a in b)


def find_routes(
    *,
    target_norm: str,
    target_domain: str,
    people: list[Person],
    portfolios: list[Portfolio],
    schools: tuple[str, ...] = (),
) -> list[Route]:
    """Routes, best first. Pure over the rows it is given."""
    routes: list[Route] = []
    school_keys = {s.strip().lower() for s in schools if s.strip()}
    invested = [p for p in portfolios if target_domain and target_domain in p.companies]

    for person in people:
        strength = person.strength or DEFAULT_STRENGTH
        weight = strength / 5
        bonus = 15 if school_keys & {t.lower() for t in person.tags} else 0
        notes = [] if person.strength else ["You have not rated this connection; 3 of 5 assumed."]
        if bonus:
            notes.append("Tagged with a school you attended.")

        if _same_company(person.company_norm, target_norm):
            routes.append(
                Route(
                    "direct",
                    person,
                    round(BASE["direct"] * weight + bonus, 1),
                    f"{person.name} works at {person.company or target_norm}, from your own export.",
                    notes=notes,
                )
            )
            continue
        for p in invested:
            if _same_company(person.company_norm, p.investor_norm):
                routes.append(
                    Route(
                        "investor",
                        person,
                        round(BASE["investor"] * weight + bonus, 1),
                        f"{person.name} works at {p.investor}, which lists {target_domain} in its "
                        "portfolio.",
                        via=p.investor,
                        source_url=p.source_url,
                        notes=notes,
                    )
                )
                break
    return sorted(routes, key=lambda r: (-r.score, r.person.name))


def _words(text: str) -> int:
    return len(text.split())


def build_ask(
    *, route: Route, target_name: str, target_company: str, sender_name: str, one_liner: str = ""
) -> str:
    """The message to the connection. Short, specific, and easy to say no to."""
    first = route.person.name.split(" ")[0]
    who = target_name or f"someone on the team at {target_company}"
    lines = [f"Hi {first},", ""]
    if route.kind == "direct":
        lines.append(
            f"I'd like to reach {who} at {target_company}, and I thought you might know them "
            "or know who to ask."
        )
    else:
        lines.append(
            f"I'd like to reach {who} at {target_company}. I saw you're at {route.via}, "
            "which is connected to them, so you may be able to point me the right way."
        )
    if one_liner:
        lines += ["", f"For context: {one_liner}"]
    lines += [
        "",
        "I've written two lines you could forward if you're happy to. No pressure if it isn't a fit.",
        "",
        f"Thanks,\n{sender_name}",
    ]
    return "\n".join(lines)


def build_blurb(*, target_name: str, target_company: str, sender_name: str, one_liner: str) -> str:
    """A note the connection can forward as is. At most `BLURB_MAX_WORDS` words."""
    greeting = f"Hi {target_name.split(' ')[0]}," if target_name else "Hi,"
    body = (
        f"{sender_name} would value a short conversation about {target_company}. "
        + (f"{one_liner.rstrip('.')}. " if one_liner else "")
        + "Open to a quick chat if it's useful?"
    )
    text = f"{greeting} {body}"
    words = text.split()
    if len(words) > BLURB_MAX_WORDS:
        text = " ".join(words[: BLURB_MAX_WORDS - 1]).rstrip(",.;") + "."
    return text
