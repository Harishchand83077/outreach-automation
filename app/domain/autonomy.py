"""When a campaign may offer to approve its own drafts, and when it must stop (ADR-113). No I/O.

**This module decides nothing about sending.** It answers two questions from numbers: is this
campaign's record clean enough to *offer* the owner standing approval, and has a granted one gone
bad enough to *revoke*. Approving a draft is still `drafts.approve`, every send still passes the
single send guard, the window, the cap, suppression and the mailbox's own pause; a grant replaces
only the click on a draft that already passed validation and the claim check.

**The unit is a campaign**, because a campaign is the segment a person already understands ("the
alumni referral asks") and inventing a finer taxonomy would be a segment nobody could name.

**Offered, never assumed.** Every threshold is conservative on purpose and every miss comes back
as a sentence, so a person can see why there is no offer. Nothing here is learned or adaptive: a
loop that loosened its own bar when it was succeeding would be the system promoting itself.
"""

# ruff: noqa: E501 -- user-facing sentences are kept whole.
from __future__ import annotations

from dataclasses import dataclass, field
from statistics import median
from typing import Any

#: Approved first emails needed in the campaign before an offer can exist.
MIN_APPROVALS = 30
#: The most recent approvals the edit ratio is judged on.
WINDOW = 20
#: Median edit ratio over the window must be at most this (reviewers barely touch the drafts).
MAX_MEDIAN_EDIT = 0.05
#: ...and no single recent approval was a near rewrite.
MAX_ANY_EDIT = 0.5
#: Sends looked at for harm signals.
RECENT_SENDS = 30
#: Drafts generated recently that failed validation (the model is not reliably clean yet).
MAX_RECENT_VALIDATION_FAILURES = 0
#: Revoke when the mean edit ratio of the last `REVOKE_WINDOW` approvals climbs above this.
REVOKE_EDIT = 0.15
REVOKE_WINDOW = 10
#: Bounce share among recent sends that blocks an offer / forces revocation.
MAX_BOUNCE_RATE = 0.03
REVOKE_BOUNCE_RATE = 0.06
#: Most drafts one pass may approve per campaign, so a backlog cannot become a burst.
MAX_PER_PASS = 10


@dataclass(frozen=True)
class Evidence:
    """What the record of one campaign says. All counts come from stored rows."""

    #: Edit ratios of approved first emails, oldest first (0.0 when approved as written).
    edit_ratios: tuple[float, ...] = ()
    recent_sends: int = 0
    recent_bounces: int = 0
    #: Opt-outs and hostile replies among the recent sends.
    recent_harm: int = 0
    recent_validation_failures: int = 0


@dataclass(frozen=True)
class Eligibility:
    eligible: bool
    reasons: list[str] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)


def eligibility(ev: Evidence) -> Eligibility:
    reasons: list[str] = []
    n = len(ev.edit_ratios)
    window = list(ev.edit_ratios[-WINDOW:])
    med = round(median(window), 4) if window else None
    if n < MIN_APPROVALS:
        reasons.append(f"Needs {MIN_APPROVALS} approved emails; has {n}.")
    if med is not None and med > MAX_MEDIAN_EDIT:
        reasons.append(
            f"Reviewers still change the drafts ({med:.0%} median; needs {MAX_MEDIAN_EDIT:.0%} or less)."
        )
    if window and max(window) > MAX_ANY_EDIT:
        reasons.append("One of the last approvals was mostly rewritten.")
    if ev.recent_harm > 0:
        reasons.append(f"{ev.recent_harm} recent recipient(s) opted out or replied hostile.")
    if ev.recent_sends and ev.recent_bounces / ev.recent_sends > MAX_BOUNCE_RATE:
        reasons.append("Bounces are above 3% of recent sends.")
    if ev.recent_validation_failures > MAX_RECENT_VALIDATION_FAILURES:
        reasons.append("Recent drafts failed validation, so the writer is not reliably clean.")
    stats = {
        "approvals": n,
        "median_edit": med,
        "recent_sends": ev.recent_sends,
        "recent_bounces": ev.recent_bounces,
        "recent_harm": ev.recent_harm,
    }
    return Eligibility(not reasons, reasons, stats)


def revocation(ev: Evidence) -> str | None:
    """Why a granted campaign must stop auto-approving, or None. Stricter to leave than to enter
    on harm (any one is enough) and looser on edits (a trend, not a blip)."""
    if ev.recent_harm > 0:
        return "A recipient opted out or replied hostile."
    if ev.recent_sends and ev.recent_bounces / ev.recent_sends > REVOKE_BOUNCE_RATE:
        return "Bounces rose above 6% of recent sends."
    recent = ev.edit_ratios[-REVOKE_WINDOW:]
    if len(recent) >= 5 and sum(recent) / len(recent) > REVOKE_EDIT:
        return "Reviewers are changing the drafts again."
    if ev.recent_validation_failures > MAX_RECENT_VALIDATION_FAILURES + 1:
        return "Drafts have started failing validation."
    return None
