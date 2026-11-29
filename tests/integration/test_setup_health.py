"""Setup's truth model against real rows (ADR-097)."""

# ruff: noqa: F811 -- the shared api/owner fixtures are imported and used as test parameters.

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.db.models import Alert, Campaign, Job, Mailbox, Org
from app.db.repo import OrgContext
from app.services import setup_health

from .test_api_settings import api, keypair, member, owner  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _ctx(org) -> OrgContext:
    return OrgContext(org_id=org.id, actor_id="u")


def step(steps, id_):
    return next(one for one in steps if one["id"] == id_)


class TestTheTruth:
    async def test_an_expired_gmail_grant_is_attention_not_done(self, db, org):
        db.add(Mailbox(org_id=org.id, from_name="A", from_email="a@example.com", secret_ref="ref"))
        db.add(
            Alert(
                org_id=org.id,
                severity="critical",
                kind=f"mailbox_grant_expiring:{uuid.uuid4()}:0",
                message="a@example.com: the Gmail connection has expired.",
            )
        )
        await db.commit()

        mailbox = step(await setup_health.collect(db, _ctx(org)), "mailbox")

        assert mailbox["configured"] is True
        assert mailbox["state"] == "attention"
        assert "expired" in mailbox["problems"][0]

    async def test_an_old_alert_does_not_count_as_open(self, db, org):
        db.add(
            Alert(
                org_id=org.id,
                severity="critical",
                kind="mailbox_grant_expiring:x:0",
                message="long ago",
                created_at=datetime.now(UTC) - timedelta(days=30),
            )
        )
        await db.commit()
        assert step(await setup_health.collect(db, _ctx(org)), "mailbox")["problems"] == []

    async def test_an_acknowledged_alert_does_not_count(self, db, org):
        db.add(
            Alert(
                org_id=org.id,
                severity="critical",
                kind="mailbox_grant_expiring:y:0",
                message="seen",
                acked_at=datetime.now(UTC),
            )
        )
        await db.commit()
        assert step(await setup_health.collect(db, _ctx(org)), "mailbox")["problems"] == []

    async def test_a_campaign_booking_link_that_books_nothing_is_named(self, db, org):
        # A link that opens the reader's own calendar is one `why_it_books_nothing` refuses.
        campaign = Campaign(
            org_id=org.id,
            name="job switching",
            persona={"booking_url": "https://calendar.google.com/calendar/u/0/r"},
        )
        db.add(campaign)
        await db.commit()

        booking = step(await setup_health.collect(db, _ctx(org)), "booking")

        assert booking["problems"] and "job switching" in booking["problems"][0]
        # Where the fix lives: the campaign whose link is wrong, as an in-app path.
        assert booking["fix_to"] == f"/campaigns/{campaign.id}"

    async def test_dead_jobs_surface_on_the_pipeline_step(self, db, org):
        db.add(
            Job(
                org_id=org.id,
                kind="draft_reply",
                status="dead",
                attempts=5,
                last_error="booking link is the webhook",
            )
        )
        await db.commit()
        pipeline = step(await setup_health.collect(db, _ctx(org)), "pipeline")
        assert pipeline["state"] == "attention"
        assert "draft_reply" in pipeline["problems"][0]

    async def test_nothing_configured_is_off_not_attention(self, db, org):
        steps = await setup_health.collect(db, _ctx(org))
        for id_ in ("contact-key", "search-key", "facts", "resume", "boards", "connector"):
            assert step(steps, id_)["state"] == "off", id_

    async def test_another_workspaces_problems_never_show(self, db, org):
        other = Org(name=f"Other {uuid.uuid4().hex[:6]}")
        db.add(other)
        await db.flush()
        db.add(Job(org_id=other.id, kind="draft_lead", status="dead", attempts=5, last_error="x"))
        await db.commit()
        assert step(await setup_health.collect(db, _ctx(org)), "pipeline")["problems"] == []


class TestTheRoutes:
    async def test_health_is_a_plain_read_with_every_step(self, api, owner):
        body = api.get("/api/v1/setup/health", headers=owner).json()

        assert {one["id"] for one in body["steps"]} >= {
            "mailbox",
            "worker",
            "pipeline",
            "booking",
            "resume",
            "extension",
        }
        assert all(one["state"] in setup_health.STATES for one in body["steps"])

    async def test_the_send_forecast_answers_from_the_campaign_settings(self, api, owner, campaign):
        response = api.get(f"/api/v1/setup/send-forecast?campaign_id={campaign.id}", headers=owner)

        assert response.status_code == 200, response.text
        body = response.json()
        assert len(body["days"]) == 7
        assert body["would_send_at"] is not None
        assert "send_mode" not in body  # the mode is never decided here

    async def test_another_workspaces_campaign_is_not_found(self, api, owner, db):
        other = Org(name=f"Other {uuid.uuid4().hex[:6]}")
        db.add(other)
        await db.flush()
        foreign = Campaign(org_id=other.id, name="theirs", persona={})
        db.add(foreign)
        await db.commit()
        response = api.get(f"/api/v1/setup/send-forecast?campaign_id={foreign.id}", headers=owner)
        assert response.status_code == 404
