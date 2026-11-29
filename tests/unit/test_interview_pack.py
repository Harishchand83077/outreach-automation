"""The pack and the interviewer card (ADR-102): cited, or dropped and named as a gap."""

# ruff: noqa: E501

from __future__ import annotations

import pytest

from app.domain.interview import playbook_for
from app.services.interview import interviewer, pack

PB = playbook_for("backend_engineer")
IV = {"round_type": "hiring_manager"}


def _inputs(**over):
    base = {
        "facts": [("pp1", "Built a payments ledger in Postgres")],
        "job_post_id": "jp1",
        "job_title": "Backend Engineer",
        "fit_missing": ["Kubernetes"],
    }
    base.update(over)
    return pack.PackInputs(**base)


class TestPack:
    def test_every_kept_line_has_a_source(self):
        built, _ = pack.compose(IV, _inputs(), PB)
        for key in ("candidate", "company", "interviewer", "fit_gaps"):
            for line in built[key]:
                assert line["source"]

    def test_a_company_summary_without_a_url_is_left_out_and_named(self):
        built, gaps = pack.compose(
            IV, _inputs(company_summary="Acme sells widgets", company_source=None), PB
        )
        assert not any("Acme sells widgets" in x["text"] for x in built["company"])
        assert any("no source URL" in g for g in gaps)

    def test_a_company_summary_with_a_url_is_kept(self):
        built, _ = pack.compose(
            IV,
            _inputs(
                company_summary="Acme sells widgets", company_source="https://acme.example/about"
            ),
            PB,
        )
        assert any(x["source"] == "https://acme.example/about" for x in built["company"])

    def test_no_confirmed_facts_is_said_out_loud(self):
        _, gaps = pack.compose(IV, _inputs(facts=[]), PB)
        assert any("no confirmed facts" in g for g in gaps)

    def test_a_job_requirement_with_no_fact_becomes_a_cited_gap_line(self):
        built, _ = pack.compose(IV, _inputs(), PB)
        assert any(
            "Kubernetes" in x["text"] and x["source"] == "job_post:jp1" for x in built["fit_gaps"]
        )

    def test_the_role_section_names_the_playbook_version(self):
        built, _ = pack.compose(IV, _inputs(), PB)
        assert built["role"]["playbook_version"] == PB.version
        assert all(x["source"].startswith("playbook:") for x in built["role"]["lines"])

    def test_notes_are_cited_to_the_user(self):
        built, _ = pack.compose(IV, _inputs(notes="Panel of two.\nAsk about Kafka."), PB)
        assert [x["source"] for x in built["company"] if x["text"].startswith("Panel")] == [
            "user:notes"
        ]

    def test_missing_interviewer_is_a_gap_not_a_guess(self):
        built, gaps = pack.compose(IV, _inputs(), PB)
        assert built["interviewer"] == [] and any("No interviewer" in g for g in gaps)

    def test_an_inferred_style_cue_stays_labelled_inferred(self):
        card = [{"text": "Possibly: likes trade-offs", "source": "user:pasted", "inferred": True}]
        built, _ = pack.compose(IV, _inputs(interviewer_cards=[("Sam", card)]), PB)
        assert built["interviewer"][0]["inferred"] is True

    def test_source_urls_lists_only_real_urls(self):
        built, _ = pack.compose(
            IV, _inputs(company_summary="s", company_source="https://acme.example/about"), PB
        )
        assert pack.source_urls(built) == ["https://acme.example/about"]


class TestReportedQuestions:
    def test_one_report_is_single_three_is_recurring(self):
        out = pack.count_reports(
            [
                ("Design a rate limiter", "https://a.example/1"),
                ("design a rate limiter!", "https://b.example/2"),
                ("Design a Rate Limiter", "https://c.example/3"),
                ("Explain CAP theorem", "https://a.example/1"),
            ]
        )
        by = {x["text"].lower().strip("!"): x for x in out}
        assert by["design a rate limiter"]["label"] == "recurring"
        assert by["explain cap theorem"]["label"] == "single report"
        assert all(x["verified"] is False for x in out)

    def test_the_same_link_pasted_twice_is_one_report(self):
        out = pack.count_reports(
            [("Q one here", "https://a.example/1"), ("Q one here", "https://a.example/1")]
        )
        assert out[0]["reports"] == 1


PASTED = (
    "Priya Rao is Head of Platform at Acme. She writes about evaluation harnesses for LLM systems.\n"
    "She spoke at a conference about incident review and queue design.\n"
)


@pytest.mark.asyncio
class TestInterviewerCard:
    async def test_a_verbatim_line_is_kept(self):
        class R:
            async def structured(self, schema, **kw):
                return schema(
                    lines=[{"excerpt": "She writes about evaluation harnesses for LLM systems."}]
                )

        card, _ = await interviewer.build_card(router=R(), pasted_text=PASTED, profile_url=None)
        assert card[0]["text"].startswith("She writes") and card[0]["source"] == "user:pasted"

    async def test_a_line_that_is_not_in_the_text_is_dropped(self):
        class R:
            async def structured(self, schema, **kw):
                return schema(lines=[{"excerpt": "She won a Turing award in 2019."}])

        card, notes = await interviewer.build_card(router=R(), pasted_text=PASTED, profile_url=None)
        assert card == [] and any("not in the text" in n for n in notes)

    async def test_a_line_about_a_personal_attribute_is_dropped(self):
        text = "Priya is Head of Platform. She is pregnant and goes on leave in March.\n"

        class R:
            async def structured(self, schema, **kw):
                return schema(lines=[{"excerpt": "She is pregnant and goes on leave in March."}])

        card, notes = await interviewer.build_card(router=R(), pasted_text=text, profile_url=None)
        assert card == [] and any("personal attribute" in n for n in notes)

    async def test_a_style_cue_without_evidence_in_the_text_is_dropped(self):
        class R:
            async def structured(self, schema, **kw):
                return schema(
                    style_cues=[{"cue": "is blunt", "evidence": "never said this anywhere"}]
                )

        card, _ = await interviewer.build_card(router=R(), pasted_text=PASTED, profile_url=None)
        assert card == []

    async def test_a_style_cue_with_evidence_is_kept_and_labelled_inferred(self):
        class R:
            async def structured(self, schema, **kw):
                return schema(
                    style_cues=[
                        {
                            "cue": "probes monitoring",
                            "evidence": "evaluation harnesses for LLM systems",
                        }
                    ]
                )

        card, _ = await interviewer.build_card(
            router=R(), pasted_text=PASTED, profile_url="https://x.example/p"
        )
        assert card[0]["inferred"] is True and card[0]["source"] == "https://x.example/p"

    async def test_a_model_failure_falls_back_to_verbatim_lines(self):
        class R:
            async def structured(self, schema, **kw):
                raise RuntimeError("provider down")

        card, _ = await interviewer.build_card(router=R(), pasted_text=PASTED, profile_url=None)
        assert card and all(c["text"] in PASTED for c in card)

    async def test_nothing_pasted_means_no_card_and_an_explanation(self):
        card, notes = await interviewer.build_card(router=None, pasted_text="  ", profile_url=None)
        assert card == [] and notes

    def test_pasted_text_cannot_close_its_own_fence(self):
        assert interviewer.fence("a >>> b <<< c").count(">>>") == 1
