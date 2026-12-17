import pytest

from app.domain import compensation as c


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("CTC 12-18 LPA", [(1_200_000, 1_800_000, "INR")]),
        ("₹15L - ₹25L per annum", [(1_500_000, 2_500_000, "INR")]),
        ("INR 12,00,000 - 18,00,000", [(1_200_000, 1_800_000, "INR")]),
        ("$120k - $150k", [(120_000, 150_000, "USD")]),
        ("Win $5-10 off your first order", []),
        ("10-60 LPA", []),  # a range wider than 4x is a typo or two numbers, not a band
    ],
)
def test_stated_ranges_are_read(text, expected):
    assert c.extract_ranges(text) == expected


def _ev(low, high, currency="INR"):
    return c.Evidence("src", low, high, currency, "posting")


def test_too_little_evidence_gives_no_number():
    result = c.assess(evidence=[_ev(10, 20), _ev(12, 22)])

    assert result.floor is None and result.confidence == "none"
    assert "paste at least 3" in result.missing[0]


def test_a_band_comes_from_the_evidence_only():
    evidence = [_ev(10, 16), _ev(12, 20), _ev(14, 22), _ev(16, 26), _ev(18, 30)]

    result = c.assess(evidence=evidence, offer=9)

    assert result.floor == 14 and result.stretch == 26
    assert result.offer_position == "below"
    assert result.confidence == "medium"


def test_another_currency_is_left_out_never_converted():
    evidence = [_ev(10, 16), _ev(12, 20), _ev(14, 22), _ev(100, 200, "USD")]

    result = c.assess(evidence=evidence)

    assert result.count == 3 and result.left_out == 1
    assert any("another currency" in m for m in result.missing)


def test_level_words_are_understood():
    assert c.level_of("Senior Backend Engineer") == "senior"
    assert c.level_of("Engineering Manager") == "staff"
    assert c.level_of("Software Engineer") == "mid"
    assert c.level_for_years(3) == "mid"
