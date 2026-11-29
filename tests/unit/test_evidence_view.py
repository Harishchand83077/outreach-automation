"""The text behind each claim, for the reviewer (ADR-101): a lookup, never a guess."""

from __future__ import annotations

import ast
from pathlib import Path

from app.services.drafting.evidence_view import MAX_EVIDENCE_CHARS, claim_evidence

ROOT = Path(__file__).resolve().parents[2]
PERSONA = {"proof_points": [{"id": "pp1", "text": "Rebuilt a payments pipeline at 3x throughput."}]}
HOOKS = [{"id": "hook:abc", "text": "Raised a Series A", "snippet": "led by Example Capital"}]


class TestClaimEvidence:
    def test_a_proof_point_resolves_to_its_text(self):
        out = claim_evidence(
            [{"text": "We rebuilt a pipeline.", "evidence_ref": "pp1"}], persona=PERSONA, hooks=[]
        )
        assert out == [
            {
                "text": "We rebuilt a pipeline.",
                "evidence_ref": "pp1",
                "evidence": "Rebuilt a payments pipeline at 3x throughput.",
                "source": "your proof point",
            }
        ]

    def test_a_job_hunt_fact_resolves_the_same_way(self):
        persona = {"facts": [{"id": "pp2", "text": "Shipped a RAG system."}]}
        out = claim_evidence([{"text": "x", "evidence_ref": "pp2"}], persona=persona, hooks=None)
        assert out[0]["evidence"] == "Shipped a RAG system."

    def test_a_research_hook_resolves_to_its_text_and_snippet(self):
        out = claim_evidence(
            [{"text": "Congrats on the round.", "evidence_ref": "hook:abc"}],
            persona=PERSONA,
            hooks=HOOKS,
        )
        assert out[0]["source"] == "research"
        assert out[0]["evidence"] == "Raised a Series A led by Example Capital"

    def test_a_citation_that_resolves_to_nothing_says_so(self):
        """Never papered over: a claim with nothing behind it is the thing a reviewer must see."""
        out = claim_evidence(
            [{"text": "x", "evidence_ref": "pp9"}, {"text": "y", "evidence_ref": "hook:zzz"}],
            persona=PERSONA,
            hooks=HOOKS,
        )
        assert [one["evidence"] for one in out] == [None, None]
        assert [one["source"] for one in out] == [None, None]

    def test_missing_or_malformed_input_is_harmless(self):
        assert claim_evidence(None, persona=None, hooks=None) == []
        out = claim_evidence(["not a dict", {"text": "a"}], persona=None, hooks=None)
        assert out == [{"text": "a", "evidence_ref": "", "evidence": None, "source": None}]

    def test_long_evidence_is_cut(self):
        persona = {"proof_points": [{"id": "pp1", "text": "z" * 2000}]}
        out = claim_evidence([{"text": "a", "evidence_ref": "pp1"}], persona=persona, hooks=None)
        assert len(out[0]["evidence"]) == MAX_EVIDENCE_CHARS


def test_it_imports_no_model_network_or_database():
    tree = ast.parse(
        (ROOT / "app" / "services" / "drafting" / "evidence_view.py").read_text("utf-8")
    )
    imported = {
        node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module
    } | {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    assert imported <= {"__future__", "typing"}, imported
