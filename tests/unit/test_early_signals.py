"""Earlier signs of hiring (ADR-115): bursts are arithmetic, the poller never invents one."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx

from app.domain import early_signals as e
from app.services.signals import github

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)


def _days_ago(*days):
    return [NOW - timedelta(days=d, hours=1) for d in days]


def test_a_burst_needs_both_volume_and_a_jump_over_their_own_baseline():
    quiet_then_busy = _days_ago(*([1] * 5 + [2] * 5), *([10] * 3), *([17] * 3))
    burst = e.commit_burst(quiet_then_busy, now=NOW)
    assert burst is not None and burst.recent == 10 and "approximate" in burst.title


def test_steady_activity_is_not_a_burst():
    steady = _days_ago(*([1] * 9), *([10] * 9), *([17] * 9), *([24] * 9))
    assert e.commit_burst(steady, now=NOW) is None


def test_a_few_pushes_are_never_a_burst_even_from_zero():
    assert e.commit_burst(_days_ago(1, 2, 3), now=NOW) is None


def test_future_dated_events_are_ignored():
    assert e.commit_burst([NOW + timedelta(days=1)] * 20, now=NOW) is None


def test_every_manual_kind_has_a_reason_and_a_freshness_window():
    for kind in e.MANUAL_KINDS:
        assert e.why_it_matters(kind)
    assert e.is_fresh("funding", NOW - timedelta(days=30), NOW)
    assert not e.is_fresh("commit_burst", NOW - timedelta(days=30), NOW)


@pytest.mark.asyncio
class TestGithub:
    async def test_only_push_events_count(self):
        body = [
            {"type": "PushEvent", "created_at": "2026-12-12T10:00:00Z"},
            {"type": "WatchEvent", "created_at": "2026-12-12T10:00:00Z"},
            {"type": "PushEvent", "created_at": "garbage"},
        ]
        with respx.mock:
            respx.get("https://api.github.com/orgs/acme/events?per_page=100").mock(
                return_value=httpx.Response(200, json=body)
            )
            assert len(await github.push_times("acme")) == 1

    async def test_rate_limit_is_transient_and_unknown_org_is_permanent(self):
        with respx.mock:
            respx.get("https://api.github.com/orgs/acme/events?per_page=100").mock(
                return_value=httpx.Response(403)
            )
            respx.get("https://api.github.com/orgs/nope/events?per_page=100").mock(
                return_value=httpx.Response(404)
            )
            with pytest.raises(github.GithubUnavailable):
                await github.push_times("acme")
            with pytest.raises(github.GithubRefused):
                await github.push_times("nope")

    async def test_a_hostile_org_name_never_reaches_the_network(self):
        with pytest.raises(github.GithubRefused):
            await github.push_times("../../user")
