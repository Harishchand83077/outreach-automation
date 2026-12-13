"""The edit ratio and its trend (ADR-112): arithmetic, and silent until there is enough."""

from __future__ import annotations

from app.domain import edit_trend as t


def test_unchanged_is_zero_and_rewritten_is_high():
    same = t.edit_ratio(
        before_subject="a b", before_body="x y z", after_subject="a b", after_body="x y z"
    )
    far = t.edit_ratio(
        before_subject="a b", before_body="x y z", after_subject="q", after_body="m n o p"
    )
    assert same == 0.0 and far > 0.8


def test_one_changed_word_is_a_small_ratio():
    r = t.edit_ratio(
        before_subject="Hello",
        before_body="I built a pipeline for you",
        after_subject="Hello",
        after_body="I built a pipeline for them",
    )
    assert 0 < r < 0.2


def _ap(ratio, edited=True, seg="outreach"):
    return t.Approval(ratio=ratio, edited=edited, segment=seg)


def test_no_trend_until_each_window_has_enough():
    out = t.trend([_ap(0.3)] * 6)
    assert out["recent_edit_ratio"] is not None and out["previous_edit_ratio"] is None
    assert out["change"] is None


def test_shrinking_edits_show_a_negative_change():
    old = [_ap(0.4)] * 10
    new = [_ap(0.1)] * 10
    out = t.trend(old + new)
    assert out["change"] == -0.3 and out["learn_target"] == 30
    assert out["edited"] == 20 and out["as_written"] == 0


def test_segments_report_nothing_below_the_floor():
    out = t.trend([_ap(0.2, seg="a")] * 6 + [_ap(0.5, seg="b")] * 2)
    assert out["by_segment"]["a"]["edit_ratio"] == 0.2
    assert out["by_segment"]["b"]["edit_ratio"] is None
