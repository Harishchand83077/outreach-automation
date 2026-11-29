"""When an approved draft would leave, from the scheduling code the sender uses (ADR-097).

**Pure and side-effect free.** It takes a clock, the campaign's settings, one mailbox's warm-up
numbers and how many messages went out today, and returns plain data. It enqueues nothing, opens no
connection and cannot send: the thing it explains is decided later, by `SendLoop`, with the same
`domain.scheduling` functions used here. A forecast that used its own arithmetic would be a second
place the window and the cap are decided, and the one that disagrees with the sender is the one
somebody believes.

**It says nothing about the send mode.** Whether an approved draft is mailed, logged or limited to
an allowlist is decided in one function (`mail/smtp.py`, hard rule 1). The screen shows the mode it
already reads from `GET /admin/sending-config`, in words, beside this.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from app.domain.campaign import CampaignSettings
from app.domain.scheduling import (
    in_window,
    next_window_open,
    to_local,
    warmup_cap,
    window_close,
)

DAYS = 7
#: How far to look for a day with capacity left before giving up (a cap of zero, say).
MAX_HOPS = 30


@dataclass(frozen=True)
class MailboxTerms:
    """The warm-up numbers of the mailbox that would send. All from its own row."""

    warmup_started_on: date | None
    warmup_start: int
    warmup_step: int
    warmup_step_days: int
    daily_cap: int | None


def _cap_on(day: date, settings: CampaignSettings, box: MailboxTerms) -> int:
    return warmup_cap(
        today=day,
        settings=settings,
        warmup_started_on=box.warmup_started_on,
        warmup_start=box.warmup_start,
        warmup_step=box.warmup_step,
        warmup_step_days=box.warmup_step_days,
        daily_cap=box.daily_cap,
    )


def forecast(
    *,
    settings: CampaignSettings,
    box: MailboxTerms,
    sent_today: int,
    now: datetime,
    at: datetime | None = None,
) -> dict[str, Any]:
    """The week ahead, and what would happen to a draft approved at `at` (default: now)."""
    moment = at or now
    today = to_local(now, settings).date()

    days: list[dict[str, Any]] = []
    for offset in range(DAYS):
        day = today + timedelta(days=offset)
        sends = settings.is_send_day(day)
        days.append(
            {
                "date": day.isoformat(),
                "weekday": day.strftime("%a"),
                "sends": sends,
                "cap": _cap_on(day, settings, box) if sends else 0,
                "used": sent_today if offset == 0 else 0,
            }
        )

    # The first instant at or after `moment` that is inside the window on a day with room left.
    would_send = moment
    why_waited: list[str] = []
    for _ in range(MAX_HOPS):
        opened = next_window_open(would_send, settings)
        if opened > would_send:
            why_waited.append("outside the send window")
        would_send = opened
        local_day = to_local(would_send, settings).date()
        used = sent_today if local_day == today else 0
        cap = _cap_on(local_day, settings, box)
        if used < cap:
            break
        why_waited.append(f"the daily cap of {cap} is used up on {local_day.isoformat()}")
        would_send = window_close(would_send, settings) + timedelta(seconds=1)
    else:  # pragma: no cover - only reachable with a cap of zero for a month
        would_send = None  # type: ignore[assignment]

    return {
        "timezone": settings.timezone,
        "window_start": settings.window_start.strftime("%H:%M"),
        "window_end": settings.window_end.strftime("%H:%M"),
        "days": days,
        "at": moment.astimezone(UTC).isoformat(),
        "in_window_at": in_window(moment, settings),
        "would_send_at": would_send.astimezone(UTC).isoformat() if would_send else None,
        "would_send_local": (
            to_local(would_send, settings).strftime("%a %d %b %H:%M") if would_send else None
        ),
        "waited_for": list(dict.fromkeys(why_waited)),
        "sent_today": sent_today,
        "cap_today": _cap_on(today, settings, box),
    }
