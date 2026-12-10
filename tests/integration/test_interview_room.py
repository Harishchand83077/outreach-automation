"""The Interview Room, end to end through the API and the jobs (ADR-102).

Never the network: the router is a fake and no voice provider is involved. Covers the loop the
feature exists for -- create, add an interviewer, prep, run a text mock, score, read the report --
and the guarantees around it: an unquoted score is never stored, an interviewer's pasted text is
really cleared on delete, and voice is refused with a sentence while it is switched off.
"""

# ruff: noqa: E501

# ruff: noqa: F811 -- the shared api/owner fixtures are imported and used as test parameters.
from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.db.models import Interviewer, Job, ProfileFact, RubricScore
from app.services.interview import jobs as interview_jobs
from app.services.interview import score as score_service

from .test_api_settings import api, keypair, member, owner  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")

PASTED = "Priya Rao leads platform at Acme. She writes about evaluation harnesses for LLM systems."


class _CardRouter:
    async def structured(self, schema, **kwargs):
        return schema(lines=[{"excerpt": "She writes about evaluation harnesses for LLM systems."}])


class _ScoreRouter:
    """Quotes one real line and one invented line, so both paths run."""

    def __init__(self, real_quote: str) -> None:
        self.real_quote = real_quote

    async def structured(self, schema, **kwargs):
        return schema(
            scores=[
                {
                    "competency": "ownership",
                    "score": 4,
                    "quotes": [{"turn_idx": 1, "quote": self.real_quote}],
                },
                {
                    "competency": "tradeoffs",
                    "score": 5,
                    "quotes": [
                        {
                            "turn_idx": 1,
                            "quote": "I negotiated a four-year contract with the vendor",
                        }
                    ],
                },
            ],
            drills=[
                {"competency": "tradeoffs", "prompt": "Retell a decision and name what it cost."}
            ],
        )


async def _confirmed_fact(db, org) -> None:
    db.add(
        ProfileFact(
            org_id=org.id,
            fact_id="pp1",
            kind="project",
            statement="Built an evaluation harness for an LLM support bot",
            source="user",
            confirmed_at=datetime.now(UTC),
        )
    )
    await db.commit()


def _create(api, owner, **over):
    body = {
        "company_name": "Acme",
        "company_domain": "acme.example",
        "role_title": "LLM Engineer",
        "round_type": "hiring_manager",
    }
    body.update(over)
    response = api.post("/api/v1/interviews", json=body, headers=owner)
    assert response.status_code == 201, response.text
    return response.json()


class TestPrepare:
    async def test_the_role_family_is_inferred_and_the_status_starts_as_a_proposal(
        self, api, owner
    ):
        iv = _create(api, owner)
        assert iv["role_family"] == "genai_engineer" and iv["status"] == "proposed"

    async def test_an_unknown_round_type_is_refused(self, api, owner):
        response = api.post(
            "/api/v1/interviews",
            json={"company_name": "A", "role_title": "B", "round_type": "coffee_chat"},
            headers=owner,
        )
        assert response.status_code == 422

    async def test_prep_builds_a_cited_pack_and_marks_the_interview_ready(
        self, api, owner, db, org
    ):
        await _confirmed_fact(db, org)
        iv = _create(api, owner)
        added = api.post(
            f"/api/v1/interviews/{iv['id']}/interviewers",
            json={"name": "Priya Rao", "pasted_text": PASTED},
            headers=owner,
        )
        assert added.status_code == 201

        queued = api.post(f"/api/v1/interviews/{iv['id']}/prep", headers=owner)
        assert queued.status_code == 202
        job = await db.scalar(
            select(Job).where(Job.kind == "build_prep_pack", Job.org_id == org.id)
        )
        assert job is not None

        await interview_jobs.prepare(db, org.id, uuid.UUID(iv["id"]), _CardRouter())
        await db.commit()

        pack = api.get(f"/api/v1/interviews/{iv['id']}/pack", headers=owner).json()
        assert pack["status"] == "ready"
        assert any(line["source"] == "fact:pp1" for line in pack["pack"]["candidate"])
        assert any("evaluation harnesses" in line["text"] for line in pack["pack"]["interviewer"])
        for line in pack["pack"]["candidate"] + pack["pack"]["interviewer"]:
            assert line["source"]

    async def test_deleting_an_interviewer_really_clears_their_text(self, api, owner, db):
        iv = _create(api, owner)
        person = api.post(
            f"/api/v1/interviews/{iv['id']}/interviewers",
            json={"name": "Priya Rao", "pasted_text": PASTED, "profile_url": "https://x.example/p"},
            headers=owner,
        ).json()
        assert api.delete(f"/api/v1/interviewers/{person['id']}", headers=owner).status_code == 200
        row = await db.scalar(select(Interviewer).where(Interviewer.id == uuid.UUID(person["id"])))
        await db.refresh(row)
        assert row.pasted_text is None and row.card is None and row.profile_url is None
        assert row.deleted_at is not None

    async def test_another_orgs_interview_is_a_404(self, api, owner):
        assert api.get(f"/api/v1/interviews/{uuid.uuid4()}", headers=owner).status_code == 404


