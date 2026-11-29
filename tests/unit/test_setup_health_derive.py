"""Setup's truth model: a pure function, and the rule that it never reaches anything (ADR-097)."""

from __future__ import annotations

import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.services.setup_health import FRESH, Probe, derive

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
ROOT = Path(__file__).resolve().parents[2]
FILES = (
    ROOT / "app" / "services" / "setup_health.py",
    ROOT / "app" / "api" / "routers" / "setup.py",
)


def state(**kw) -> str:
    return derive(Probe("x", **kw), now=NOW)["state"]


class TestDerive:
    def test_no_backing_field_is_unknown_never_guessed(self):
        assert state(configured=None) == "unknown"
        # Even with problems and a success on record: an unreadable step stays unknown.
        assert state(configured=None, problems=("p",), verified_at=NOW) == "unknown"

    def test_not_configured_is_off(self):
        assert state(configured=False) == "off"

    def test_configured_with_no_evidence_is_not_called_working(self):
        assert state(configured=True) == "configured"

    def test_a_recent_success_is_verified(self):
        assert state(configured=True, verified_at=NOW - timedelta(days=1)) == "verified"

    def test_an_old_success_is_not_evidence_for_today(self):
        assert state(configured=True, verified_at=NOW - FRESH - timedelta(days=1)) == "configured"

    def test_an_open_problem_beats_a_recent_success(self):
        """The defect this exists for: Done while eleven expiry alerts were open."""
        assert (
            state(configured=True, verified_at=NOW, problems=("connection expired",)) == "attention"
        )

    def test_a_problem_on_something_never_set_up_still_needs_attention(self):
        assert state(configured=False, problems=("a campaign link is the webhook",)) == "attention"

    def test_the_fix_location_travels_with_the_step(self):
        out = derive(Probe("x", configured=True, problems=("p",), fix_to="/campaigns/abc"), now=NOW)
        assert out["fix_to"] == "/campaigns/abc"
        assert derive(Probe("x", configured=True), now=NOW)["fix_to"] is None

    def test_problem_text_is_trimmed(self):
        out = derive(Probe("x", configured=True, problems=("a" * 500,)), now=NOW)
        assert len(out["problems"][0]) == 200


def _imports(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    return names


class TestItReachesNothing:
    """Setup is read-only: no provider, no HTTP, no SMTP, and no send-mode decision."""

    def test_the_service_and_route_import_no_client_provider_or_smtp(self):
        forbidden = (
            "httpx",
            "aiosmtplib",
            "smtplib",
            "requests",
            "dns",
            "contacts.providers",
            "contacts.lookup",
            "mail.smtp",
            "services.llm",
            "research.search",
        )
        for path in FILES:
            for name in _imports(path):
                assert not any(bad in name for bad in forbidden), (path.name, name)

    def test_it_never_enqueues_or_decides_a_send_mode(self):
        for path in FILES:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            called = {
                node.func.attr
                if isinstance(node.func, ast.Attribute)
                else getattr(node.func, "id", "")
                for node in ast.walk(tree)
                if isinstance(node, ast.Call)
            }
            assert "enqueue" not in called
            assert "effective_send_mode" not in called
            names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
            assert "SEND_MODE" not in names
