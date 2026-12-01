"""Only the owner edits a campaign's sender persona (ADR-104).

The persona is the list of things a draft may claim about the sender (hard rule 6). It is enforced
by the API, not by hiding a button: an admin can still pause and tune a campaign, and can still fix
the booking link alone (ADR-097), but cannot rewrite what the emails assert.
"""

# ruff: noqa: F811 -- the shared api/owner fixtures are imported and used as test parameters.
from __future__ import annotations

import uuid

import pytest
import pytest_asyncio

from app.db.models import Member

from .test_api_settings import api, keypair, member, owner, token_for  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest_asyncio.fixture(loop_scope="session")
async def admin(db, org, keypair):
    private, _ = keypair
    subject = f"admin-{uuid.uuid4()}"
    db.add(Member(org_id=org.id, user_id=subject, email="admin@example.com", role="admin"))
    await db.commit()
    return {"Authorization": f"Bearer {token_for(private, subject=subject)}"}


def _persona(api, headers, campaign):
    return api.get(f"/api/v1/campaigns/{campaign.id}", headers=headers).json()["persona"]


class TestPersonaEditing:
    async def test_the_owner_can_edit_the_persona(self, api, owner, campaign):
        persona = {**_persona(api, owner, campaign), "sender_role": "Co-founder"}
        response = api.patch(
            f"/api/v1/campaigns/{campaign.id}", json={"persona": persona}, headers=owner
        )
        assert response.status_code == 200, response.text
        assert _persona(api, owner, campaign)["sender_role"] == "Co-founder"

    async def test_an_admin_cannot_and_nothing_is_changed(self, api, owner, admin, campaign):
        before = _persona(api, owner, campaign)
        response = api.patch(
            f"/api/v1/campaigns/{campaign.id}",
            json={"persona": {**before, "offer": "a free year of consulting"}},
            headers=admin,
        )
        assert response.status_code == 403
        assert "owner" in response.json()["detail"]
        assert _persona(api, owner, campaign) == before

    async def test_a_member_still_cannot_patch_a_campaign_at_all(self, api, member, campaign):
        response = api.patch(
            f"/api/v1/campaigns/{campaign.id}",
            json={"persona": {"sender_name": "X"}},
            headers=member,
        )
        assert response.status_code == 403

    async def test_an_admin_can_still_fix_the_booking_link_alone(self, api, owner, admin, campaign):
        persona = {**_persona(api, owner, campaign), "booking_url": "https://cal.com/asha/intro"}
        response = api.patch(
            f"/api/v1/campaigns/{campaign.id}", json={"persona": persona}, headers=admin
        )
        assert response.status_code == 200, response.text
        assert _persona(api, owner, campaign)["booking_url"].startswith("https://cal.com/asha")

    async def test_an_admin_cannot_smuggle_another_field_in_with_the_booking_link(
        self, api, owner, admin, campaign
    ):
        before = _persona(api, owner, campaign)
        persona = {**before, "booking_url": "https://cal.com/asha/intro", "goal": "sell them a car"}
        response = api.patch(
            f"/api/v1/campaigns/{campaign.id}", json={"persona": persona}, headers=admin
        )
        assert response.status_code == 403
        assert _persona(api, owner, campaign) == before

    async def test_an_admin_can_still_change_other_campaign_fields(self, api, admin, campaign):
        response = api.patch(
            f"/api/v1/campaigns/{campaign.id}", json={"name": "Renamed"}, headers=admin
        )
        assert response.status_code == 200

    async def test_an_invalid_persona_from_the_owner_is_a_422_with_field_errors(
        self, api, owner, campaign
    ):
        response = api.patch(
            f"/api/v1/campaigns/{campaign.id}", json={"persona": {"sender_name": ""}}, headers=owner
        )
        assert response.status_code == 422
