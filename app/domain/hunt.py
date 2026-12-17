"""Reading a feed post for hiring intent (ADR-120, Hunt mode).

Pure: text in, a verdict out. The extension prefilters, but the server never trusts that, so the
same question is asked here. A post is *untrusted public text* (hard rule 7): it is classified and
stored, never obeyed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: Somebody offering themselves is the opposite of a vacancy, and the commonest false positive.
_SEEKING_WORK = re.compile(
    r"open to work|#opentowork|looking for (a )?(new )?(job|role|opportunit|position)s?\b"
    r"|i am (currently )?(looking|seeking)|i'm (currently )?(looking|seeking)|laid off|"
    r"actively seeking|seeking (a )?new",
    re.I,
)

_HIRING = re.compile(
    r"\bwe(?:'re| are) hiring\b|\bnow hiring\b|#hiring\b|\bhiring (?:for|a|an)\b|\bwe(?:'re| are)"
    r" looking for\b|\bjoin our team\b|\bopen (?:position|role)s?\b|\bvacanc(?:y|ies)\b"
    r"|\bsend (?:your |us your )?(?:cv|resume|résumé)\b|\bshare your (?:cv|resume)\b"
    r"|\bapply (?:now|here|at|via)\b|\bwe have an opening\b|\bis hiring\b|\bare hiring\b",
    re.I,
)

_ROLE = re.compile(
    r"(?:hiring(?: for)?|looking for|opening for|vacancy for|position of)\s+(?:an?\s+|the\s+)?"
    r"([A-Za-z][A-Za-z+/&.\- ]{2,60}?)(?=[\n.,;:!(\[|#]|\s(?:to|who|at|in|with|for|on|and)\s|$)",
    re.I,
)

_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

#: A post is stored whole only up to here; the rest is feed noise.
MAX_POST_CHARS = 2_000


@dataclass(frozen=True)
class HiringVerdict:
    hiring: bool
    role: str | None
    emails: tuple[str, ...]


def read_post(text: str) -> HiringVerdict:
    """Whether `text` is a vacancy announcement, the role it names, and any public addresses."""
    body = (text or "")[:MAX_POST_CHARS]
    if not body.strip() or _SEEKING_WORK.search(body) or not _HIRING.search(body):
        return HiringVerdict(False, None, ())
    match = _ROLE.search(body)
    role = re.sub(r"\s+", " ", match.group(1)).strip(" -") if match else None
    if role and len(role) < 3:
        role = None
    emails = tuple(dict.fromkeys(e.lower() for e in _EMAIL.findall(body)))[:5]
    return HiringVerdict(True, role, emails)
