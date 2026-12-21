from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.campaign_schemas import ReleasePackage
from app.core.security import hash_password
from app.db.base import Base, get_sessionmaker
from app.db.models import CampaignSlot, ReleaseCampaign, User
from app.services.campaigns import import_package, save_dates

pytestmark = pytest.mark.asyncio


def package() -> dict:
    target = {"platform": "youtube", "target_account_ref": "youtube:synthetic-channel"}
    return {
        "schema_version": 1,
        "release_id": f"demo-{uuid4().hex}",
        "revision": 1,
        "producer_namespace": "synthetic-producer",
        "project_id": "demo",
        "title": "A small adventure",
        "timezone": "America/Argentina/Buenos_Aires",
        "creative_brief": "Setup, consequence and payoff.",
        "targets": [target],
        "assets": [
            {
                "asset_id": "master",
                "role": "master",
                "uri": "/private/master.mp4",
                "sha256": "a" * 64,
                "title": "Full trailer",
                "existing_posts": [
                    {
                        **target,
                        "provider_post_id": "historical-demo",
                        "url": "https://youtu.be/historical-demo",
                        "observed_at": "2026-01-01T12:00:00Z",
                    }
                ],
            },
            {
                "asset_id": "clip-1",
                "role": "clip",
                "uri": "/private/clip.mp4",
                "sha256": "b" * 64,
                "parent_asset_id": "master",
                "title": "The surprise",
                "review": {"status": "candidate", "evidence": [], "sensory_access": []},
            },
            {
                "asset_id": "clip-2",
                "role": "clip",
                "uri": "/private/other.mp4",
                "sha256": "c" * 64,
                "parent_asset_id": "master",
                "title": "The payoff",
            },
        ],
    }


