"""The interview knowledge base's rules (ADR-105): what may enter and how it is ranked."""

from __future__ import annotations

from app.domain import knowledge as k
from app.domain.interview import SeedQuestion, build_plan, playbook_for


def _p(**over):
    base = dict(
        kind="question",
        role_family="genai_engineer",
        text="How would you evaluate a retrieval pipeline that gives plausible but wrong answers?",
        source_url="https://example.com/interview-notes",
    )
    base.update(over)
    return k.PassageIn(**base)


class TestWhatMayEnter:
    def test_a_good_passage_is_accepted_and_cleaned(self):
        out, why = k.check(_p(company_domain="https://www.Acme.example/"))
        assert why is None and out is not None
        assert out.company_domain == "acme.example"

    def test_every_passage_needs_a_source_address(self):
        assert k.check(_p(source_url=""))[1]
        assert k.check(_p(source_url="not a url"))[1]
        assert k.check(_p(source_url="ftp://example.com/x"))[1]

    def test_a_linkedin_address_is_accepted_as_a_source_only(self):
        """ADR-106: the owner reads the page; storing its address is allowed. Nothing fetches it."""
        out, why = k.check(_p(source_url="https://www.linkedin.com/company/acme"))
        assert why is None and out is not None

    def test_contact_details_are_redacted_before_storage(self):
        out, _ = k.check(
            _p(text="Ask for Sam at sam@acme.example or +91 98765 43210 about the take-home round.")
        )
        assert "sam@acme" not in out.text and "98765" not in out.text

    def test_unknown_kind_family_and_round_are_refused(self):
        assert k.check(_p(kind="gossip"))[1]
        assert k.check(_p(role_family="astronaut"))[1]
        assert k.check(_p(round_type="coffee_chat"))[1]

    def test_a_protected_attribute_is_refused(self):
        _, why = k.check(_p(text="They asked how old I was and whether I plan to have children."))
        assert why

    def test_too_short_and_too_long_are_refused(self):
        assert k.check(_p(text="Tell me."))[1]
        assert k.check(_p(text="word " * 400))[1]


class TestChunkingAndIdentity:
    def test_paragraphs_become_passages_and_long_ones_split_on_sentences(self):
        text = "First paragraph that is long enough to keep.\n\n" + ("A sentence here. " * 120)
        parts = k.chunk(text)
        assert parts[0].startswith("First paragraph")
        assert all(len(p) <= k.MAX_PASSAGE_CHARS for p in parts) and len(parts) >= 3

    def test_the_same_words_are_one_passage(self):
        a = k.content_hash("How do you  evaluate RAG?", "acme.example", "genai_engineer")
        b = k.content_hash("how do you evaluate rag", "acme.example", "genai_engineer")
        assert a == b
        assert a != k.content_hash("how do you evaluate rag", "other.example", "genai_engineer")


class TestSearchTerms:
    def test_or_query_is_safe_for_to_tsquery(self):
        q = k.or_query("LLM Engineer; DROP TABLE x -- 'quoted' & (sneaky)")
        assert set(q) <= set("abcdefghijklmnopqrstuvwxyz0123456789 |")

    def test_empty_text_gives_an_empty_query(self):
        assert k.or_query("the and for") == ""


class TestRanking:
    def _hit(self, i, **over):
        base = dict(
            id=i,
            kind="question",
            text="t",
            source_url="https://e.com",
            company_domain=None,
            role_family="genai_engineer",
            round_type=None,
            competency=None,
        )
        base.update(over)
        return k.Hit(**base)

    def test_this_companys_material_beats_generic_beats_another_company(self):
        hits = [
            self._hit("other", company_domain="other.example"),
            self._hit("generic"),
            self._hit("mine", company_domain="acme.example"),
        ]
        order = [
            h.id
            for h in k.rank_hits(
                hits, company_domain="acme.example", role_family="genai_engineer", round_type=None
            )
        ]
        assert order == ["mine", "generic", "other"]

    def test_ranking_is_deterministic(self):
        hits = [self._hit(str(n)) for n in range(5)]
        args = dict(company_domain=None, role_family="genai_engineer", round_type=None)
        assert k.rank_hits(hits, **args) == k.rank_hits(list(reversed(hits)), **args)


