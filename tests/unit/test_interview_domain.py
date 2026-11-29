"""The Interview Room's rules (ADR-102): the *verifies* half of "a model proposes, code verifies"."""

# ruff: noqa: E501

from __future__ import annotations

import pytest

from app.domain.interview import (
    ROLE_FAMILIES,
    ROUND_TYPES,
    IllegalInterviewTransition,
    InterviewStatus,
    PackLine,
    Probe,
    Turn,
    assert_allowed,
    build_plan,
    check_rewrite,
    delivery_metrics,
    infer_role_family,
    pick_probe,
    playbook_for,
    round_competencies,
    sensitive_hit,
    verify_pack,
    verify_quote,
)


class TestThePackCitesOrDrops:
    def test_a_line_with_no_source_is_dropped_and_named_as_a_gap(self):
        kept, gaps = verify_pack([PackLine("Acme raised a Series B", "", "company")])
        assert kept == []
        assert gaps and "no usable source" in gaps[0]

    def test_a_source_that_is_not_a_known_shape_is_dropped(self):
        kept, _ = verify_pack([PackLine("x claim", "somewhere i read it", "company")])
        assert kept == []

    @pytest.mark.parametrize(
        "source",
        ["https://acme.example/blog", "fact:pp1", "resume:abc", "job_post:1", "playbook:v1"],
    )
    def test_each_real_source_shape_is_kept(self, source):
        kept, gaps = verify_pack([PackLine("a line", source, "company")])
        assert len(kept) == 1 and gaps == []


class TestSensitiveAttributes:
    @pytest.mark.parametrize(
        "text",
        [
            "She is pregnant",
            "He attends a church",
            "their political party",
            "a visa status issue",
            "he is 52 years old",
        ],
    )
    def test_protected_attributes_are_flagged(self, text):
        assert sensitive_hit(text)

    def test_a_professional_line_is_not(self):
        assert not sensitive_hit("Leads the platform team and writes about evaluation harnesses")


class TestQuotesMustBeTheCandidatesOwnWords:
    turns = [  # noqa: RUF012
        Turn(0, "interviewer", "Tell me about a project."),
        Turn(
            1, "candidate", "I built a retrieval pipeline and cut p95 latency from 900ms to 300ms."
        ),
    ]

    def test_a_real_quote_passes_even_with_different_punctuation_and_case(self):
        assert verify_quote(
            "I built a Retrieval pipeline, and cut p95 latency", self.turns, turn_idx=1
        )

    def test_a_fabricated_quote_fails(self):
        assert not verify_quote("I led a team of twelve engineers", self.turns)

    def test_a_paraphrase_fails(self):
        assert not verify_quote("I made the pipeline much faster", self.turns)

    def test_the_interviewers_words_never_count_as_evidence(self):
        assert not verify_quote("Tell me about a project", self.turns)

    def test_the_wrong_turn_index_fails(self):
        assert not verify_quote("I built a retrieval pipeline", self.turns, turn_idx=0)

    def test_a_tiny_quote_is_refused(self):
        assert not verify_quote("I built", self.turns)


class TestRewritesCannotInventExperience:
    confirmed = {"pp1": "Built a RAG pipeline that cut p95 latency from 900ms to 300ms"}  # noqa: RUF012

    def test_a_rewrite_on_a_confirmed_fact_passes(self):
        assert (
            check_rewrite(
                "I cut p95 latency from 900ms to 300ms.",
                used_fact_ids=["pp1"],
                confirmed=self.confirmed,
            )
            is None
        )

    def test_an_unconfirmed_fact_is_refused(self):
        reason = check_rewrite("I led 12 people.", used_fact_ids=["pp9"], confirmed=self.confirmed)
        assert reason and "not confirmed" in reason

    def test_an_invented_number_is_refused(self):
        reason = check_rewrite(
            "I cut latency by 70%.", used_fact_ids=["pp1"], confirmed=self.confirmed
        )
        assert reason and "70%" in reason

    def test_a_number_the_candidate_said_is_allowed(self):
        assert (
            check_rewrite(
                "We served 40 users.",
                used_fact_ids=["pp1"],
                confirmed=self.confirmed,
                transcript_text="about 40 users used it",
            )
            is None
        )


class TestDeliveryIsComputedNotJudged:
    def test_pace_fillers_pauses_and_talk_ratio(self):
        turns = [
            Turn(0, "interviewer", "Walk me through it.", 0, 3000),
            Turn(
                1, "candidate", "Um so basically I built a thing and um it worked " * 3, 5000, 35000
            ),
            Turn(2, "interviewer", "Why?", 36000, 37000),
            Turn(3, "candidate", "Because it was slow.", 41000, 43000),
        ]
        m = delivery_metrics(turns)
        assert m["answers"] == 2
        assert m["longest_pause_ms"] == 4000
        assert m["avg_time_to_start_ms"] == 3000
        assert m["filler_counts"]["um"] == 6
        assert m["words_per_minute"] and m["talk_ratio"] and 0 < m["talk_ratio"] < 1

    def test_no_timings_gives_none_not_a_guess(self):
        m = delivery_metrics([Turn(0, "candidate", "hello there")])
        assert m["words_per_minute"] is None and m["longest_pause_ms"] is None


