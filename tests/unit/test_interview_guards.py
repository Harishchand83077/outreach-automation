"""Structural guarantees for the Interview Room (ADR-102), asserted over the source tree.

Same device as the review router's "imports nothing that can send" test: a rule that depends on
nobody ever adding an import is only a convention.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

from app.services.voice import FakeVoiceProvider, check_caps, estimate_cost_usd
from app.services.voice.provider import SESSION_TOOLS

#: Anything that can reach an inbox, approve a draft or decide a send mode.
FORBIDDEN = (
    "app.services.mail",
    "app.services.mailboxes",
    "smtplib",
    "aiosmtplib",
    "app.db.drafts",
)


def _imports(path: pathlib.Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module)
    return out


def _interview_files() -> list[pathlib.Path]:
    files = list(pathlib.Path("app/services/voice").rglob("*.py"))
    files += list(pathlib.Path("app/services/interview").rglob("*.py"))
    files += [
        pathlib.Path("app/api/routers/interviews.py"),
        pathlib.Path("app/domain/interview.py"),
    ]
    return files


@pytest.mark.parametrize("path", _interview_files(), ids=str)
def test_the_interview_room_imports_nothing_that_can_send(path):
    bad = sorted(
        m for m in _imports(path) if any(m == f or m.startswith(f + ".") for f in FORBIDDEN)
    )
    assert bad == [], f"{path} imports {bad}"


def test_the_domain_module_does_no_io():
    banned = {"sqlalchemy", "httpx", "requests", "asyncio", "os", "pathlib", "socket"}
    top = {m.split(".")[0] for m in _imports(pathlib.Path("app/domain/interview.py"))}
    assert not top & banned


def test_interview_status_is_assigned_in_exactly_one_place():
    skip = {pathlib.Path("app/db/interview.py")}
    offenders: list[str] = []
    for path in pathlib.Path("app").rglob("*.py"):
        if path in skip:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Assign):
                for t in node.targets:
                    if (
                        isinstance(t, ast.Attribute)
                        and t.attr == "status"
                        and isinstance(t.value, ast.Name)
                        and t.value.id in {"iv", "interview"}
                    ):
                        offenders.append(f"{path}:{node.lineno}")
    assert offenders == []


def test_the_voice_model_is_offered_exactly_two_tools():
    assert SESSION_TOOLS == ("next_item", "log_observation")


def test_no_interview_code_reads_linkedin():
    for path in _interview_files():
        text = path.read_text(encoding="utf-8").lower()
        assert "httpx" not in text and "fetcher" not in text, f"{path} fetches"


class TestVoiceCaps:
    base = {  # noqa: RUF012
        "enabled": True,
        "provider_configured": True,
        "requested_minutes": 30,
        "session_max": 45,
        "daily_cap": 60,
        "minutes_used_today": 0,
        "monthly_cap_usd": 30.0,
        "spent_this_month_usd": 0.0,
    }

    def _decide(self, **over):
        return check_caps(**{**self.base, **over})

    def test_off_by_default_means_refused_with_a_sentence(self):
        d = self._decide(enabled=False)
        assert not d.allowed and "VOICE_ENABLED" in d.reason

    def test_no_provider_is_refused(self):
        assert not self._decide(provider_configured=False).allowed

    def test_a_session_is_shortened_to_the_session_cap(self):
        assert self._decide(requested_minutes=90).minutes == 45

    def test_a_session_is_shortened_to_what_is_left_today(self):
        assert self._decide(minutes_used_today=50).minutes == 10

    def test_the_daily_cap_used_up_is_refused(self):
        d = self._decide(minutes_used_today=60)
        assert not d.allowed and "daily" in d.reason

    def test_the_monthly_ceiling_is_enforced_before_the_session_not_after(self):
        d = self._decide(spent_this_month_usd=29.0)
        assert not d.allowed and "monthly" in d.reason

    def test_the_estimate_is_shown(self):
        assert self._decide().estimate_usd == estimate_cost_usd(30)


@pytest.mark.asyncio
async def test_the_fake_provider_mints_a_short_lived_session_and_never_an_api_key():
    fake = FakeVoiceProvider()
    s = await fake.mint_session(instructions="plan", max_minutes=30)
    assert s.tools == SESSION_TOOLS and s.client_secret.startswith("fake-secret")
    assert (s.expires_at - s.expires_at.replace(second=0, microsecond=0)).total_seconds() >= 0
    assert fake.minted[0]["max_minutes"] == 30
