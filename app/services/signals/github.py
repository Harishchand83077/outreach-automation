"""Public GitHub activity for a watched organisation (ADR-115).

One unauthenticated GET per organisation per day against GitHub's documented public events
endpoint, well inside its limit of 60 requests an hour per address. No token is used, so there is
no secret to hold and no account to rotate (hard rule 8). Nothing is stored except the signal.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

import httpx

API = "https://api.github.com/orgs/{org}/events?per_page=100"
_ORG = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")


class GithubUnavailable(Exception):
    """Transient: rate limited, down or timed out. Retried, not recorded as 'no activity'."""


class GithubRefused(Exception):
    """Permanent: no such organisation or no public events. Said on the row, not retried."""


def valid_org(raw: str) -> bool:
    return bool(_ORG.match(raw or ""))


async def push_times(org: str, *, client: httpx.AsyncClient | None = None) -> list[datetime]:
    if not valid_org(org):
        raise GithubRefused("not a valid GitHub organisation name")
    own = client is None
    http = client or httpx.AsyncClient(timeout=10.0)
    try:
        try:
            response = await http.get(
                API.format(org=org),
                headers={"Accept": "application/vnd.github+json", "User-Agent": "outreach-signals"},
            )
        except httpx.HTTPError as exc:
            raise GithubUnavailable(str(exc)) from exc
    finally:
        if own:
            await http.aclose()
    if response.status_code in (403, 429) or response.status_code >= 500:
        raise GithubUnavailable(f"GitHub answered {response.status_code}")
    if response.status_code == 404:
        raise GithubRefused("GitHub has no public organisation with that name")
    if response.status_code != 200:
        raise GithubRefused(f"GitHub answered {response.status_code}")
    try:
        rows = response.json()
    except ValueError as exc:
        raise GithubUnavailable("GitHub returned something that was not JSON") from exc
    out: list[datetime] = []
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict) and row.get("type") == "PushEvent":
            raw = str(row.get("created_at") or "")
            try:
                out.append(datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(UTC))
            except ValueError:
                continue
    return out
