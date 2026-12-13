"""How far reviewers move a draft, and whether that distance is shrinking (ADR-112). No I/O.

**The measure is word-level and is arithmetic**: one minus the similarity ratio of the draft's
words before and after review, over subject and body together. 0 means approved as written, 1
means nothing survived. It is not a judgement of quality; an edit can make an email worse. It is
how much of the model's text a person had to touch, which is the cost this feature exists to cut.

**"Drafts sound like you" is claimed only with evidence**: the trend compares the latest window
of approvals against the one before, prints nothing until each window has `MIN_WINDOW` approvals,
and says how many edits the loop has learned from so far (`LEARN_TARGET` is a goal shown to the
person, not a gate).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

_WORD = re.compile(r"[a-z0-9']+")

#: Edits to learn from before the style is expected to show. A progress goal, not a gate.
LEARN_TARGET = 30
#: Approvals needed in a window before its average is reported.
MIN_WINDOW = 5
WINDOW = 10


def edit_ratio(
    *, before_subject: str, before_body: str, after_subject: str, after_body: str
) -> float:
    a = _WORD.findall(f"{before_subject} {before_body}".lower())
    b = _WORD.findall(f"{after_subject} {after_body}".lower())
    if not a and not b:
        return 0.0
    return round(1.0 - SequenceMatcher(None, a, b, autojunk=False).ratio(), 4)


@dataclass(frozen=True)
class Approval:
    """One approved first email: how far the reviewer moved it, 0.0 when approved as written."""

    ratio: float
    edited: bool
    segment: str = "outreach"


def _mean(xs: list[float]) -> float:
    return round(sum(xs) / len(xs), 4)


def trend(approvals: list[Approval]) -> dict[str, object]:
    """`approvals` is ordered oldest first. Returns what the screen shows, with honest nulls."""
    n = len(approvals)
    edited = [a for a in approvals if a.edited]
    latest = approvals[-WINDOW:]
    before = approvals[-2 * WINDOW : -WINDOW]
    now_avg = _mean([a.ratio for a in latest]) if len(latest) >= MIN_WINDOW else None
    prev_avg = _mean([a.ratio for a in before]) if len(before) >= MIN_WINDOW else None
    change = None if now_avg is None or prev_avg is None else round(now_avg - prev_avg, 4)
    segments: dict[str, list[float]] = {}
    for a in approvals:
        segments.setdefault(a.segment, []).append(a.ratio)
    return {
        "approvals": n,
        "edited": len(edited),
        "as_written": n - len(edited),
        "learn_target": LEARN_TARGET,
        "recent_edit_ratio": now_avg,
        "previous_edit_ratio": prev_avg,
        "change": change,
        "series": [a.ratio for a in approvals[-30:]],
        "by_segment": {
            k: {"approvals": len(v), "edit_ratio": _mean(v) if len(v) >= MIN_WINDOW else None}
            for k, v in segments.items()
        },
        "note": (
            f"Edit ratio is the share of the draft's words a reviewer changed (0 = approved as "
            f"written). It is shown after {MIN_WINDOW} approvals per window; it measures effort, "
            "not quality."
        ),
    }
