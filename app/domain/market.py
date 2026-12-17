"""Reading public market feeds: who raised money, who is hiring (ADR-123).

Pure: bytes and text in, plain records out, no network. A headline is untrusted public text
(hard rule 7): it is classified by rules and stored, never obeyed and never sent to a model.
A funding headline must say so plainly (a raise verb plus an amount or a named round); anything
that merely mentions money, such as a price hike, is not a funding event.
"""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

MAX_FEED_BYTES = 3 * 1024 * 1024

_RAISE = re.compile(
    r"^(?P<company>.{2,80}?)\s+(?:raises?|raised|secures?|secured|bags?|bagged|lands?|closes?|"
    r"mops up|picks up|gets|snags)\s+(?P<rest>.+)$",
    re.I,
)
_AMOUNT = re.compile(
    r"(?:\$|us\$|₹|rs\.?|inr)\s?\d[\d,.]*\s?(?:k|m|mn|million|b|bn|billion|cr|crore|lakh|l)?\b",
    re.I,
)
_ROUND = re.compile(r"\b(pre-?seed|seed|series\s+[a-h]|bridge round|angel round)\b", re.I)
_NOT_FUNDING = re.compile(
    r"\b(rates?|prices?|fees?|tariffs?|charges?|bar|alarm|concerns?|questions?|stakes?|eyebrows?)\b",
    re.I,
)
_LAYOFF = re.compile(r"\b(lays? off|laid off|layoffs?|shuts? down|shutting down)\b", re.I)
_INDIA = re.compile(
    r"\b(india|bengaluru|bangalore|mumbai|delhi|ncr|gurugram|gurgaon|noida|pune|hyderabad|"
    r"chennai|kolkata|ahmedabad|kochi|jaipur)\b",
    re.I,
)


@dataclass(frozen=True)
class MarketItem:
    kind: str  # funding | layoff | hiring
    external_id: str
    title: str
    url: str
    company_name: str
    amount_text: str
    summary: str
    observed_at: datetime | None


def _text(raw: str | None) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw or ""))).strip()


def classify_headline(title: str) -> tuple[str, str, str] | None:
    """(kind, company, amount) for a funding or layoff headline, else None."""
    clean = _text(title)
    if _LAYOFF.search(clean):
        return (
            "layoff",
            re.split(r"\s+(?:lays?|laid|shuts?|shutting)\b", clean, maxsplit=1, flags=re.I)[0][:80],
            "",
        )
    match = _RAISE.match(clean)
    if not match:
        return None
    rest = match.group("rest")
    if _NOT_FUNDING.search(rest[:30]):
        return None
    amount = _AMOUNT.search(rest[:60])
    if not amount and not _ROUND.search(rest[:60]):
        return None
    return (
        "funding",
        match.group("company").strip(" :-\u2013\u2014\"'"),
        amount.group(0) if amount else "",
    )


def _when(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        moment = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def parse_feed(data: bytes) -> list[MarketItem]:
    """Funding and layoff items from an RSS 2.0 feed. Anything else in the feed is ignored."""
    if len(data) > MAX_FEED_BYTES or b"<!ENTITY" in data:
        return []
    try:
        root = ET.fromstring(data)  # noqa: S314 -- entity declarations refused above
    except ET.ParseError:
        return []
    out: list[MarketItem] = []
    for node in root.iter("item"):
        title = _text(node.findtext("title"))
        link = (node.findtext("link") or "").strip()
        verdict = classify_headline(title)
        if not verdict or not link.startswith(("http://", "https://")):
            continue
        kind, company, amount = verdict
        out.append(
            MarketItem(
                kind=kind,
                external_id=(node.findtext("guid") or link).strip()[:200],
                title=title[:500],
                url=link[:2000],
                company_name=company[:300],
                amount_text=amount[:60],
                summary=_text(node.findtext("description"))[:600],
                observed_at=_when(node.findtext("pubDate")),
            )
        )
    return out


def parse_hn_hiring(thread: dict[str, object]) -> list[MarketItem]:
    """Top-level comments of a "Who is hiring?" thread, as hiring items.

    A comment is a vacancy by the thread's own convention; its first line is
    `Company | Role | Location | ...`.
    """
    out: list[MarketItem] = []
    for child in thread.get("children") or []:  # type: ignore[attr-defined]
        if not isinstance(child, dict) or not child.get("text"):
            continue
        body = html.unescape(re.sub(r"<p>|<br\s*/?>", "\n", str(child["text"])))
        body = re.sub(r"<[^>]+>", " ", body)
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in body.split("\n")]
        lines = [line for line in lines if line]
        if not lines:
            continue
        head = lines[0]
        company = head.split("|")[0].strip()[:300]
        out.append(
            MarketItem(
                kind="hiring",
                external_id=str(child.get("id")),
                title=head[:500],
                url=f"https://news.ycombinator.com/item?id={child.get('id')}",
                company_name=company,
                amount_text="",
                summary="\n".join(lines)[:2000],
                observed_at=None,
            )
        )
    return out


def is_india_relevant(text: str) -> bool:
    return bool(_INDIA.search(text))
