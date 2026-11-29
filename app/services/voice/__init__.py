"""Voice for the Interview Room (ADR-102).

The browser talks to a realtime model directly; the API only **mints a short-lived session,
supplies the plan, enforces caps and stores the transcript**. This package imports nothing that
can send mail, approve a draft or change a send setting, and a structural test asserts it.
"""

from app.services.voice.provider import (
    CapDecision,
    FakeVoiceProvider,
    VoiceProvider,
    VoiceSession,
    check_caps,
    estimate_cost_usd,
)

__all__ = [
    "CapDecision",
    "FakeVoiceProvider",
    "VoiceProvider",
    "VoiceSession",
    "check_caps",
    "estimate_cost_usd",
]
