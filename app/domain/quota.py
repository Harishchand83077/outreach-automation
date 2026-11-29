"""How much of a free-tier model's day is left, and when it would run out (ADR-100).

Pure arithmetic over numbers that already exist: tokens used today (from `llm_usage`), the entry's
own published `daily_token_cap`, and the clock. **No cap means no gauge**: a tank with no known
size has no level, and inventing a ceiling would be exactly the confident wrong number this product
refuses elsewhere. The pace is the average so far today, so it is an estimate and is labelled one.
"""

from __future__ import annotations

from typing import Any

#: Under this many hours into the day the average is too noisy to project from.
MIN_HOURS = 1.0
DAY_HOURS = 24.0


def fuel(
    *, used: int, cap: int | None, hours_elapsed: float, hours_to_reset: float
) -> dict[str, Any]:
    """The tank level for one entry.

    `hours_to_empty` is `None` when there is no cap, nothing used yet, or the entry is already
    empty (then it is 0.0). `runs_out_before_reset` is only ever true when a cap is known.
    """
    if not cap:
        return {
            "cap": None,
            "used": used,
            "remaining": None,
            "fraction_used": None,
            "hours_to_empty": None,
            "runs_out_before_reset": False,
        }
    remaining = max(cap - used, 0)
    fraction = min(used / cap, 1.0)
    if remaining == 0:
        hours_to_empty: float | None = 0.0
    elif used <= 0:
        hours_to_empty = None
    else:
        pace = used / max(hours_elapsed, MIN_HOURS)
        hours_to_empty = remaining / pace
    return {
        "cap": cap,
        "used": used,
        "remaining": remaining,
        "fraction_used": round(fraction, 4),
        "hours_to_empty": None if hours_to_empty is None else round(hours_to_empty, 1),
        "runs_out_before_reset": hours_to_empty is not None and hours_to_empty < hours_to_reset,
    }