async def ingest(client, headers, draft, profile="producer-profile"):
    response = await client.post(
        "/api/v1/campaigns",
        json={
            "creator_profile_id": profile,
            "package": draft,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_import_propose_review_retry_and_revision(async_client, auth_headers):
    draft = package()
    first = await ingest(async_client, auth_headers, draft)
    repeated = await ingest(async_client, auth_headers, draft)
    assert repeated == first
    tomorrow = (datetime.now(UTC) + timedelta(days=1)).date().isoformat()
    response = await async_client.post(
        f"/api/v1/campaigns/{first['id']}/propose",
        json={
            "expected_version": 1,
            "start_date": tomorrow,
        },
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    planned = response.json()
    assert planned["execution"] == "planning_only"
    assert set(planned["dates"]) == {"clip-1", "clip-2"}
    assert list(planned["dates"].values()) == [
        f"{tomorrow}T15:00:00+00:00",
        f"{tomorrow}T22:00:00+00:00",
    ]
    # Import retries do not erase existing work or silently accept candidate content.
    assert (await ingest(async_client, auth_headers, draft))["dates"] == planned["dates"]
    assert planned["reviews"] == {}
    review = {
        "expected_version": planned["version"],
        "asset_id": "clip-1",
        "sha256": "b" * 64,
        "watched": True,
        "listened": False,
        "story_and_style": True,
        "notes": "Readability checked; mix needs a listen.",
        "accepted": True,
    }
    result = await async_client.put(
        f"/api/v1/campaigns/{first['id']}/reviews", json=review, headers=auth_headers
    )
    assert result.status_code == 422
    review["listened"] = True
    result = await async_client.put(
        f"/api/v1/campaigns/{first['id']}/reviews", json=review, headers=auth_headers
    )
    assert result.status_code == 200, result.text
    accepted = result.json()
    assert accepted["reviews"]["clip-1"]["accepted"]
    stale = await async_client.put(
        f"/api/v1/campaigns/{first['id']}/dates",
        json={
            "expected_version": planned["version"],
            "dates": {"clip-1": None},
        },
        headers=auth_headers,
    )
    assert stale.status_code == 409
    draft["assets"][1]["sha256"] = "d" * 64
    conflict = await async_client.post(
        "/api/v1/campaigns",
        json={
            "creator_profile_id": "producer-profile",
            "package": draft,
        },
        headers=auth_headers,
    )
    assert conflict.status_code == 409
    draft["revision"] = 2
    revised = await ingest(async_client, auth_headers, draft)
    assert revised["dates"] == revised["reviews"] == {}
    review["expected_version"] = revised["version"]
    result = await async_client.put(
        f"/api/v1/campaigns/{first['id']}/reviews", json=review, headers=auth_headers
    )
    assert result.status_code == 409


async def test_campaign_owner_profile_and_slot_isolation(async_client, auth_headers):
    draft = package()
    first = await ingest(async_client, auth_headers, draft)
    second_draft = deepcopy(draft)
    second_draft["release_id"] += "-other"
    second = await ingest(async_client, auth_headers, second_draft)
    stamp = (datetime.now(UTC) + timedelta(days=3)).isoformat()
    body = {"expected_version": 1, "dates": {"clip-1": stamp}}
    path = f"/api/v1/campaigns/{first['id']}/dates"
    result = await async_client.put(path, json=body, headers=auth_headers)
    assert result.status_code == 200, result.text
    result = await async_client.put(
        f"/api/v1/campaigns/{second['id']}/dates", json=body, headers=auth_headers
    )
    assert result.status_code == 409
    other_profile = await ingest(async_client, auth_headers, second_draft, "other-profile")
    result = await async_client.put(
        f"/api/v1/campaigns/{other_profile['id']}/dates", json=body, headers=auth_headers
    )
    assert result.status_code == 200, result.text
    # Unauthenticated access cannot list or import.
    assert (
        await async_client.get("/api/v1/campaigns?creator_profile_id=producer-profile")
    ).status_code == 401
    # A separate owner's JWT must not read, schedule, or approve the first owner's campaign.

    email = f"other-{uuid4().hex}@example.com"
    async with get_sessionmaker()() as session:
        session.add(
            User(email=email, full_name="Other", password_hash=hash_password("test-password"))
        )
        await session.commit()
    login = await async_client.post(
        "/api/v1/auth/login", json={"email": email, "password": "test-password"}
    )
    other = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert (
        await async_client.get(f"/api/v1/campaigns/{first['id']}", headers=other)
    ).status_code == 404
    assert (await async_client.put(path, json=body, headers=other)).status_code == 404
    assert (
        await async_client.get(
            "/api/v1/campaigns?creator_profile_id=producer-profile", headers=other
        )
    ).json() == []


@pytest.mark.parametrize(
    "defect", ["cycle", "unknown_parent", "duplicate", "secret_uri", "timezone"]
)
async def test_invalid_package_rejected(async_client, auth_headers, defect):
    draft = package()
    if defect == "cycle":
        draft["assets"][0]["parent_asset_id"] = "clip-1"
    elif defect == "unknown_parent":
        draft["assets"][1]["parent_asset_id"] = "missing"
    elif defect == "duplicate":
        draft["assets"][1]["asset_id"] = "master"
    elif defect == "secret_uri":
        draft["assets"][0]["uri"] = "https://user:password@example.com/master.mp4?token=secret"
    else:
        draft["timezone"] = "unknown/zone"
    response = await async_client.post(
        "/api/v1/campaigns",
        json={
            "creator_profile_id": "profile",
            "package": draft,
        },
        headers=auth_headers,
    )
    assert response.status_code == 422


async def test_dates_are_future_aware_and_never_republish_recorded_master(
    async_client, auth_headers
):
    first = await ingest(async_client, auth_headers, package())
    for dates in (
        {"clip-1": "2030-01-01T12:00:00"},
        {"clip-1": "2020-01-01T12:00:00Z"},
        {"master": "2099-01-01T12:00:00Z"},
        {"unknown": "2099-01-01T12:00:00Z"},
    ):
        result = await async_client.put(
            f"/api/v1/campaigns/{first['id']}/dates",
            json={
                "expected_version": 1,
                "dates": dates,
            },
            headers=auth_headers,
        )
        assert result.status_code == 422, result.text


async def test_concurrent_campaigns_cannot_reserve_the_same_destination(tmp_path):

    engine = create_async_engine("sqlite+aiosqlite:///" + str(tmp_path / "race.sqlite"))
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with factory() as session:
        user = User(email="race@example.com", full_name="Race", password_hash="synthetic")
        session.add(user)
        await session.commit()
        owner = user.id
        first = package()
        second = deepcopy(first)
        second["release_id"] += "-second"
        second["assets"][1]["sha256"] = "d" * 64
        one = await import_package(
            session, owner, "race-profile", ReleasePackage.model_validate(first)
        )
        two = await import_package(
            session, owner, "race-profile", ReleasePackage.model_validate(second)
        )
        ids = [one.id, two.id]
    stamp = datetime.now(UTC) + timedelta(days=4)

    async def reserve(campaign_id):
        async with factory() as session:
            campaign = await session.get(ReleaseCampaign, campaign_id)
            try:
                await save_dates(session, campaign, 1, {"clip-1": stamp})
            except HTTPException as error:
                return error.status_code
            return 200

    try:
        outcomes = await asyncio.gather(*(reserve(identifier) for identifier in ids))
        assert sorted(outcomes) == [200, 409]
        async with factory() as session:
            slots = (await session.execute(select(CampaignSlot))).scalars().all()
            assert len(slots) == 1
            rows = (await session.execute(select(ReleaseCampaign))).scalars().all()
            assert sorted(row.version for row in rows) == [1, 2]
            assert sum(row.schedule_json != "{}" for row in rows) == 1
    finally:
        await engine.dispose()


async def test_youtube_watch_receipt_is_metadata_and_tracking_is_rejected(
    async_client, auth_headers
):
    draft = package()
    post = draft["assets"][0]["existing_posts"][0]
    post["url"] = "https://www.youtube.com/watch?v=historical-demo"
    response = await ingest(async_client, auth_headers, draft)
    assert response["package"]["assets"][0]["existing_posts"][0]["provenance"] == "producer_record"
    post["url"] += "&access_token=unsafe"
    response = await async_client.post(
        "/api/v1/campaigns",
        json={
            "creator_profile_id": "profile",
            "package": draft,
        },
        headers=auth_headers,
    )
    assert response.status_code == 422
