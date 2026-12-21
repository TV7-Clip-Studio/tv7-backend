"""Durable campaign planning. Provider execution stays in publishing services."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.campaign_schemas import ReleaseAsset, ReleasePackage
from app.db.models import CampaignSlot, ReleaseCampaign, YouTubeCredential


def serialized(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def remaining_targets(package: ReleasePackage, asset: ReleaseAsset) -> list:
    published = {(post.platform, post.target_account_ref) for post in asset.existing_posts}
    return [
        target
        for target in package.targets
        if (target.platform, target.target_account_ref) not in published
    ]


async def read_campaign(session: AsyncSession, item: ReleaseCampaign) -> dict:
    package = json.loads(item.package_json)
    channels = set(
        (
            await session.execute(
                select(YouTubeCredential.channel_id).where(
                    YouTubeCredential.user_id == item.user_id,
                    YouTubeCredential.creator_profile_id == item.creator_profile_id,
                )
            )
        )
        .scalars()
        .all()
    )
    destinations = []
    for target in package["targets"]:
        channel = target["target_account_ref"].removeprefix("youtube:")
        state = "adapter_pending"
        if target["platform"] == "youtube":
            state = "connection_recorded" if channel in channels else "connection_required"
        destinations.append({**target, "connection_status": state, "dispatch_enabled": False})
    return {
        "id": item.id,
        "creator_profile_id": item.creator_profile_id,
        "version": item.version,
        "package": package,
        "destinations": destinations,
        "dates": json.loads(item.schedule_json),
        "reviews": json.loads(item.reviews_json),
        "execution": "planning_only",
    }


async def owned(session: AsyncSession, campaign_id: int, user_id: int) -> ReleaseCampaign:
    item = await session.get(ReleaseCampaign, campaign_id)
    if item is None or item.user_id != user_id:
        raise HTTPException(404, "Campaign not found")
    return item


async def change(
    session: AsyncSession,
    item: ReleaseCampaign,
    expected_version: int,
    values: dict,
    slots: list[CampaignSlot] | None = None,
) -> ReleaseCampaign:
    result = await session.execute(
        update(ReleaseCampaign)
        .where(
            ReleaseCampaign.id == item.id,
            ReleaseCampaign.user_id == item.user_id,
            ReleaseCampaign.version == expected_version,
        )
        .values(**values, version=expected_version + 1)
        .execution_options(synchronize_session=False)
    )
    if int(getattr(result, "rowcount", 0)) != 1:
        await session.rollback()
        raise HTTPException(409, "Campaign changed; refresh before saving")
    if slots is not None:
        await session.execute(delete(CampaignSlot).where(CampaignSlot.campaign_id == item.id))
        session.add_all(slots)
    try:
        await session.commit()
    except IntegrityError as error:
        await session.rollback()
        raise HTTPException(409, "A destination slot or this media is already reserved") from error
    await session.refresh(item)
    return item


async def import_package(
    session: AsyncSession, user_id: int, profile: str, package: ReleasePackage
) -> ReleaseCampaign:
    payload = serialized(package.model_dump(mode="json"))
    if len(payload.encode()) > 512 * 1024:
        raise HTTPException(413, "Release package exceeds 512 KiB")
    digest = hashlib.sha256(payload.encode()).hexdigest()
    item = (
        await session.execute(
            select(ReleaseCampaign).where(
                ReleaseCampaign.user_id == user_id,
                ReleaseCampaign.creator_profile_id == profile,
                ReleaseCampaign.producer_namespace == package.producer_namespace,
                ReleaseCampaign.release_id == package.release_id,
            )
        )
    ).scalar_one_or_none()
    if item is not None:
        if digest == item.package_digest:
            return item
        if package.revision != item.package_revision + 1:
            raise HTTPException(409, "Changed packages require the next package revision")
        # Any package replacement invalidates planning/review, avoiding stale approvals.
        return await change(
            session,
            item,
            item.version,
            {
                "package_json": payload,
                "package_digest": digest,
                "package_revision": package.revision,
                "schedule_json": "{}",
                "reviews_json": "{}",
            },
            slots=[],
        )
    item = ReleaseCampaign(
        user_id=user_id,
        creator_profile_id=profile,
        producer_namespace=package.producer_namespace,
        release_id=package.release_id,
        package_revision=package.revision,
        package_digest=digest,
        package_json=payload,
        version=1,
        schedule_json="{}",
        reviews_json="{}",
    )
    session.add(item)
    try:
        await session.commit()
    except IntegrityError as error:
        await session.rollback()
        raise HTTPException(
            409, "Concurrent package import; retry the identical package"
        ) from error
    await session.refresh(item)
    return item


async def save_dates(
    session: AsyncSession,
    item: ReleaseCampaign,
    expected_version: int,
    dates: dict[str, datetime | None],
) -> ReleaseCampaign:
    package = ReleasePackage.model_validate_json(item.package_json)
    assets = {asset.asset_id: asset for asset in package.assets}
    saved = json.loads(item.schedule_json)
    now = datetime.now(UTC)
    for key, timestamp in dates.items():
        asset = assets.get(key)
        if asset is None or asset.role not in {"master", "clip"}:
            raise HTTPException(422, "Only known master or clip assets can have release dates")
        if timestamp is None:
            saved.pop(key, None)
        elif timestamp <= now:
            raise HTTPException(422, "Proposed release dates must be in the future")
        elif not remaining_targets(package, asset):
            raise HTTPException(
                422, "This asset already has producer receipts for all destinations"
            )
        else:
            saved[key] = timestamp.isoformat()
    slots = []
    for asset_id, timestamp in saved.items():
        asset = assets[asset_id]
        for target in remaining_targets(package, asset):
            slots.append(
                CampaignSlot(
                    campaign_id=item.id,
                    user_id=item.user_id,
                    creator_profile_id=item.creator_profile_id,
                    asset_id=asset_id,
                    platform=target.platform,
                    target_account_ref=target.target_account_ref,
                    checksum_sha256=asset.sha256,
                    scheduled_at=datetime.fromisoformat(timestamp),
                )
            )
    return await change(
        session, item, expected_version, {"schedule_json": serialized(saved)}, slots
    )


async def propose_dates(
    session: AsyncSession, item: ReleaseCampaign, expected_version: int, start_date: date
) -> ReleaseCampaign:
    package = ReleasePackage.model_validate_json(item.package_json)
    zone = ZoneInfo(package.timezone)
    candidates = [
        asset
        for asset in package.assets
        if asset.role in {"master", "clip"}
        and remaining_targets(package, asset)
        and asset.asset_id not in json.loads(item.schedule_json)
    ]
    reservations = (
        (
            await session.execute(
                select(CampaignSlot).where(
                    CampaignSlot.user_id == item.user_id,
                    CampaignSlot.creator_profile_id == item.creator_profile_id,
                )
            )
        )
        .scalars()
        .all()
    )
    occupied = {
        (
            slot.platform,
            slot.target_account_ref,
            (
                slot.scheduled_at.replace(tzinfo=UTC)
                if slot.scheduled_at.tzinfo is None
                else slot.scheduled_at.astimezone(UTC)
            ),
        )
        for slot in reservations
    }
    media = {
        (slot.platform, slot.target_account_ref, slot.checksum_sha256) for slot in reservations
    }
    dates: dict[str, datetime | None] = {}
    day = max(start_date, datetime.now(zone).date())
    now = datetime.now(UTC)
    for asset in candidates:
        targets = remaining_targets(package, asset)
        if any((t.platform, t.target_account_ref, asset.sha256) in media for t in targets):
            continue
        found = False
        for _ in range(366):
            for hour in (12, 19):
                stamp = datetime.combine(day, time(hour), zone).astimezone(UTC)
                if stamp <= now or any(
                    (target.platform, target.target_account_ref, stamp) in occupied
                    for target in targets
                ):
                    continue
                dates[asset.asset_id] = stamp
                occupied.update((t.platform, t.target_account_ref, stamp) for t in targets)
                media.update((t.platform, t.target_account_ref, asset.sha256) for t in targets)
                found = True
                break
            if found:
                break
            day += timedelta(days=1)
        if not found:
            raise HTTPException(409, "No free campaign slots within one year")
    return await save_dates(session, item, expected_version, dates)
