"""Finding a company's own site and job board from pages we were allowed to read (ADR-126).

Pure: HTML in, plain answers out, no network. Everything returned is something a page *said*, never
a guess: a domain comes from a link on an article that names the company, a board from a link to
Greenhouse, Lever or Ashby on the company's own site. When nothing is found the answer is nothing,
because a guessed domain is a research run and an email about the wrong company (ADR-047).
"""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

#: Hosts that are never the company: where the story was published, or where everybody has a page.
_NOT_A_COMPANY = frozenset(
    {
        "linkedin.com",
        "twitter.com",
        "x.com",
        "facebook.com",
        "instagram.com",
        "youtube.com",
        "google.com",
        "apple.com",
        "medium.com",
        "github.com",
        "wikipedia.org",
        "t.co",
        "inc42.com",
        "yourstory.com",
        "techcrunch.com",
        "economictimes.com",
        "indiatimes.com",
        "entrackr.com",
        "livemint.com",
        "business-standard.com",
        "crunchbase.com",
        "tracxn.com",
        "wordpress.com",
        "blogspot.com",
        "feedburner.com",
        "gravatar.com",
        "googletagmanager.com",
        "cloudflare.com",
        "bit.ly",
        "lnkd.in",
        "whatsapp.com",
    }
)

_BOARD = (
    ("greenhouse", re.compile(r"^(?:job-)?boards(?:\.eu)?\.greenhouse\.io$")),
    ("lever", re.compile(r"^jobs\.lever\.co$")),
    ("ashby", re.compile(r"^jobs\.ashbyhq\.com$")),
)
_CAREERS = re.compile(r"\b(careers?|jobs|join us|work with us|we'?re hiring|open roles)\b", re.I)
_HREF = re.compile(r"""<a\b[^>]*?href=["']([^"'#]+)["'][^>]*>(.*?)</a>""", re.I | re.S)


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def _registrable(host: str) -> str:
    labels = host.split(".")
    if (
        len(labels) >= 3
        and labels[-2] in {"co", "com", "org", "net", "gov", "ac"}
        and len(labels[-1]) == 2
    ):
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def _tokens(name: str) -> list[str]:
    return [
        t
        for t in re.findall(r"[a-z0-9]{3,}", name.lower())
        if t not in {"the", "inc", "pvt", "ltd", "labs"}
    ]


def candidate_domains(html: str, company_name: str, page_url: str) -> list[str]:
    """Registrable domains linked from an article that look like `company_name`'s own site.

    A link counts only if its host contains a word of the company's name and is not a publisher,
    social or infrastructure host. Best match (most name words, shortest host) first.
    """
    words = _tokens(company_name)
    if not words:
        return []
    own = _registrable(_host(page_url))
    scored: dict[str, int] = {}
    for href, _ in _HREF.findall(html):
        host = _host(urljoin(page_url, href))
        if not host or "." not in host:
            continue
        domain = _registrable(host)
        if (
            domain == own
            or domain in _NOT_A_COMPANY
            or any(domain.endswith("." + n) for n in _NOT_A_COMPANY)
        ):
            continue
        hits = sum(1 for w in words if w in domain.split(".")[0] or w in host.split(".")[0])
        if hits:
            scored[domain] = max(scored.get(domain, 0), hits)
    return [d for d, _ in sorted(scored.items(), key=lambda kv: (-kv[1], len(kv[0]), kv[0]))][:3]


def find_boards(html: str, base_url: str) -> list[tuple[str, str]]:
    """`(source, slug)` for every Greenhouse, Lever or Ashby board the page links to."""
    found: list[tuple[str, str]] = []
    for href, _ in _HREF.findall(html):
        url = urlsplit(urljoin(base_url, href))
        host = (url.hostname or "").lower()
        parts = [p for p in url.path.split("/") if p]
        for source, pattern in _BOARD:
            if pattern.match(host) and parts and re.fullmatch(r"[A-Za-z0-9_-]{2,60}", parts[0]):
                pair = (source, parts[0].lower())
                if pair not in found:
                    found.append(pair)
    return found


def careers_links(html: str, base_url: str) -> list[str]:
    """Same-site links that look like a careers page, nearest the front of the page first."""
    site = _registrable(_host(base_url))
    out: list[str] = []
    for href, label in _HREF.findall(html):
        url = urljoin(base_url, href)
        if _registrable(_host(url)) != site or not url.lower().startswith(("http://", "https://")):
            continue
        text = re.sub(r"<[^>]+>", " ", label)
        if (_CAREERS.search(text) or _CAREERS.search(urlsplit(url).path)) and url not in out:
            out.append(url.split("#")[0])
    return out[:3]