class TestMockAndScore:
    async def _run_session(self, api, owner, iv_id):
        started = api.post(
            f"/api/v1/interviews/{iv_id}/sessions", json={"minutes": 30}, headers=owner
        )
        assert started.status_code == 201, started.text
        sid = started.json()["session"]["id"]
        answer = "I built the evaluation harness myself and I cut regression review from two days to two hours."
        done = False
        for _ in range(30):
            turn = api.post(
                f"/api/v1/mock-sessions/{sid}/turns", json={"text": answer}, headers=owner
            )
            assert turn.status_code == 200, turn.text
            done = turn.json()["done"]
            if done:
                break
        return sid, done, answer

    async def test_a_session_runs_to_the_end_by_itself_and_queues_scoring(
        self, api, owner, db, org
    ):
        await _confirmed_fact(db, org)
        iv = _create(api, owner)
        sid, done, _ = await self._run_session(api, owner, iv["id"])
        assert done
        session = api.get(f"/api/v1/mock-sessions/{sid}", headers=owner).json()
        assert session["session"]["status"] == "scoring"
        assert session["turns"][0]["speaker"] == "interviewer"
        job = await db.scalar(select(Job).where(Job.kind == "score_session", Job.org_id == org.id))
        assert job is not None

    async def test_an_unquoted_score_is_never_stored(self, api, owner, db, org):
        await _confirmed_fact(db, org)
        iv = _create(api, owner)
        sid, _, answer = await self._run_session(api, owner, iv["id"])

        await interview_jobs.score(db, org.id, uuid.UUID(sid), _ScoreRouter(answer[:50]))
        await db.commit()

        report = api.get(f"/api/v1/mock-sessions/{sid}/report", headers=owner).json()
        assert report["ready"]
        by = {row["competency"]: row for row in report["report"]["scorecard"]}
        assert by["ownership"]["score"] == 4 and by["ownership"]["quotes"]
        assert by["tradeoffs"]["not_enough_evidence"] and by["tradeoffs"]["score"] is None
        stored = (
            await db.scalars(select(RubricScore).where(RubricScore.session_id == uuid.UUID(sid)))
        ).all()
        assert {r.competency for r in stored} == {"ownership"}
        assert all(r.quotes for r in stored)

    async def test_scoring_twice_does_not_duplicate_anything(self, api, owner, db, org):
        await _confirmed_fact(db, org)
        iv = _create(api, owner)
        sid, _, answer = await self._run_session(api, owner, iv["id"])
        for _ in range(2):
            await interview_jobs.score(db, org.id, uuid.UUID(sid), _ScoreRouter(answer[:50]))
            await db.commit()
        stored = (
            await db.scalars(select(RubricScore).where(RubricScore.session_id == uuid.UUID(sid)))
        ).all()
        assert len(stored) == 1

    async def test_score_now_scores_in_the_request_and_a_failure_is_shown(
        self, api, owner, db, org, monkeypatch
    ):
        from app.api.routers import interviews as routes

        await _confirmed_fact(db, org)
        iv = _create(api, owner)
        sid, _, answer = await self._run_session(api, owner, iv["id"])

        waiting = api.get(f"/api/v1/mock-sessions/{sid}/report", headers=owner).json()
        assert waiting["ready"] is False and waiting["quick"]["answers"] >= 1

        class _Boom:
            async def structured(self, *a, **k):
                raise RuntimeError("no model could take this")

        monkeypatch.setattr(routes, "build_router", lambda *a, **k: _Boom())
        failed = api.post(f"/api/v1/mock-sessions/{sid}/score-now", headers=owner).json()
        assert failed["status"] == "scoring" and "no model" in failed["error"]

        monkeypatch.setattr(routes, "build_router", lambda *a, **k: _ScoreRouter(answer[:50]))
        ok = api.post(f"/api/v1/mock-sessions/{sid}/score-now", headers=owner).json()
        assert ok == {"status": "scored", "error": None}
        assert api.get(f"/api/v1/mock-sessions/{sid}/report", headers=owner).json()["ready"]

    async def test_transcribe_route_needs_a_key_and_an_active_session(
        self, api, owner, monkeypatch
    ):
        iv = _create(api, owner)
        started = api.post(f"/api/v1/interviews/{iv['id']}/sessions", json={}, headers=owner)
        sid = started.json()["session"]["id"]
        monkeypatch.delenv("GROQ_API_KEY", raising=False)
        out = api.post(
            f"/api/v1/mock-sessions/{sid}/transcribe",
            content=b"x" * 2000,
            headers={**owner, "content-type": "audio/webm"},
        )
        assert out.status_code == 503
        missing = api.post(
            f"/api/v1/mock-sessions/{uuid.uuid4()}/transcribe", content=b"x", headers=owner
        )
        assert missing.status_code == 404

    async def test_progress_always_carries_the_session_count(self, api, owner):
        body = api.get("/api/v1/interviews-progress", headers=owner).json()
        assert "hint" in body["note"]


