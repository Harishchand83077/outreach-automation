"""The `VoiceProvider` seam, a fake for tests, and the caps that run before any session is minted.

**No real provider is implemented here, on purpose.** Choosing one is a measured decision (time to
first audio, follow-up quality, accent handling, cost per 30 minutes) and a spend decision
(hard rule 5). The adapter exists so that decision changes one file, and the fake exists so
everything around it is tested without a network.

The model gets two tools and no more: `next_item` and `log_observation`. Neither writes anywhere
except this session's own log.
"""

# ruff: noqa: E501 -- user-facing sentences and seed questions are kept whole, unbroken.

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

#: The only tools a voice model is ever offered (ADR-102). A test asserts the list is exactly this.
SESSION_TOOLS: tuple[str, ...] = ("next_item", "log_observation")

#: List prices in USD per minute, from the providers' own pages on 2026-11-29. Estimates for the
#: cost line shown before a session starts; the spike measures the real figure.
PER_MINUTE_USD: dict[str, float] = {"speech_to_speech": 0.09, "mini": 0.035, "cascaded": 0.03}


@dataclass(frozen=True)
class VoiceSession:
    provider: str
    model: str
    #: Short-lived credential the browser uses; never the API key.
    client_secret: str
    expires_at: datetime
    max_minutes: int
    tools: tuple[str, ...] = SESSION_TOOLS


class VoiceProvider(Protocol):
    name: str

    async def mint_session(
        self, *, instructions: str, max_minutes: int, now: datetime | None = None
    ) -> VoiceSession: ...


class FakeVoiceProvider:
    """Deterministic, offline. Records what it was asked so tests can assert on it."""

    name = "fake"

    def __init__(self) -> None:
        self.minted: list[dict[str, Any]] = []

    async def mint_session(
        self, *, instructions: str, max_minutes: int, now: datetime | None = None
    ) -> VoiceSession:
        moment = now or datetime.now(tz=UTC)
        self.minted.append({"instructions": instructions, "max_minutes": max_minutes})
        return VoiceSession(
            provider=self.name,
            model="fake-realtime",
            client_secret=f"fake-secret-{len(self.minted)}",
            expires_at=moment + timedelta(minutes=2),
            max_minutes=max_minutes,
        )


def estimate_cost_usd(minutes: int, kind: str = "speech_to_speech") -> float:
    return round(minutes * PER_MINUTE_USD.get(kind, PER_MINUTE_USD["speech_to_speech"]), 2)


@dataclass(frozen=True)
class CapDecision:
    allowed: bool
    reason: str = ""
    minutes: int = 0
    estimate_usd: float = 0.0


def check_caps(
    *,
    enabled: bool,
    provider_configured: bool,
    requested_minutes: int,
    session_max: int,
    daily_cap: int,
    minutes_used_today: int,
    monthly_cap_usd: float,
    spent_this_month_usd: float,
    kind: str = "speech_to_speech",
) -> CapDecision:
    """Whether a voice session may start, and how long it may run. Pure.

    Refused with a sentence rather than silently shortened to nothing: a cap that is hit should
    say which cap, because the answer is a different action (wait, raise it, or use text).
    """
    if not enabled:
        return CapDecision(
            False,
            "Voice is off. Switch VOICE_ENABLED on once you have chosen a provider; the text mock works without it.",
        )
    if not provider_configured:
        return CapDecision(
            False, "No voice provider is configured (VOICE_PROVIDER and VOICE_API_KEY)."
        )
    minutes = min(max(requested_minutes, 1), session_max)
    left_today = daily_cap - minutes_used_today
    if left_today <= 0:
        return CapDecision(False, f"The daily voice limit of {daily_cap} minutes is used up.")
    minutes = min(minutes, left_today)
    estimate = estimate_cost_usd(minutes, kind)
    if spent_this_month_usd + estimate > monthly_cap_usd:
        return CapDecision(
            False,
            f"This session (about ${estimate:.2f}) would pass the monthly ceiling of ${monthly_cap_usd:.2f}.",
        )
    return CapDecision(True, "", minutes, estimate)
