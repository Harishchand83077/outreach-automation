"""A stage change prepares what comes next, and sends nothing (ADR-121)."""

# ruff: noqa: F811 -- the shared api/owner fixtures are imported and used as test parameters.
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.db.models import Interview, Job, Task

from .test_api_settings import api, keypair, member, owner  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _opp(api, owner, title="Backend Engineer"):
    made = api.post(
        "/api/v1/opportunities",
        json={"title": title, "company_domain": "acme-labs.example"},
        headers=owner,
    )
    assert made.status_code == 201, made.text
    return made.json()["opportunity"]["id"]


def _move(api, owner, opp, to):
    response = api.post(
        f"/api/v1/opportunities/{opp}/status", json={"to_status": to}, headers=owner
    )
    assert response.status_code == 200, response.text
    return response.json()


class TestInterviewing:
    async def test_reaching_interviewing_creates_an_interview_and_queues_the_pack(
        self, api, owner, db, org
    ):
        opp = _opp(api, owner)
        for step in ("preparing", "ready", "applied", "in_conversation"):
            _move(api, owner, opp, step)

        body = _move(api, owner, opp, "interviewing")

        assert body["interview_id"]
        interviews = list(await db.scalars(select(Interview).where(Interview.org_id == org.id)))
        assert len(interviews) == 1
        assert interviews[0].company_name == "Acme Labs"
        assert interviews[0].status == "preparing"
        jobs = list(await db.scalars(select(Job).where(Job.kind == "build_prep_pack")))
        assert len(jobs) == 1

    async def test_the_second_stage_reuses_the_interview(self, api, owner, db, org):
        opp = _opp(api, owner)
        for step in ("preparing", "ready", "applied"):
            _move(api, owner, opp, step)
        first = _move(api, owner, opp, "in_conversation")["interview_id"]
        second = _move(api, owner, opp, "interviewing")["interview_id"]

        assert first == second
        count = len(list(await db.scalars(select(Interview).where(Interview.org_id == org.id))))
        assert count == 1


class TestOffer:
    async def test_an_offer_adds_one_task_and_creates_no_interview(self, api, owner, db, org):
        opp = _opp(api, owner)
        for step in ("preparing", "ready", "applied", "in_conversation", "interviewing"):
            _move(api, owner, opp, step)

        body = _move(api, owner, opp, "offer")

        assert body["interview_id"] is None
        tasks = list(
            await db.scalars(select(Task).where(Task.title.like("Check the company brief%")))
        )
        assert len(tasks) == 1
