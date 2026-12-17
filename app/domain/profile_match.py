"""Does this company or item look like the owner's kind of work? (ADR-126)

Pure and deliberately simple: the owner's *confirmed* facts and target role are reduced to
keywords, and a piece of text scores by how many distinct keywords it contains. No model, so the
reason is always visible ("matched: python, fintech") and a disagreement is settleable. It decides
only what is worth researching; whether a posting fits is still scored by the existing fit engine.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_STOP = frozenset(
    "a an and are as at be by for from has have in is it of on or the to with you your we our i my "
    "years year experience built led worked using use used work working team teams company "
    "engineer engineers developer developers senior junior lead role roles".split()
)
#: How much one distinct keyword is worth, and the least that counts as "for you".
PER_KEYWORD = 25
SHORTLIST_AT = 25


@dataclass(frozen=True)
class Relevance:
    score: int
    matched: tuple[str, ...]

    @property
    def shortlisted(self) -> bool:
        return self.score >= SHORTLIST_AT


def keywords(statements: list[str], target_role: str = "") -> list[str]:
    """Distinct words (3+ letters, not filler) from the owner's facts and target role."""
    seen: dict[str, None] = {}
    for text in [*statements, target_role]:
        for word in re.findall(r"[a-z][a-z0-9+#.]{2,}", (text or "").lower()):
            word = word.strip(".")
            if word and word not in _STOP:
                seen.setdefault(word, None)
    return list(seen)


def relevance(text: str, words: list[str]) -> Relevance:
    haystack = set(re.findall(r"[a-z][a-z0-9+#.]{2,}", (text or "").lower()))
    haystack = {w.strip(".") for w in haystack}
    hits = tuple(w for w in words if w in haystack)
    return Relevance(min(100, PER_KEYWORD * len(hits)), hits[:8])
