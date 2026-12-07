"""The interview knowledge base's rules (ADR-105). Pure: no I/O, no clock, no model.

The Interview Room is only worth using over a general chat model if it knows things a chat model
does not: what a company's loop actually looks like, which questions candidates report, what a
role is judged on. That knowledge is held as **passages**, and every passage must be able to say
where it came from. The rules here decide what may enter, how it is cleaned, and how it is ranked
when a pack or a mock session needs it.

What this module refuses, by construction:

- a passage with no http(s) source (nothing uncited is stored, hard rule 6's cousin);
- personal contact details (emails and phone numbers are redacted before storage);
- text about a person's protected attributes (the interview sensitive filter is reused).

There is deliberately no crawler. A passage enters because the owner read a page in their own
browser and saved it (one page at a time, with its address), or imported a file they assembled.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from app.domain.interview import ROLE_FAMILIES, ROUND_TYPES, sensitive_hit

KINDS = (
    "question",  # a question candidates report being asked
    "process",  # how the loop runs: stages, who, how long
    "role_expectation",  # what the role is judged on
    "company_insight",  # product, stack, culture, recent events
    "review",  # a candidate's account of an interview
    "answer_pattern",  # how strong answers to this kind of question are built
)

#: Hosts whose pages are never stored. Empty since ADR-106: the owner lifted the LinkedIn refusal
#: for pages they read themselves in their own browser. The app and worker still never fetch any
#: page (a source test asserts it); this module only checks an address the owner supplied.
BLOCKED_HOSTS: tuple[str, ...] = ()

MAX_PASSAGE_CHARS = 900
MIN_PASSAGE_CHARS = 25
MAX_BATCH = 100

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<!\w)(?:\+?\d[\s().-]?){9,14}\d(?!\w)")
_WS = re.compile(r"\s+")
_TOKEN = re.compile(r"[a-z0-9][a-z0-9+#.]{2,}")
_STOP = frozenset(
    "the and for with you your are this that from have has was were will what how why who when "
    "tell about describe walk through role team work working experience year years company".split()
)


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def source_refusal(url: str | None) -> str | None:
    """Why a source address cannot be used, or None when it can."""
    if not url or not url.strip():
        return "Every passage needs the web address it came from."
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "The source must be a full http(s) address."
    host = host_of(url)
    if any(host == b or host.endswith("." + b) for b in BLOCKED_HOSTS):
        return "LinkedIn pages are never read or stored by this project."
    return None


def redact(text: str) -> str:
    """Remove emails and phone numbers. A passage never carries a person's contact details."""
    return _PHONE.sub("[phone]", _EMAIL.sub("[email]", text))


def clean(text: str) -> str:
    return _WS.sub(" ", redact(text)).strip()


def content_hash(text: str, company: str | None, role_family: str) -> str:
    """Identity of a passage: the same words for the same company and role are one passage."""
    norm = re.sub(r"[^a-z0-9 ]", "", clean(text).lower())
    norm = _WS.sub(" ", norm).strip()
    key = f"{(company or '').lower()}|{role_family}|{norm}"
    return hashlib.sha256(key.encode()).hexdigest()


def chunk(text: str, *, limit: int = MAX_PASSAGE_CHARS) -> list[str]:
    """Split pasted text into passages at paragraph, then sentence, boundaries. Deterministic."""
    out: list[str] = []
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        block = clean(block)
        if not block:
            continue
        if len(block) <= limit:
            out.append(block)
            continue
        current = ""
        for sentence in re.split(r"(?<=[.!?])\s+", block):
            sentence = sentence[:limit]
            if current and len(current) + 1 + len(sentence) > limit:
                out.append(current)
                current = sentence
            else:
                current = f"{current} {sentence}".strip()
        if current:
            out.append(current)
    return [c for c in out if len(c) >= MIN_PASSAGE_CHARS]


@dataclass(frozen=True)
class PassageIn:
    kind: str
    role_family: str
    text: str
    source_url: str
    company_domain: str | None = None
    round_type: str | None = None
    competency: str | None = None
    source_name: str | None = None


def normalise_domain(value: str | None) -> str | None:
    if not value or not value.strip():
        return None
    v = value.strip().lower()
    v = urlsplit(v).hostname or v if "//" in v else v
    return v.removeprefix("www.").strip("/ ") or None


def check(p: PassageIn) -> tuple[PassageIn | None, str | None]:
    """The cleaned passage, or `(None, reason)`. Never raises: a batch reports each refusal."""
    if p.kind not in KINDS:
        return None, f"Unknown kind '{p.kind}'."
    if p.role_family not in ROLE_FAMILIES:
        return None, f"Unknown role family '{p.role_family}'."
    if p.round_type and p.round_type not in ROUND_TYPES:
        return None, f"Unknown round type '{p.round_type}'."
    why = source_refusal(p.source_url)
    if why:
        return None, why
    text = clean(p.text)
    if len(text) < MIN_PASSAGE_CHARS:
        return None, "Too short to be useful."
    if len(text) > MAX_PASSAGE_CHARS:
        return None, f"Longer than {MAX_PASSAGE_CHARS} characters; split it first."
    if sensitive_hit(text):
        return None, "Mentions a protected attribute, which an interview must not touch."
    return (
        PassageIn(
            kind=p.kind,
            role_family=p.role_family,
            text=text,
            source_url=p.source_url.strip(),
            company_domain=normalise_domain(p.company_domain),
            round_type=p.round_type or None,
            competency=(p.competency or None),
            source_name=(p.source_name or host_of(p.source_url))[:60],
        ),
        None,
    )


# --------------------------------------------------------------------------- retrieval


def terms(text: str, *, limit: int = 12) -> list[str]:
    """Distinct search words from a title or a competency list, longest and rarest first."""
    seen: dict[str, None] = {}
    for tok in _TOKEN.findall(text.lower()):
        if tok not in _STOP:
            seen.setdefault(tok)
    return sorted(seen, key=lambda t: (-len(t), t))[:limit]


def or_query(text: str) -> str:
    """A `to_tsquery` string joining the words with OR. Only [a-z0-9] survive, so it is safe."""
    words = [re.sub(r"[^a-z0-9]", "", t) for t in terms(text)]
    return " | ".join(w for w in words if len(w) >= 3)


@dataclass(frozen=True)
class Hit:
    id: str
    kind: str
    text: str
    source_url: str
    company_domain: str | None
    role_family: str
    round_type: str | None
    competency: str | None
    relevance: float = 0.0  # the database's text rank, 0 when no query


def rank_hits(
    hits: list[Hit],
    *,
    company_domain: str | None,
    role_family: str,
    round_type: str | None,
    competencies: tuple[str, ...] = (),
) -> list[Hit]:
    """Order by how well each passage fits *this* interview. Company-specific beats role-generic.

    Weights are written down so a person can say why a passage came first: the company's own
    material is worth most, then the round, then a named competency, then text relevance.
    """

    def score(h: Hit) -> float:
        s = 0.0
        if company_domain and h.company_domain == company_domain:
            s += 4.0
        elif h.company_domain and h.company_domain != company_domain:
            s -= 3.0  # another company's loop is not this one's
        if h.role_family == role_family:
            s += 2.0
        if round_type and h.round_type == round_type:
            s += 1.5
        if h.competency and h.competency in competencies:
            s += 1.0
        return s + min(h.relevance, 1.0)

    return sorted(hits, key=lambda h: (-score(h), h.id))
