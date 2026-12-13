"""Which evidence, angle and claim gets replies (ADR-111). No I/O (§4).

**Everything here is arithmetic over rows the system already holds**: a sent draft's `claims`
(each one maps to a persona proof point `pp3` or a research hook `hook:ab12`) and the lead's
standing outcome. No model reads an email to decide what its "angle" was, because a model asked
that question gives a fluent answer that is sometimes about an email it did not read.

**Three rules the numbers keep, and why they are rules rather than polish:**

1. **Silence is not a loss and pending is not silence.** A lead with no outcome yet is *pending*
   and is left out of every rate. `no_reply_after_window` is a censored "nothing happened", so it
   stays in the denominator as *not positive* but is counted separately and shown. Bounces and
   auto-replies say nothing about the email's content (deliverability, an out-of-office), so they
   are left out of the rate too.
2. **No rate below a floor.** At a 2 to 8 percent baseline, 3 of 20 and 1 of 20 are noise. Below
   `FLOOR` settled sends a group reports `rate = None` and the screen says "not enough yet".
3. **A lead is a hint, never a winner.** One group is called *ahead* only when its Wilson lower
   bound is above the runner-up's upper bound and both have at least `LEAD_MIN` settled sends.
   Even then it is text for a person; nothing changes a prompt or an allocation by itself.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field

#: Below this many settled sends a group prints no rate. Same number as `edit_insights`.
FLOOR = 5
#: Both groups need this many settled sends before one may be called ahead.
LEAD_MIN = 15
#: 80 percent interval. Wide on purpose: this is for a person deciding what to try next, and a
#: 95 percent interval at this volume would say "unknown" about everything forever.
Z80 = 1.2816

#: Counts as a positive result. `not_now` is encouraging for a dashboard, not a positive here.
POSITIVE = frozenset({"positive_interest", "meeting_booked", "referral"})
#: Says nothing about the email's content, so it is neither a win nor a loss.
IGNORED = frozenset({"bounce", "auto_reply"})
CENSORED = "no_reply_after_window"

DIMENSIONS = ("angle", "evidence", "claim", "segment")


@dataclass(frozen=True)
class SentEmail:
    """One first email that went out, with what it leaned on and what became of the lead."""

    refs: tuple[str, ...]
    claim_texts: tuple[str, ...] = ()
    outcome: str | None = None
    segment: str = "outreach"


def angle_of(refs: Iterable[str]) -> str:
    """The email's angle, from the evidence it cites and nothing else."""
    kinds = {"proof" if r.startswith("pp") else "research" for r in refs}
    if kinds == {"proof", "research"}:
        return "proof_and_research"
    if kinds == {"proof"}:
        return "proof"
    if kinds == {"research"}:
        return "research"
    return "generic"


def evidence_kinds(refs: Iterable[str]) -> list[str]:
    return sorted({"proof" if r.startswith("pp") else "research" for r in refs})


def wilson(positive: int, n: int, z: float = Z80) -> tuple[float, float] | None:
    """The Wilson score interval for a proportion. Sound at small n, unlike a normal estimate."""
    if n <= 0:
        return None
    p = positive / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


@dataclass
class Group:
    """Counts for one value of one dimension."""

    key: str
    label: str = ""
    sent: int = 0
    pending: int = 0
    ignored: int = 0
    silent: int = 0
    settled: int = 0
    positive: int = 0

    def add(self, outcome: str | None) -> None:
        self.sent += 1
        if outcome is None:
            self.pending += 1
        elif outcome in IGNORED:
            self.ignored += 1
        else:
            self.settled += 1
            if outcome == CENSORED:
                self.silent += 1
            if outcome in POSITIVE:
                self.positive += 1

    @property
    def rate(self) -> float | None:
        return self.positive / self.settled if self.settled >= FLOOR else None

    @property
    def interval(self) -> tuple[float, float] | None:
        return wilson(self.positive, self.settled) if self.settled >= FLOOR else None

    def as_dict(self) -> dict[str, object]:
        interval = self.interval
        return {
            "key": self.key,
            "label": self.label or self.key,
            "sent": self.sent,
            "settled": self.settled,
            "pending": self.pending,
            "silent": self.silent,
            "ignored": self.ignored,
            "positive": self.positive,
            "positive_rate": self.rate,
            "low": interval[0] if interval else None,
            "high": interval[1] if interval else None,
            "enough": self.settled >= FLOOR,
        }


@dataclass
class Report:
    sent: int
    dimensions: dict[str, list[Group]] = field(default_factory=dict)
    hints: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "sent": self.sent,
            "floor": FLOOR,
            "dimensions": {
                name: [g.as_dict() for g in groups] for name, groups in self.dimensions.items()
            },
            "hints": self.hints,
            "note": (
                f"A rate appears only after {FLOOR} settled sends. Pending leads are left out; "
                "silence after the wait window counts as 'no positive yet', not as a rejection; "
                "bounces and auto-replies are left out. A group is called ahead only with clear "
                "evidence, and even then it is a hint, not an instruction."
            ),
        }


def _lead_hint(dimension: str, groups: list[Group]) -> str | None:
    ranked = [g for g in groups if g.settled >= LEAD_MIN and g.interval]
    if len(ranked) < 2:
        return None
    ranked.sort(key=lambda g: g.rate or 0.0, reverse=True)
    top, runner = ranked[0], ranked[1]
    assert top.interval and runner.interval  # narrowed by the filter above
    if top.interval[0] > runner.interval[1]:
        return (
            f"{dimension}: '{top.label or top.key}' is ahead of '{runner.label or runner.key}' "
            f"({top.positive}/{top.settled} against {runner.positive}/{runner.settled}). "
            "The gap is larger than chance at this volume, which is a reason to try it more, "
            "not proof it will keep holding."
        )
    return None


def summarise(sends: Iterable[SentEmail]) -> Report:
    """Group sent emails by angle, evidence kind, single claim and segment."""
    buckets: dict[str, dict[str, Group]] = {d: {} for d in DIMENSIONS}
    total = 0
    for s in sends:
        total += 1
        keys: dict[str, list[tuple[str, str]]] = {
            "angle": [(angle_of(s.refs), "")],
            "evidence": [(k, "") for k in evidence_kinds(s.refs)] or [("none", "no evidence")],
            "claim": [
                (r, s.claim_texts[i] if i < len(s.claim_texts) else "")
                for i, r in enumerate(s.refs)
            ],
            "segment": [(s.segment, "")],
        }
        for dim, entries in keys.items():
            for key, label in entries:
                group = buckets[dim].setdefault(key, Group(key=key, label=label))
                if label and not group.label:
                    group.label = label
                group.add(s.outcome)
    report = Report(sent=total)
    for dim in DIMENSIONS:
        groups = sorted(buckets[dim].values(), key=lambda g: (-g.sent, g.key))
        report.dimensions[dim] = groups
        hint = _lead_hint(dim, groups)
        if hint:
            report.hints.append(hint)
    return report
