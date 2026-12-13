"""Which angle and claim gets replies (ADR-111): arithmetic, floors, and no false winners."""

from __future__ import annotations

from app.domain import attribution as a
from app.services.insights.what_works import send_from


def _sends(n, refs, positive, silent=0, pending=0, bounced=0):
    out = [a.SentEmail(refs=refs, outcome="positive_interest") for _ in range(positive)]
    out += [a.SentEmail(refs=refs, outcome=a.CENSORED) for _ in range(silent)]
    out += [a.SentEmail(refs=refs) for _ in range(pending)]
    out += [a.SentEmail(refs=refs, outcome="bounce") for _ in range(bounced)]
    assert len(out) == n
    return out


def _group(report, dim, key):
    return next(g for g in report.dimensions[dim] if g.key == key)


def test_angle_comes_from_the_cited_evidence_only():
    assert a.angle_of(["pp1"]) == "proof"
    assert a.angle_of(["hook:ab"]) == "research"
    assert a.angle_of(["pp1", "hook:ab"]) == "proof_and_research"
    assert a.angle_of([]) == "generic"


def test_pending_and_bounces_are_not_in_the_rate():
    r = a.summarise(_sends(20, ("pp1",), positive=2, silent=6, pending=10, bounced=2))
    g = _group(r, "angle", "proof")
    assert (g.sent, g.settled, g.pending, g.ignored, g.positive) == (20, 8, 10, 2, 2)
    assert g.rate == 0.25


def test_no_rate_below_the_floor():
    r = a.summarise(_sends(4, ("pp1",), positive=1, silent=3))
    g = _group(r, "angle", "proof")
    assert g.rate is None and g.interval is None and not g.as_dict()["enough"]


def test_silence_is_counted_separately_not_as_a_rejection():
    r = a.summarise(_sends(10, ("pp1",), positive=0, silent=10))
    g = _group(r, "angle", "proof")
    assert g.silent == 10 and g.positive == 0 and g.settled == 10


def test_each_claim_is_its_own_group_and_an_email_counts_once_per_claim():
    sends = _sends(6, ("pp1", "hook:ab"), positive=3, silent=3)
    r = a.summarise(sends)
    assert _group(r, "claim", "pp1").sent == 6 and _group(r, "claim", "hook:ab").sent == 6
    assert _group(r, "angle", "proof_and_research").sent == 6


def test_a_clear_gap_with_enough_data_gives_a_hint_but_a_small_gap_does_not():
    clear = _sends(40, ("pp1",), positive=12, silent=28) + _sends(
        40, ("hook:z",), positive=1, silent=39
    )
    assert any("ahead" in h for h in a.summarise(clear).hints)
    close = _sends(40, ("pp1",), positive=5, silent=35) + _sends(
        40, ("hook:z",), positive=3, silent=37
    )
    assert not [h for h in a.summarise(close).hints if h.startswith("angle")]


def test_a_gap_on_few_sends_never_gives_a_hint():
    few = _sends(8, ("pp1",), positive=4, silent=4) + _sends(8, ("hook:z",), positive=0, silent=8)
    assert a.summarise(few).hints == []


def test_wilson_interval_is_sane():
    lo, hi = a.wilson(2, 20)
    assert 0 < lo < 0.1 < hi < 0.3
    assert a.wilson(0, 0) is None


def test_send_from_tolerates_odd_stored_claims():
    s = send_from(
        [{"text": "I built X", "evidence_ref": "pp2"}, "junk", {"text": 1}], None, "outreach"
    )
    assert s.refs == ("pp2",) and s.claim_texts == ("I built X",)
    assert send_from(None, None, "outreach").refs == ()