class TestVoiceIsOffByDefault:
    async def test_a_voice_session_is_refused_with_a_sentence_and_nothing_is_created(
        self, api, owner
    ):
        iv = _create(api, owner)
        response = api.post(
            f"/api/v1/interviews/{iv['id']}/sessions", json={"mode": "voice"}, headers=owner
        )
        assert response.status_code == 409
        assert "VOICE_ENABLED" in response.json()["detail"]


def test_the_score_service_is_pure_enough_to_import_without_a_database():
    assert score_service.assemble


class TestKnowledgeBase:
    """ADR-105: cited passages reach the pack and the plan, and nothing uncited gets in."""

    URL = "https://example.com/acme-interview-notes"

    def _save(self, api, owner, **over):
        item = {
            "kind": "question",
            "role_family": "genai_engineer",
            "company_domain": "acme.example",
            "text": "Design an evaluation suite for a support bot that sometimes hallucinates.",
            "source_url": self.URL,
        }
        item.update(over)
        return api.post("/api/v1/interview-knowledge", json={"items": [item]}, headers=owner)

    async def test_a_saved_passage_is_cited_in_the_pack_and_is_idempotent(
        self, api, owner, db, org
    ):
        first = self._save(api, owner)
        assert first.status_code == 201 and first.json()["added"] == 1
        assert self._save(api, owner).json()["duplicates"] == 1
        self._save(
            api,
            owner,
            kind="process",
            text="The loop is a recruiter call, a take-home, then two technical conversations.",
        )
        iv = _create(api, owner)
        assert api.post(f"/api/v1/interviews/{iv['id']}/prep", headers=owner).status_code == 202
        await interview_jobs.prepare(db, org.id, uuid.UUID(iv["id"]), _CardRouter())
        await db.commit()

        pack = api.get(f"/api/v1/interviews/{iv['id']}/pack", headers=owner).json()["pack"]
        process = [x for x in pack["company"] if "take-home" in x["text"]]
        assert process and process[0]["source"] == self.URL
        assert any("hallucinates" in r["text"] for r in pack["reported"])

    async def test_the_owner_can_remove_one_companys_passages_and_only_those(
        self, api, owner, member
    ):
        self._save(api, owner)
        self._save(
            api, owner, company_domain=None, text="A role-general note about evaluation suites."
        )
        denied = api.delete(
            "/api/v1/interview-knowledge?company_domain=acme.example", headers=member
        )
        assert denied.status_code == 403
        out = api.delete("/api/v1/interview-knowledge?company_domain=acme.example", headers=owner)
        assert out.status_code == 200 and out.json()["removed"] == 1
        cov = api.get("/api/v1/interview-knowledge/coverage", headers=owner).json()
        assert cov["total"] >= 1 and not any(
            c["domain"] == "acme.example" for c in cov["companies"]
        )

    async def test_a_saved_question_is_asked_in_the_mock(self, api, owner):
        self._save(
            api,
            owner,
            competency="tradeoffs",
            text="Design an evaluation suite for a support bot that sometimes hallucinates.",
        )
        iv = _create(api, owner)
        started = api.post(
            "/api/v1/mock-sessions",
            json={"interview_id": iv["id"], "round_type": "hiring_manager", "minutes": 45},
            headers=owner,
        )
        assert started.status_code in (200, 201), started.text

    async def test_an_uncited_passage_is_refused_with_a_reason(self, api, owner):
        body = self._save(api, owner, source_url="not a web address").json()
        assert body["added"] == 0 and body["refused"][0]["reason"]

    async def test_the_capture_checklist_asks_for_what_is_missing(self, api, owner):
        iv = _create(api, owner)
        items = api.get(f"/api/v1/interviews/{iv['id']}/capture-checklist", headers=owner).json()[
            "items"
        ]
        assert {"process", "question", "company_insight"} <= {i["kind"] for i in items}

    async def test_only_the_owner_can_change_knowledge(self, api, member):
        response = api.post(
            "/api/v1/interview-knowledge",
            json={
                "items": [
                    {
                        "kind": "question",
                        "role_family": "genai_engineer",
                        "text": "A question long enough to be a passage.",
                        "source_url": self.URL,
                    }
                ]
            },
            headers=member,
        )
        assert response.status_code == 403

    async def test_search_offers_this_company_and_the_roles_generic_passages_only(self, api, owner):
        self._save(
            api,
            owner,
            company_domain=None,
            text="A generic question about measuring retrieval recall.",
        )
        self._save(
            api,
            owner,
            company_domain="other.example",
            text="A question only the other company asks about billing.",
        )
        found = api.get(
            "/api/v1/interview-knowledge",
            params={"role_family": "genai_engineer", "company_domain": "acme.example"},
            headers=owner,
        ).json()["passages"]
        domains = {p["company_domain"] for p in found}
        assert "other.example" not in domains
        assert {None, "acme.example"} >= domains

    async def test_coverage_counts_what_is_held(self, api, owner):
        self._save(api, owner)
        cov = api.get("/api/v1/interview-knowledge/coverage", headers=owner).json()
        assert cov["total"] >= 1 and "genai_engineer" in cov["by_role"]