class TestReportedQuestionsReachThePlan:
    def test_reported_questions_come_first_and_are_not_repeated(self):
        pb = playbook_for("genai_engineer")
        comp = pb.seeds[0].competency
        reported = [SeedQuestion(comp, "Design an eval suite for a support bot that hallucinates.")]
        plan = build_plan(
            pb=pb, round_type="hiring_manager", minutes=30, claims=[], gaps=[], reported=reported
        )
        seeds = [i.seed for i in plan]
        assert any("support bot that hallucinates" in s for s in seeds)
        again = build_plan(
            pb=pb,
            round_type="hiring_manager",
            minutes=30,
            claims=[],
            gaps=[],
            reported=reported,
            avoid={reported[0].prompt},
        )
        assert not any("support bot that hallucinates" in i.seed for i in again)


class TestLenses:
    def _card(self, **scores):
        return [
            {"competency": c, "name": c.title(), "score": v, "not_enough_evidence": v is None}
            for c, v in scores.items()
        ]

    def test_three_lenses_read_the_same_scores_differently(self):
        from app.domain.interview import lens_views

        views = {
            v["lens"]: v for v in lens_views(self._card(ownership=4, communication=2, tradeoffs=4))
        }
        assert views["hiring_manager"]["verdict"] in ("lean_yes", "strong_yes")
        assert views["recruiter"]["verdict"] in ("lean_no", "no")
        assert "Communication" in views["recruiter"]["blockers"]

    def test_a_must_have_below_its_floor_blocks_a_yes(self):
        from app.domain.interview import lens_views

        card = self._card(ownership=2, communication=5, tradeoffs=5)
        hm = next(v for v in lens_views(card) if v["lens"] == "hiring_manager")
        assert hm["verdict"] == "lean_no" and hm["blockers"] == ["Ownership"]

    def test_without_enough_quoted_scores_it_says_so(self):
        from app.domain.interview import lens_views

        for v in lens_views(self._card(ownership=None, communication=None, tradeoffs=5)):
            assert v["verdict"] == "not_enough_evidence" and v["score"] is None


class TestCaptureChecklist:
    def test_it_asks_only_for_what_is_missing(self):
        from app.domain.interview import capture_checklist

        full = capture_checklist(
            company="Acme",
            domain="acme.example",
            role_title="ML Engineer",
            interviewers=[],
            held={"process": 2, "question": 3, "company_insight": 1},
        )
        assert full == []
        empty = capture_checklist(
            company="Acme",
            domain="acme.example",
            role_title="ML Engineer",
            interviewers=["Priya Rao"],
            held={},
        )
        assert {i["kind"] for i in empty} == {"process", "question", "company_insight"}
        assert all(i["open"].startswith("https://") for i in empty)


class TestPersona:
    def test_focus_is_what_the_companys_material_stresses_within_this_round(self):
        from app.domain.interview import focus_from

        tags = ["tradeoffs", "tradeoffs", "ownership", None, "astrology"]
        assert focus_from(tags, ("ownership", "tradeoffs", "communication")) == (
            "tradeoffs",
            "ownership",
        )

    def test_focus_questions_are_asked_before_others(self):
        pb = playbook_for("genai_engineer")
        comps = {s.competency for s in pb.seeds}
        target = sorted(comps)[-1]
        plan = build_plan(
            pb=pb, round_type="hiring_manager", minutes=45, claims=[], gaps=[], focus=(target,)
        )
        questions = [i for i in plan if i.key.startswith("q")]
        if any(i.competency == target for i in questions):
            assert questions[0].competency == target

    def test_the_brief_says_only_what_is_known_and_is_empty_otherwise(self):
        from app.domain.interview import persona_brief

        assert (
            persona_brief(
                company=None, process=None, focus_names=[], interviewer=None, interviewer_lines=[]
            )
            == ""
        )
        text = persona_brief(
            company="Acme",
            process="Recruiter call then a take-home.",
            focus_names=["Trade-offs"],
            interviewer="Priya",
            interviewer_lines=["writes about evaluation harnesses"],
        )
        assert "Acme" in text and "take-home" in text and "Priya" in text and len(text) <= 700