class TestTheAppPicksTheProbe:
    def test_a_vague_claim_gets_quantified(self):
        text = "I improved the performance of the whole system significantly " * 2
        assert pick_probe(text, probes_used=[]) == Probe.QUANTIFY

    def test_we_without_i_gets_ownership(self):
        text = "We moved the service to a new queue and we tested it across the team for weeks"
        assert pick_probe(text, probes_used=[]) == Probe.OWNERSHIP

    def test_a_ramble_is_cut_in_on(self):
        assert pick_probe("word " * 400, probes_used=[]) == Probe.CUT_IN

    def test_a_probe_is_never_repeated(self):
        used = [Probe.QUANTIFY]
        assert (
            pick_probe("I improved performance significantly " * 3, probes_used=used)
            != Probe.QUANTIFY
        )

    def test_it_moves_on_after_the_probe_limit(self):
        used = [Probe.CLARIFY, Probe.QUANTIFY, Probe.OWNERSHIP]
        assert pick_probe("anything at all here", probes_used=used, max_probes=3) == Probe.MOVE_ON

    def test_a_contradiction_is_quoted_back_first(self):
        assert (
            pick_probe("I did it alone in a week", probes_used=[], contradicts=True)
            == Probe.CONTRADICTION
        )


class TestThePlan:
    pb = playbook_for("genai_engineer")

    def _plan(self, **over):
        kw = {
            "pb": self.pb,
            "round_type": "hiring_manager",
            "minutes": 30,
            "claims": ["Built a RAG app"],
            "gaps": ["Kubernetes"],
        }
        kw.update(over)
        return build_plan(**kw)

    def test_it_is_deterministic(self):
        assert self._plan() == self._plan()

    def test_it_opens_and_closes_and_does_not_overshoot_by_much(self):
        plan = self._plan()
        assert plan[0].key == "opener" and plan[-1].key == "closer"
        assert sum(i.minutes for i in plan) <= 34

    def test_a_claim_and_a_gap_each_get_an_item(self):
        keys = [i.key for i in self._plan(round_type="project_deep_dive", minutes=45)]
        assert "deep_dive" in keys and "gap_probe" in keys

    def test_recent_questions_are_avoided(self):
        first = self._plan(claims=[], gaps=[])
        avoid = {i.seed for i in first if i.key.startswith("q")}
        second = self._plan(claims=[], gaps=[], avoid=avoid)
        assert not avoid & {i.seed for i in second if i.key.startswith("q")}

    def test_no_claims_means_no_invented_deep_dive(self):
        assert "deep_dive" not in [i.key for i in self._plan(claims=[], gaps=[])]

    def test_minutes_are_clamped(self):
        assert sum(i.minutes for i in self._plan(minutes=500, claims=[], gaps=[])) <= 49


class TestPlaybooks:
    @pytest.mark.parametrize("family", ROLE_FAMILIES)
    def test_every_family_has_anchored_competencies_and_questions(self, family):
        pb = playbook_for(family)
        assert pb.version and len(pb.seeds) >= 6
        for c in pb.competencies:
            assert set(c.anchors) == {1, 3, 5} and all(c.anchors.values())
        for s in pb.seeds:
            assert pb.competency(s.competency) is not None, s.prompt

    @pytest.mark.parametrize("round_type", ROUND_TYPES)
    def test_every_round_scores_something(self, round_type):
        assert round_competencies(playbook_for("backend_engineer"), round_type)

    def test_an_unknown_family_falls_back_rather_than_failing(self):
        assert playbook_for("astronaut").role_family == "backend_engineer"

    @pytest.mark.parametrize(
        ("title", "family"),
        [
            ("LLM Application Engineer", "genai_engineer"),
            ("Senior Data Scientist", "data_scientist"),
            ("Machine Learning Engineer", "ml_engineer"),
            ("Software Engineer, Payments", "backend_engineer"),
        ],
    )
    def test_role_family_is_inferred_from_the_title(self, title, family):
        assert infer_role_family(title) == family


class TestInterviewStatusGraph:
    def test_the_happy_path(self):
        assert_allowed(InterviewStatus.PROPOSED, InterviewStatus.PREPARING)
        assert_allowed(InterviewStatus.PREPARING, InterviewStatus.READY)
        assert_allowed(InterviewStatus.READY, InterviewStatus.PREPARING)  # re-prep
        assert_allowed(InterviewStatus.READY, InterviewStatus.DONE)

    @pytest.mark.parametrize("frm", [InterviewStatus.DONE, InterviewStatus.CANCELLED])
    def test_terminal_states_go_nowhere(self, frm):
        with pytest.raises(IllegalInterviewTransition):
            assert_allowed(frm, InterviewStatus.PREPARING)

    def test_a_proposal_cannot_skip_to_ready(self):
        with pytest.raises(IllegalInterviewTransition):
            assert_allowed(InterviewStatus.PROPOSED, InterviewStatus.READY)
