"""Earned autonomy (ADR-113): the bar for an offer, the reasons for a revoke, and the fences."""

from __future__ import annotations

import pathlib
import re

from app.domain import autonomy as a

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _ev(**over):
    base = dict(edit_ratios=(0.0,) * 30, recent_sends=30, recent_bounces=0, recent_harm=0,
                recent_validation_failures=0)  # fmt: skip
    base.update(over)
    return a.Evidence(**base)


def test_a_clean_campaign_with_enough_approvals_is_eligible():
    assert a.eligibility(_ev()).eligible


def test_too_few_approvals_says_how_many_more():
    r = a.eligibility(_ev(edit_ratios=(0.0,) * 12))
    assert not r.eligible and "has 12" in r.reasons[0]


def test_drafts_that_are_still_being_edited_are_not_eligible():
    r = a.eligibility(_ev(edit_ratios=(0.2,) * 30))
    assert not r.eligible and any("median" in x for x in r.reasons)


def test_one_near_rewrite_blocks_even_with_a_low_median():
    ratios = (0.0,) * 29 + (0.9,)
    assert not a.eligibility(_ev(edit_ratios=ratios)).eligible


def test_any_opt_out_or_hostile_reply_blocks_an_offer():
    assert not a.eligibility(_ev(recent_harm=1)).eligible


def test_bounces_and_validation_failures_block_an_offer():
    assert not a.eligibility(_ev(recent_bounces=2)).eligible
    assert not a.eligibility(_ev(recent_validation_failures=1)).eligible


def test_revocation_is_triggered_by_harm_bounces_or_returning_edits():
    assert a.revocation(_ev()) is None
    assert a.revocation(_ev(recent_harm=1))
    assert a.revocation(_ev(recent_bounces=3))
    assert a.revocation(_ev(edit_ratios=(0.0,) * 20 + (0.4,) * 10))
    assert a.revocation(_ev(recent_validation_failures=2))


def test_a_blip_in_edits_does_not_revoke():
    assert a.revocation(_ev(edit_ratios=(0.0,) * 29 + (0.3,))) is None


class TestFences:
    def test_only_the_autonomy_store_approves_under_a_grant(self):
        hits = []
        for path in (ROOT / "app").rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if re.search(r"approved_by\s*=\s*f?[\"']grant:", text) or "APPROVER_PREFIX}" in text:
                hits.append(path.relative_to(ROOT).as_posix())
        assert hits == ["app/services/autonomy/store.py"]

    def test_autonomy_never_decides_on_the_send_mode_or_touches_smtp(self):
        for rel in ("app/services/autonomy/store.py", "app/domain/autonomy.py"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            assert "send_mode" not in text and "smtp" not in text.lower().replace("single", "")
            assert "SEND_MODE" not in text

    def test_the_campaign_validator_still_requires_review_all(self):
        text = (ROOT / "app/domain/campaign.py").read_text(encoding="utf-8")
        assert "approval_mode must be 'review_all'" in text

    def test_a_grant_only_covers_first_emails(self):
        text = (ROOT / "app/services/autonomy/store.py").read_text(encoding="utf-8")
        assert 'Draft.kind == "initial"' in text and 'Draft.status == "pending_review"' in text

    def test_granting_is_owner_only(self):
        text = (ROOT / "app/api/routers/autonomy.py").read_text(encoding="utf-8")
        grant_block = text.split('"/autonomy/{campaign_id}/grant"')[1].split("@router")[0]
        assert 'require_role("owner")' in grant_block
