"""The send forecast uses the sender's own scheduling code and has no side effects (ADR-097)."""

from __future__ import annotations

import ast
from datetime import UTC, date, datetime
from pathlib import Path

from app.domain.campaign import CampaignSettings
from app.domain.forecast import MailboxTerms, forecast

ROOT = Path(__file__).resolve().parents[2]
SETTINGS = CampaignSettings()  # Mon-Fri 10:00-17:30 Asia/Kolkata, cap 100
FULL = MailboxTerms(
    warmup_started_on=None, warmup_start=20, warmup_step=10, warmup_step_days=2, daily_cap=None
)


def utc(y, m, d, hh, mm=0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=UTC)


# 2026-11-30 is a Monday. 04:30 UTC = 10:00 IST.
MON_0900_IST = utc(2026, 11, 30, 3, 30)
MON_1100_IST = utc(2026, 11, 30, 5, 30)
FRI_1800_IST = utc(2026, 12, 4, 12, 30)
SAT_1100_IST = utc(2026, 12, 5, 5, 30)


class TestWhenItWouldSend:
    def test_inside_the_window_it_goes_now(self):
        out = forecast(settings=SETTINGS, box=FULL, sent_today=0, now=MON_1100_IST)
        assert out["in_window_at"] is True
        assert out["would_send_at"] == MON_1100_IST.isoformat()
        assert out["waited_for"] == []

    def test_before_the_window_it_waits_for_it_to_open(self):
        out = forecast(settings=SETTINGS, box=FULL, sent_today=0, now=MON_0900_IST)
        assert out["in_window_at"] is False
        assert out["would_send_local"] == "Mon 30 Nov 10:00"
        assert "outside the send window" in out["waited_for"]

    def test_after_the_window_on_friday_it_waits_for_monday(self):
        out = forecast(settings=SETTINGS, box=FULL, sent_today=0, now=FRI_1800_IST)
        assert out["would_send_local"] == "Mon 07 Dec 10:00"

    def test_a_weekend_is_skipped(self):
        out = forecast(settings=SETTINGS, box=FULL, sent_today=0, now=SAT_1100_IST)
        assert out["would_send_local"] == "Mon 07 Dec 10:00"

    def test_a_used_up_cap_pushes_it_to_the_next_send_day(self):
        out = forecast(settings=SETTINGS, box=FULL, sent_today=100, now=MON_1100_IST)
        assert out["would_send_local"] == "Tue 01 Dec 10:00"
        assert any("daily cap of 100" in reason for reason in out["waited_for"])

    def test_an_approval_time_can_differ_from_now(self):
        """The draggable 'now': the answer is for `at`, not the clock."""
        out = forecast(settings=SETTINGS, box=FULL, sent_today=0, now=MON_1100_IST, at=FRI_1800_IST)
        assert out["would_send_local"] == "Mon 07 Dec 10:00"


class TestTheWeek:
    def test_seven_days_with_weekends_not_sending(self):
        out = forecast(settings=SETTINGS, box=FULL, sent_today=3, now=MON_1100_IST)
        assert [d["weekday"] for d in out["days"]] == [
            "Mon",
            "Tue",
            "Wed",
            "Thu",
            "Fri",
            "Sat",
            "Sun",
        ]
        assert [d["sends"] for d in out["days"]] == [True] * 5 + [False] * 2
        assert out["days"][5]["cap"] == 0
        assert out["days"][0]["used"] == 3

    def test_warmup_raises_the_cap_with_business_days(self):
        box = MailboxTerms(
            warmup_started_on=date(2026, 11, 30),
            warmup_start=20,
            warmup_step=10,
            warmup_step_days=2,
            daily_cap=100,
        )
        out = forecast(settings=SETTINGS, box=box, sent_today=0, now=MON_1100_IST)
        caps = [d["cap"] for d in out["days"][:5]]
        assert caps == [20, 20, 30, 30, 40]
        assert out["cap_today"] == 20


def test_it_is_pure_and_imports_no_io():
    tree = ast.parse((ROOT / "app" / "domain" / "forecast.py").read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    assert not any(
        bad in name
        for name in names
        for bad in ("sqlalchemy", "httpx", "smtplib", "app.db", "app.services")
    ), names
