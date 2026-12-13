"""Earlier signs of hiring than a posting (ADR-115). No I/O (§4).

A signal here is a reason to look, never a claim. Two rules carry over from ADR-049 and ADR-054:
a signal proposes and never creates a lead, a draft or a send; and a signal that cannot name its
source is not stored (`source_url` is required for anything a person typed in).

**A burst is counted in pushes, not commits.** GitHub's public events API caps history at 300
events and 90 days and has been changing what a push event carries, so the one number that stays
true across those changes is "how many pushes". It is compared with the same organisation's own
earlier weeks, never with other companies, and it is labelled approximate because a busy
organisation fills the 300-event window.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

#: Pushes in the last 7 days must reach this before a burst can be reported at all.
MIN_RECENT_PUSHES = 8
#: ...and be this many times the weekly average of the 21 days before.
BURST_FACTOR = 3.0

#: What a person may record by hand, each with the line saying why it is worth a look.
MANUAL_KINDS: dict[str, str] = {
    "funding": "A fresh round usually means hiring plans and budget, before a posting exists.",
    "leadership": "A new engineering lead often reviews tools and agencies in their first months.",
    "team_change": "The team page changed: someone joined or left, which can open a conversation.",
    "news": "Something public happened that you can honestly refer to.",
    "launch": "They shipped something, which is a natural reason to write.",
}

WHY: dict[str, str] = {
    **MANUAL_KINDS,
    "hiring": "They are hiring, so they have work and budget for it now.",
    "commit_burst": "Their public code activity jumped, which often precedes or follows hiring.",
}

#: A signal older than this stops being "early". Shown to the person; nothing is deleted.
FRESH_DAYS = {"funding": 90, "leadership": 90, "team_change": 45, "commit_burst": 21}


def why_it_matters(kind: str) -> str:
    return WHY.get(kind, "")


def is_fresh(kind: str, observed_at: datetime | None, now: datetime) -> bool:
    days = FRESH_DAYS.get(kind, 30)
    return observed_at is None or now - observed_at <= timedelta(days=days)


@dataclass(frozen=True)
class Burst:
    recent: int
    baseline_per_week: float
    week: str

    @property
    def title(self) -> str:
        return (
            f"{self.recent} pushes to public repos in the last 7 days "
            f"(usual about {self.baseline_per_week:.1f} a week, approximate)"
        )


def commit_burst(push_times: Iterable[datetime], *, now: datetime) -> Burst | None:
    """A burst in an organisation's pushes, or None. Pure over a list of timestamps."""
    recent = 0
    earlier = 0
    for t in push_times:
        age = now - t
        if age < timedelta(0):
            continue
        if age <= timedelta(days=7):
            recent += 1
        elif age <= timedelta(days=28):
            earlier += 1
    baseline = max(earlier / 3.0, 1.0)
    if recent >= MIN_RECENT_PUSHES and recent >= BURST_FACTOR * baseline:
        iso = now.isocalendar()
        return Burst(
            recent=recent, baseline_per_week=earlier / 3.0, week=f"{iso.year}-W{iso.week:02d}"
        )
    return None
