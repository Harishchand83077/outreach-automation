"""The job-hunt autopilot (ADR-087): what scores itself, is shortlisted, and fills a pack."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.db.models import (
    ContactCandidate,
    FitScoreRow,
    Job,
    JobPost,
    Opportunity,
    Org,
    SavedPerson,
)
from app.db.queue import JobKind
from app.db.repo import OrgContext
from app.services.autopilot import pack, scoring
from app.services.autopilot import settings as autopilot_settings

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _post(org, **kw) -> JobPost:
    return JobPost(
        org_id=org.id,
        source="pasted",
        external_id=uuid.uuid4().hex,
        title=kw.pop("title", "Backend Engineer"),
        apply_url="https://acme.example/jobs/1",
        company_domain=kw.pop("company_domain", "acme.example"),
        **kw,
    )


def _ctx(org) -> OrgContext:
    return OrgContext(org_id=org.id, actor_id="u")


class TestAutoScoring:
    async def test_a_posting_with_text_is_queued_once(self, db, org):
        post = _post(org, body_text="Python and Postgres")
        db.add(post)
        await db.commit()

        first = await scoring.enqueue_scores(db, _ctx(org), [post])
        again = await scoring.enqueue_scores(db, _ctx(org), [post])
        await db.commit()

        assert (first, again) == (1, 0)
        jobs = (
            await db.scalars(select(Job).where(Job.org_id == org.id, Job.kind == JobKind.SCORE_FIT))
        ).all()
        assert [j.payload["job_post_id"] for j in jobs] == [str(post.id)]

    async def test_a_link_with_no_text_is_not_queued(self, db, org):
        post = _post(org)
        db.add(post)
        await db.commit()
        assert await scoring.enqueue_scores(db, _ctx(org), [post]) == 0

    async def test_the_switch_turns_it_off(self, db, org):
        await autopilot_settings.save(db, _ctx(org), auto_score=False)
        post = _post(org, body_text="Python")
        db.add(post)
        await db.commit()
        assert await scoring.enqueue_scores(db, _ctx(org), [post]) == 0

    async def test_the_daily_allowance_stops_a_flood(self, db, org, monkeypatch):
        monkeypatch.setattr(autopilot_settings, "DAILY_AUTO_SCORES", 2)
        posts = [_post(org, body_text="Python") for _ in range(5)]
        db.add_all(posts)
        await db.commit()
        assert await scoring.enqueue_scores(db, _ctx(org), posts) == 2


class TestShortlist:
    async def _scored(self, db, org, score: float, **kw) -> JobPost:
        post = _post(org, body_text="x", **kw)
        db.add(post)
        await db.flush()
        db.add(
            FitScoreRow(
                org_id=org.id,
                job_post_id=post.id,
                score=score,
                matched=[],
                missing=[],
                requirements=["a", "b"],
                computed_at=datetime.now(UTC),
            )
        )
        await db.commit()
        return post

    async def test_only_what_clears_the_threshold_is_listed_best_first(self, db, org):
        low = await self._scored(db, org, 0.3, title="Low")
        mid = await self._scored(db, org, 0.7, title="Mid")
        high = await self._scored(db, org, 0.9, title="High")

        rows = await scoring.shortlist(db, _ctx(org))

        titles = [post.title for post, _ in rows]
        assert titles == ["High", "Mid"]
        assert low.id not in {post.id for post, _ in rows}
        assert {mid.id, high.id} == {post.id for post, _ in rows}

    async def test_a_raised_threshold_narrows_it(self, db, org):
        await self._scored(db, org, 0.7)
        await autopilot_settings.save(db, _ctx(org), fit_threshold=0.8)
        await db.commit()
        assert await scoring.shortlist(db, _ctx(org)) == []

    async def test_a_posting_already_pursued_or_archived_leaves_the_list(self, db, org):
        started = await self._scored(db, org, 0.9, title="Started")
        gone = await self._scored(db, org, 0.9, title="Gone")
        await self._scored(db, org, 0.9, title="Kept")
        now = datetime.now(UTC)
        db.add(
            Opportunity(
                org_id=org.id,
                job_post_id=started.id,
                title="Started",
                status="saved",
                created_at=now,
                updated_at=now,
            )
        )
        gone.status = "archived"
        await db.commit()

        rows = await scoring.shortlist(db, _ctx(org))

        assert [post.title for post, _ in rows] == ["Kept"]

    async def test_another_workspaces_postings_never_appear(self, db, org):
        await self._scored(db, org, 0.9)
        other = Org(name=f"Other {uuid.uuid4().hex[:6]}")
        db.add(other)
        await db.commit()
        assert await scoring.shortlist(db, _ctx(other)) == []

    async def test_the_threshold_is_validated(self, db, org):
        with pytest.raises(ValueError):
            await autopilot_settings.save(db, _ctx(org), fit_threshold=1.5)


class TestThePack:
    async def test_it_gathers_recruiters_with_a_note_that_fits_a_connection_request(self, db, org):
        post = _post(org, body_text="Python")
        db.add(post)
        await db.flush()
        db.add(
            ContactCandidate(
                org_id=org.id,
                job_post_id=post.id,
                company_domain="acme.example",
                provider="hunter",
                full_name="Asha Rao",
                title="Technical Recruiter",
                email="asha@acme.example",
                email_norm="asha@acme.example",
                email_status="verified",
                state="proposed",
            )
        )
        db.add(
            SavedPerson(
                org_id=org.id,
                full_name="Ben Cole",
                headline="Hiring manager",
                company_name="Acme",
                profile_url=f"https://example.com/in/{uuid.uuid4().hex}",
            )
        )
        await db.commit()

        built = await pack.build(db, _ctx(org), post, sender_name="Harish")

        names = {r["full_name"]: r for r in built["recruiters"]}
        assert set(names) == {"Asha Rao", "Ben Cole"}
        for one in names.values():
            assert len(one["note"]) <= pack.NOTE_LIMIT
            assert "Backend Engineer" in one["note"]
        assert names["Asha Rao"]["email"] == "asha@acme.example"
        assert "Nothing here contacts anybody" in built["note"]

    async def test_a_missing_company_domain_is_a_step_not_a_guess(self, db, org):
        post = _post(org, company_domain=None)
        db.add(post)
        await db.commit()
        built = await pack.build(db, _ctx(org), post)
        assert any("domain" in step for step in built["next_steps"])

    async def test_the_note_never_runs_past_the_limit_however_long_the_inputs(self):
        note = pack.connection_note(
            first_name="Asha",
            role_title="Senior Staff Principal Backend Platform Engineer " * 3,
            company="Acme Industrial Holdings International " * 2,
            sender_name="Harish Chand",
        )
        assert len(note) <= pack.NOTE_LIMIT

    async def test_it_costs_nothing_and_reaches_nowhere(self):
        """The pack is read-only: no provider, no model, no mailbox."""
        import inspect

        source = inspect.getsource(pack)
        for forbidden in ("lookup.run", "httpx", "smtp", "build_router", "enqueue"):
            assert forbidden not in source, forbidden


class TestApplicationBasics:
    async def test_one_form_seeds_answers_a_real_label_then_matches(self, db, org):
        from app.services.candidate import profile, starter

        ctx = _ctx(org)
        written = await starter.save(
            db,
            ctx,
            {
                "full_name": "Harish Chand",
                "email": "h@example.com",
                "notice": "30 days",
                "expected_ctc": "18 LPA",
                "phone": "",
            },
        )
        await db.commit()

        assert written >= 5
        for label, expected in [
            ("First name *", "Harish"),
            ("Last Name", "Chand"),
            ("Email address", "h@example.com"),
            ("What is your notice period?", "30 days"),
            ("Expected CTC (in LPA)", "18 LPA"),
        ]:
            match = await profile.match_question(db, ctx, label=label)
            assert match is not None and match.answer == expected, label
        # A blank value stores nothing, so the field still says "needs you".
        assert await profile.match_question(db, ctx, label="Phone number") is None

    async def test_current_reads_back_what_was_saved(self, db, org):
        from app.services.candidate import starter

        await starter.save(db, _ctx(org), {"github": "https://github.com/x"})
        await db.commit()
        assert (await starter.current(db, _ctx(org)))["github"] == "https://github.com/x"

    async def test_an_unknown_key_is_ignored(self, db, org):
        from app.services.candidate import starter

        assert await starter.save(db, _ctx(org), {"nonsense": "x"}) == 0


class TestTheAnswersTool:
    async def test_approved_answers_come_back_and_gaps_say_needs_user(self, db, org):
        from app.services.candidate import starter
        from app.services.mcp.tools import _get_application_answers

        await starter.save(db, _ctx(org), {"notice": "30 days"})
        await db.commit()

        text, structured = await _get_application_answers(
            db,
            _ctx(org),
            {"questions": ["Notice period", "Why do you want to join us?"]},
        )

        states = {a["question"]: a["state"] for a in structured["answers"]}
        assert states == {"Notice period": "confirmed", "Why do you want to join us?": "needs_user"}
        assert "NEEDS_USER" in text and "press submit" in text


class TestAutomaticPursuit:
    """The one place a credit is spent without a press: off by default, capped, verified only."""

    async def _ready(self, db, org, campaign, monkeypatch, *, status="verified", on=True):
        from app.db.models import ProviderCredential
        from app.services.autopilot import pursue
        from app.services.contacts import importing, lookup

        db.add(
            ProviderCredential(
                org_id=org.id, provider="hunter", kind="api_key", secret=b"x", label="k"
            )
        )
        post = _post(org, body_text="Python")
        db.add(post)
        await db.flush()
        if on:
            await autopilot_settings.save(
                db, _ctx(org), auto_campaign_id=campaign.id, auto_lookup=True
            )
        await db.commit()
        found = ContactCandidate(
            org_id=org.id,
            job_post_id=post.id,
            company_domain="acme.example",
            provider="hunter",
            full_name="Asha Rao",
            email="asha@acme.example",
            email_norm="asha@acme.example",
            email_status=status,
            state="proposed",
        )
        calls = {"lookup": 0, "import": 0}

        async def fake_run(*args, **kwargs):
            calls["lookup"] += 1
            return lookup.LookupResult("hunter", "acme.example", [found], 0)

        async def fake_import(*args, **kwargs):
            calls["import"] += 1

        monkeypatch.setattr(lookup, "run", fake_run)
        monkeypatch.setattr(importing, "import_candidate", fake_import)
        return pursue, post, calls

    async def test_it_does_nothing_until_the_owner_turns_it_on(
        self, db, org, campaign, monkeypatch
    ):
        pursue, post, calls = await self._ready(db, org, campaign, monkeypatch, on=False)

        outcome = await pursue.run(db, _ctx(org), post, None)  # type: ignore[arg-type]

        assert "off" in outcome and calls == {"lookup": 0, "import": 0}

    async def test_it_needs_a_campaign_before_it_can_be_switched_on(self, db, org):
        with pytest.raises(ValueError, match="campaign"):
            await autopilot_settings.save(db, _ctx(org), auto_lookup=True)

    async def test_a_verified_address_is_looked_up_and_imported(
        self, db, org, campaign, monkeypatch
    ):
        pursue, post, calls = await self._ready(db, org, campaign, monkeypatch)

        outcome = await pursue.run(db, _ctx(org), post, None)  # type: ignore[arg-type]

        assert "imported Asha Rao" in outcome
        assert calls == {"lookup": 1, "import": 1}

    async def test_a_guessed_address_is_never_imported(self, db, org, campaign, monkeypatch):
        pursue, post, calls = await self._ready(db, org, campaign, monkeypatch, status="guess")

        outcome = await pursue.run(db, _ctx(org), post, None)  # type: ignore[arg-type]

        assert "none with a verified address" in outcome
        assert calls["import"] == 0

    async def test_the_daily_cap_stops_it_before_any_lookup(self, db, org, campaign, monkeypatch):
        pursue, post, calls = await self._ready(db, org, campaign, monkeypatch)
        monkeypatch.setattr(autopilot_settings, "AUTO_LOOKUPS_PER_DAY", 0)

        outcome = await pursue.run(db, _ctx(org), post, None)  # type: ignore[arg-type]

        assert "used up" in outcome and calls["lookup"] == 0
