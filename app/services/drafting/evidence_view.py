"""The text behind each claim in a draft, for the reviewer to read (ADR-101).

A draft stores its claims as `{text, evidence_ref}`: a sentence the model asserted and the
persona proof point (`pp3`) or verified research hook (`hook:...`) it says it rests on. The
validator already resolves every ref before a draft can be approved; this only shows the
reviewer what each ref resolves *to*, next to the sentence, so a claim can be checked at a
glance instead of by hunting.

**No model, no network, no new decision.** It looks a ref up in the campaign's own stored
persona and in the hooks already returned with the draft. A ref that resolves to nothing is
reported as `evidence: None`: that is a real signal (the claim has nothing behind it) and is
never papered over.
"""

from __future__ import annotations

from typing import Any

MAX_EVIDENCE_CHARS = 600


def _points(persona: dict[str, Any] | None) -> dict[str, str]:
    """`pp1 -> text` from whichever list this campaign kind keeps its citable statements in."""
    found: dict[str, str] = {}
    for key in ("proof_points", "facts"):
        for item in (persona or {}).get(key) or []:
            if isinstance(item, dict) and item.get("id") and item.get("text"):
                found[str(item["id"])] = str(item["text"])
    return found


def claim_evidence(
    claims: list[Any] | None,
    *,
    persona: dict[str, Any] | None,
    hooks: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Each claim with the evidence its citation resolves to, and where that came from."""
    points = _points(persona)
    by_hook = {str(hook.get("id") or ""): hook for hook in (hooks or [])}
    out: list[dict[str, Any]] = []
    for claim in claims or []:
        if not isinstance(claim, dict):
            continue
        ref = str(claim.get("evidence_ref") or "")
        evidence: str | None = None
        source: str | None = None
        if ref.startswith("pp") and ref in points:
            evidence, source = points[ref], "your proof point"
        elif ref in by_hook:
            hook = by_hook[ref]
            text = f"{hook.get('text', '')} {hook.get('snippet', '')}".strip()
            evidence, source = (text or None), "research"
        out.append(
            {
                "text": str(claim.get("text") or ""),
                "evidence_ref": ref,
                "evidence": evidence[:MAX_EVIDENCE_CHARS] if evidence else None,
                "source": source,
            }
        )
    return out