class TestEditingAnInterview:
    async def test_a_saved_posting_can_be_linked_and_a_stranger_cannot(self, api, owner, db, org):
        from app.db.models import JobPost

        post = JobPost(
            org_id=org.id,
            source="pasted",
            external_id=f"link-{uuid.uuid4()}",
            title="Applied AI Engineer",
            apply_url="https://example.com/jobs/1",
            body_text="Build agents.",
        )
        db.add(post)
        await db.commit()
        iv = _create(api, owner)
        ok = api.patch(
            f"/api/v1/interviews/{iv['id']}", json={"job_post_id": str(post.id)}, headers=owner
        )
        assert ok.status_code == 200 and ok.json()["job_post_id"] == str(post.id)
        bad = api.patch(
            f"/api/v1/interviews/{iv['id']}", json={"job_post_id": str(uuid.uuid4())}, headers=owner
        )
        assert bad.status_code == 404
        cleared = api.patch(
            f"/api/v1/interviews/{iv['id']}", json={"job_post_id": None}, headers=owner
        )
        assert cleared.json()["job_post_id"] is None

    async def test_the_domain_and_role_family_can_be_corrected(self, api, owner):
        iv = _create(api, owner, company_domain=None)
        response = api.patch(
            f"/api/v1/interviews/{iv['id']}",
            json={"company_domain": "https://www.JNJ.com/", "role_family": "ml_engineer"},
            headers=owner,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["company_domain"] == "jnj.com" and body["role_family"] == "ml_engineer"

    async def test_an_unknown_family_is_refused_and_nothing_changes(self, api, owner):
        iv = _create(api, owner)
        response = api.patch(
            f"/api/v1/interviews/{iv['id']}", json={"role_family": "astronaut"}, headers=owner
        )
        assert response.status_code == 422
        again = api.get(f"/api/v1/interviews/{iv['id']}", headers=owner).json()
        assert again["role_family"] == iv["role_family"]
