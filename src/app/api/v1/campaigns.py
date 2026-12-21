from __future__ import annotations

import json
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.campaign_schemas import (
    CampaignImport,
    CampaignRead,
    CreativeReview,
    ScheduleChange,
    ScheduleProposal,
)
from app.db.models import ReleaseCampaign, User
from app.deps.db import get_session
from app.deps.security import require_jwt_user
from app.services import campaigns

router = APIRouter()


@router.get("", response_model=list[CampaignRead])
async def list_campaigns(
    creator_profile_id: str = Query(min_length=1, max_length=80),
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_jwt_user),
) -> list[dict]:
    rows = (
        (
            await session.execute(
                select(ReleaseCampaign)
                .where(
                    ReleaseCampaign.user_id == user.id,
                    ReleaseCampaign.creator_profile_id == creator_profile_id,
                )
                .order_by(ReleaseCampaign.updated_at.desc())
                .limit(100)
            )
        )
        .scalars()
        .all()
    )
    return [await campaigns.read_campaign(session, row) for row in rows]


@router.get("/{campaign_id}", response_model=CampaignRead)
async def get_campaign(
    campaign_id: int,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_jwt_user),
) -> dict:
    return await campaigns.read_campaign(
        session, await campaigns.owned(session, campaign_id, user.id)
    )


@router.post("", status_code=201, response_model=CampaignRead)
async def import_campaign(
    payload: CampaignImport,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_jwt_user),
) -> dict:
    item = await campaigns.import_package(
        session, user.id, payload.creator_profile_id, payload.package
    )
    return await campaigns.read_campaign(session, item)


@router.put("/{campaign_id}/dates", response_model=CampaignRead)
async def update_dates(
    campaign_id: int,
    payload: ScheduleChange,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_jwt_user),
) -> dict:
    item = await campaigns.owned(session, campaign_id, user.id)
    return await campaigns.read_campaign(
        session, await campaigns.save_dates(session, item, payload.expected_version, payload.dates)
    )


@router.post("/{campaign_id}/propose", response_model=CampaignRead)
async def propose_dates(
    campaign_id: int,
    payload: ScheduleProposal,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_jwt_user),
) -> dict:
    item = await campaigns.owned(session, campaign_id, user.id)
    return await campaigns.read_campaign(
        session,
        await campaigns.propose_dates(session, item, payload.expected_version, payload.start_date),
    )


@router.put("/{campaign_id}/reviews", response_model=CampaignRead)
async def record_review(
    campaign_id: int,
    payload: CreativeReview,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_jwt_user),
) -> dict:
    item = await campaigns.owned(session, campaign_id, user.id)
    package = json.loads(item.package_json)
    asset = next((a for a in package["assets"] if a["asset_id"] == payload.asset_id), None)
    if asset is None or asset["sha256"] != payload.sha256:
        raise HTTPException(409, "Review must refer to the current asset hash")
    reviews = json.loads(item.reviews_json)
    reviews[payload.asset_id] = {
        **payload.model_dump(exclude={"expected_version", "asset_id"}),
        "reviewed_at": datetime.now(UTC).isoformat(),
    }
    return await campaigns.read_campaign(
        session,
        await campaigns.change(
            session, item, payload.expected_version, {"reviews_json": campaigns.serialized(reviews)}
        ),
    )
