"""What a role pays, from evidence and only from evidence (ADR-122).

Pure: no I/O, no clock. Every number in an assessment is a stated range somebody wrote down, in a
posting we saved, a benchmark the owner pasted with its source, or the owner's own offer. Nothing
is estimated by a model and no currency is converted, because an invented rate is a fact about the
market that nobody checked (hard rule 6 in spirit). When there is too little evidence the result
says so and says what to paste, rather than producing a number.

What is *not* a number here, on purpose: company stage, funding, city and level. They change what
a fair ask is, but by how much is a judgement, so they are returned as plain notes beside the
evidence for the owner to weigh.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from statistics import median

from app.domain.interview import infer_role_family

#: Fewer matching ranges than this and no band is offered.
MIN_EVIDENCE = 3

_NUM = r"(\d{1,3}(?:,\d{2,3})+|\d+(?:\.\d+)?)"
_LAKH = re.compile(
    rf"(?:₹|rs\.?|inr)?\s*{_NUM}\s*(?:l|lpa|lakhs?)?\s*(?:-|\u2013|\u2014|to)\s*(?:₹|rs\.?|inr)?\s*{_NUM}\s*"
    r"(?:l\b|lpa|lakhs?)",
    re.I,
)
_FULL_INR = re.compile(
    rf"(?:₹|rs\.?|inr)\s*{_NUM}\s*(?:-|\u2013|\u2014|to)\s*(?:₹|rs\.?|inr)?\s*{_NUM}", re.I
)
_USD = re.compile(rf"\$\s*{_NUM}\s*(k)?\s*(?:-|\u2013|\u2014|to)\s*\$?\s*{_NUM}\s*(k)?", re.I)

_LEVELS = (
    ("intern", re.compile(r"\bintern(ship)?\b", re.I)),
    ("junior", re.compile(r"\b(junior|jr\.?|associate|graduate|entry)\b", re.I)),
    ("senior", re.compile(r"\b(senior|sr\.?)\b", re.I)),
    ("staff", re.compile(r"\b(staff|principal|lead|architect|head|director|manager)\b", re.I)),
)


@dataclass(frozen=True)
class Evidence:
    source: str
    low: float
    high: float
    currency: str
    kind: str  # posting | benchmark | offer
    note: str = ""


@dataclass(frozen=True)
class Assessment:
    currency: str
    count: int
    floor: float | None
    mid: float | None
    stretch: float | None
    offer_position: str | None
    confidence: str
    evidence: tuple[Evidence, ...]
    left_out: int
    notes: tuple[str, ...] = field(default_factory=tuple)
    missing: tuple[str, ...] = field(default_factory=tuple)


def _num(raw: str) -> float:
    return float(raw.replace(",", ""))


def extract_ranges(text: str) -> list[tuple[float, float, str]]:
    """Stated pay ranges in `text`, as (low, high, currency) with INR in rupees a year."""
    found: list[tuple[float, float, str]] = []
    spans: list[tuple[int, int]] = []
    for match in _LAKH.finditer(text):
        low, high = _num(match.group(1)) * 100_000, _num(match.group(2)) * 100_000
        found.append((low, high, "INR"))
        spans.append(match.span())
    for match in _FULL_INR.finditer(text):
        if any(a <= match.start() < b for a, b in spans):
            continue
        low, high = _num(match.group(1)), _num(match.group(2))
        if low >= 100_000:  # a full rupee figure, not "₹15-25" read before the lakh marker
            found.append((low, high, "INR"))
    for match in _USD.finditer(text):
        low = _num(match.group(1)) * (1000 if match.group(2) else 1)
        high = _num(match.group(3)) * (1000 if match.group(4) else 1)
        if low >= 20_000:  # a salary, not a "$5-10 off" coupon
            found.append((low, high, "USD"))
    return [(lo, hi, cur) for lo, hi, cur in found if 0 < lo <= hi <= lo * 4]


def level_of(title: str) -> str:
    for name, pattern in _LEVELS:
        if pattern.search(title):
            return name
    return "mid"


def level_for_years(years: float | None) -> str | None:
    if years is None:
        return None
    return "junior" if years < 2 else "mid" if years < 5 else "senior" if years < 9 else "staff"


def same_role(a: str, b: str) -> bool:
    return infer_role_family(a) == infer_role_family(b)


def assess(
    *,
    evidence: list[Evidence],
    currency: str = "INR",
    offer: float | None = None,
    notes: tuple[str, ...] = (),
) -> Assessment:
    """A band from the evidence in `currency`, and where an offer sits against it."""
    usable = [e for e in evidence if e.currency == currency and e.kind != "offer"]
    left_out = len([e for e in evidence if e.currency != currency and e.kind != "offer"])
    missing: list[str] = []
    if len(usable) < MIN_EVIDENCE:
        missing.append(
            f"Only {len(usable)} matching range(s) in {currency}; paste at least {MIN_EVIDENCE} "
            "benchmarks for this role and city, each with its source."
        )
        return Assessment(
            currency,
            len(usable),
            None,
            None,
            None,
            None,
            "none",
            tuple(usable),
            left_out,
            notes,
            tuple(missing),
        )
    lows = sorted(e.low for e in usable)
    highs = sorted(e.high for e in usable)
    mids = [(e.low + e.high) / 2 for e in usable]
    floor, mid = median(lows), median(mids)
    stretch = highs[min(len(highs) - 1, int(0.75 * len(highs)))]
    position = None
    if offer is not None:
        position = "below" if offer < floor else "above" if offer > stretch else "within"
    spread = (stretch - floor) / mid if mid else 1
    confidence = (
        "high" if len(usable) >= 8 and spread < 0.6 else "medium" if len(usable) >= 5 else "low"
    )
    if left_out:
        missing.append(f"{left_out} range(s) in another currency were left out, not converted.")
    return Assessment(
        currency,
        len(usable),
        floor,
        mid,
        stretch,
        position,
        confidence,
        tuple(usable),
        left_out,
        notes,
        tuple(missing),
    )
