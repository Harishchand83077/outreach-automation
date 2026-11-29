"""The fuel gauge's arithmetic: real caps only, an estimate that says so (ADR-100)."""

from __future__ import annotations

import ast
from pathlib import Path

from app.domain.quota import fuel

ROOT = Path(__file__).resolve().parents[2]


class TestFuel:
    def test_no_cap_means_no_gauge_and_never_an_invented_ceiling(self):
        out = fuel(used=5_000, cap=None, hours_elapsed=10, hours_to_reset=14)
        assert out["cap"] is None
        assert out["remaining"] is None and out["fraction_used"] is None
        assert out["hours_to_empty"] is None
        assert out["runs_out_before_reset"] is False
        assert fuel(used=5_000, cap=0, hours_elapsed=10, hours_to_reset=14)["cap"] is None

    def test_a_full_tank_has_no_estimate(self):
        out = fuel(used=0, cap=100_000, hours_elapsed=6, hours_to_reset=18)
        assert out["remaining"] == 100_000
        assert out["fraction_used"] == 0.0
        assert out["hours_to_empty"] is None
        assert out["runs_out_before_reset"] is False

    def test_the_estimate_is_remaining_over_todays_average_pace(self):
        # 40k in 14h = ~2.86k/h; 60k left -> 21h; only 10h until reset, so it lasts.
        out = fuel(used=40_000, cap=100_000, hours_elapsed=14, hours_to_reset=10)
        assert out["hours_to_empty"] == 21.0
        assert out["runs_out_before_reset"] is False

    def test_it_warns_when_the_pace_would_empty_it_before_the_reset(self):
        # 80k in 8h = 10k/h; 20k left -> 2h; 16h until reset.
        out = fuel(used=80_000, cap=100_000, hours_elapsed=8, hours_to_reset=16)
        assert out["hours_to_empty"] == 2.0
        assert out["runs_out_before_reset"] is True

    def test_an_empty_tank_is_empty_now(self):
        out = fuel(used=120_000, cap=100_000, hours_elapsed=8, hours_to_reset=16)
        assert out["remaining"] == 0 and out["fraction_used"] == 1.0
        assert out["hours_to_empty"] == 0.0
        assert out["runs_out_before_reset"] is True

    def test_the_first_hour_is_not_projected_from_a_few_minutes(self):
        # 10k in the first 6 minutes must not read as 100k an hour.
        out = fuel(used=10_000, cap=100_000, hours_elapsed=0.1, hours_to_reset=23.9)
        assert out["hours_to_empty"] == 9.0  # treated as one hour: 90k / 10k


def test_it_is_pure_arithmetic():
    tree = ast.parse((ROOT / "app" / "domain" / "quota.py").read_text(encoding="utf-8"))
    imported = {
        node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module
    } | {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    assert imported <= {"__future__", "typing"}, imported
