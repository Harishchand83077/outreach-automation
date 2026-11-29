"""Alerts that close themselves when their cause clears (ADR-098)."""

# ruff: noqa: F811 -- the shared api/owner fixtures are imported and used as test parameters.

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.settings import Settings
from app.db import ops
from app.db.models import Alert, Mailbox, MailCredential, Org
from app.services.mail import expiry

from .test_api_settings import api, keypair, member, owner  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _alert(db, org_id, kind, **kw) -> Alert:
    row = Alert(
        org_id=org_id,
        severity=kw.pop("severity", "critical"),
        kind=kind,
        message=kw.pop("message", "x"),
        **kw,
    )
    db.add(row)
    await db.flush()
    return row


class TestTheResolver:
    async def test_it_closes_the_matching_family_and_leaves_the_rest(self, db, org):
        mine = await _alert(db, org.id, "mailbox_grant_expiring:abc:0")
        also = await _alert(db, org.id, "mailbox_grant_expiring:abc:3")
        other_box = await _alert(db, org.id, "mailbox_grant_expiring:zzz:0")
        unrelated = await _alert(db, org.id, "jobs_dead")
        await db.commit()

        closed = await ops.resolve_alerts(
            db, org_id=org.id, prefix="mailbox_grant_expiring:abc:", reason="renewed"
        )
        await db.commit()
        for row in (mine, also, other_box, unrelated):
            await db.refresh(row)

        assert closed == 2
        assert mine.resolved_at and also.resolved_at
        assert mine.resolved_reason == "renewed"
        assert other_box.resolved_at is None and unrelated.resolved_at is None

    async def test_keep_names_the_kinds_that_must_stay_open(self, db, org):
        still = await _alert(db, None, "worker_task_failing:imap_loop")
        gone = await _alert(db, None, "worker_task_failing:send_loop")
        await db.commit()

        await ops.resolve_alerts(
            db,
            org_id=None,
            prefix="worker_task_failing:",
            keep=["worker_task_failing:imap_loop"],
            reason="no longer failing",
        )
        await db.commit()
        await db.refresh(still)
        await db.refresh(gone)

        assert still.resolved_at is None
        assert gone.resolved_at is not None

    async def test_it_never_reaches_another_workspaces_alerts(self, db, org):
        other = Org(name=f"Other {uuid.uuid4().hex[:6]}")
        db.add(other)
        await db.flush()
        theirs = await _alert(db, other.id, "mailbox_grant_expiring:abc:0")
        await db.commit()

        await ops.resolve_alerts(
            db, org_id=org.id, prefix="mailbox_grant_expiring:", reason="renewed"
        )
        await db.commit()
        await db.refresh(theirs)

        assert theirs.resolved_at is None

    async def test_an_already_resolved_alert_keeps_its_original_reason(self, db, org):
        first = datetime.now(UTC) - timedelta(days=2)
        row = await _alert(
            db,
            org.id,
            "mailbox_grant_expiring:q:0",
            resolved_at=first,
            resolved_reason="the first reason",
        )
        await db.commit()

        assert (
            await ops.resolve_alerts(
                db, org_id=org.id, prefix="mailbox_grant_expiring:", reason="x"
            )
            == 0
        )
        await db.refresh(row)
        assert row.resolved_reason == "the first reason"

    async def test_a_resolved_alert_does_not_suppress_a_recurrence(self, db, org):
        row = await _alert(
            db, org.id, "worker_task_failing:x", resolved_at=datetime.now(UTC), resolved_reason="ok"
        )
        await db.commit()

        again = await ops.raise_alert(
            db, org_id=org.id, kind="worker_task_failing:x", message="back", severity="critical"
        )

        assert again is not None and again.id != row.id


class TestTheExpiryCheckResolves:
    async def _mailbox(self, db, org, *, granted_days_ago: int) -> Mailbox:
        box = Mailbox(org_id=org.id, from_name="A", from_email="a@example.com", secret_ref="r")
        db.add(box)
        await db.flush()
        db.add(
            MailCredential(
                org_id=org.id,
                mailbox_id=box.id,
                kind="google_oauth",
                account_email="a@example.com",
                secret=b"x",
                granted_at=datetime.now(UTC) - timedelta(days=granted_days_ago),
            )
        )
        await db.commit()
        return box

    async def test_a_renewed_grant_closes_its_old_expiry_alerts(self, db, org):
        settings = Settings(GOOGLE_GRANT_DAYS=7)
        box = await self._mailbox(db, org, granted_days_ago=0)  # freshly renewed
        old = await _alert(db, org.id, f"mailbox_grant_expiring:{box.id}:0")
        await db.commit()

        await expiry.warn_about_expiring_grants(db, settings=settings)
        await db.commit()
        await db.refresh(old)

        assert old.resolved_at is not None
        assert "renewed" in (old.resolved_reason or "")

    async def test_a_grant_that_is_still_lapsing_keeps_its_alert_open(self, db, org):
        settings = Settings(GOOGLE_GRANT_DAYS=7)
        box = await self._mailbox(db, org, granted_days_ago=9)  # expired
        old = await _alert(db, org.id, f"mailbox_grant_expiring:{box.id}:0")
        await db.commit()

        await expiry.warn_about_expiring_grants(db, settings=settings)
        await db.commit()
        await db.refresh(old)

        assert old.resolved_at is None


class TestWhatTheScreensSee:
    async def test_the_list_hides_resolved_alerts_unless_asked(self, api, owner, db, org):
        open_row = await _alert(db, org.id, "jobs_dead", message="open one")
        await _alert(
            db,
            org.id,
            "mailbox_grant_expiring:m:0",
            message="closed one",
            resolved_at=datetime.now(UTC),
            resolved_reason="The Gmail connection was renewed.",
        )
        await db.commit()

        shown = api.get("/api/v1/admin/alerts", headers=owner).json()["alerts"]
        history = api.get("/api/v1/admin/alerts?resolved=true", headers=owner).json()["alerts"]

        assert [a["id"] for a in shown if a["message"] in ("open one", "closed one")] == [
            str(open_row.id)
        ]
        closed = [a for a in history if a["message"] == "closed one"]
        assert closed and closed[0]["resolved_reason"] == "The Gmail connection was renewed."

    async def test_the_header_counts_only_open_critical_alerts(self, api, owner, db, org):
        before = api.get("/api/v1/admin/needs-attention", headers=owner).json()["critical_alerts"]
        await _alert(db, org.id, "a_open", severity="critical")
        await _alert(db, org.id, "a_warning", severity="warning")
        await _alert(db, org.id, "a_acked", severity="critical", acked_at=datetime.now(UTC))
        await _alert(db, org.id, "a_resolved", severity="critical", resolved_at=datetime.now(UTC))
        await db.commit()

        after = api.get("/api/v1/admin/needs-attention", headers=owner).json()["critical_alerts"]

        assert after == before + 1

    async def test_the_rows_in_the_table_stay_after_resolving(self, db, org):
        row = await _alert(db, org.id, "worker_task_stalled")
        await db.commit()
        await ops.resolve_alerts(db, org_id=org.id, prefix="worker_task_stalled", reason="ok")
        await db.commit()
        assert await db.scalar(select(Alert.id).where(Alert.id == row.id)) == row.id
