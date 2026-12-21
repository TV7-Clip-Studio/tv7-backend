"""Versioned producer packages and owner-authored campaign review requests."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Annotated, Literal
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,119}$")]
Platform = Literal["youtube", "instagram", "tiktok"]
MAX_REVIEW_REFERENCE = 2000


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Destination(StrictModel):
    platform: Platform
    target_account_ref: str = Field(min_length=1, max_length=255, pattern=r"^[A-Za-z0-9_:@./-]+$")

    @model_validator(mode="after")
    def canonical_account(self) -> Destination:
        value = self.target_account_ref.removeprefix(self.platform + ":")
        if self.platform in {"instagram", "tiktok"}:
            value = value.removeprefix("@").lower()
        if not value:
            raise ValueError("An account identity is required")
        self.target_account_ref = self.platform + ":" + value
        return self


class MediaProperties(StrictModel):
    duration_seconds: float = Field(gt=0, le=86400, allow_inf_nan=False)
    width: int = Field(gt=0, le=32768)
    height: int = Field(gt=0, le=32768)
    fps: float = Field(gt=0, le=240, allow_inf_nan=False)


class ProducerReview(StrictModel):
    status: Literal["candidate", "approved"] = "candidate"
    evidence: list[str] = Field(default_factory=list, max_length=30)
    sensory_access: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("evidence", "sensory_access")
    @classmethod
    def bounded_notes(cls, value: list[str]) -> list[str]:
        if any(len(item) > MAX_REVIEW_REFERENCE for item in value):
            raise ValueError("Review references must be at most 2000 characters")
        return value


class ExistingPost(Destination):
    provider_post_id: str = Field(min_length=1, max_length=255)
    url: str = Field(min_length=1, max_length=2048)
    observed_at: datetime
    provenance: Literal["producer_record"] = "producer_record"

    @field_validator("observed_at")
    @classmethod
    def aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("observed_at must include a timezone")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def platform_url(self) -> ExistingPost:
        parsed = urlsplit(self.url)
        hosts = {
            "youtube": {"youtube.com", "www.youtube.com", "youtu.be"},
            "instagram": {"instagram.com", "www.instagram.com"},
            "tiktok": {"tiktok.com", "www.tiktok.com"},
        }
        if (
            parsed.scheme != "https"
            or parsed.hostname not in hosts[self.platform]
            or parsed.username
            or parsed.password
            or parsed.fragment
        ):
            raise ValueError("Receipt URL must be a public post URL for its platform")
        if parsed.query:
            query = parse_qs(parsed.query)
            if (
                self.platform != "youtube"
                or parsed.path != "/watch"
                or set(query) != {"v"}
                or query["v"] != [self.provider_post_id]
            ):
                raise ValueError(
                    "Use a canonical post URL without tracking or credential parameters"
                )
        return self


class ReleaseAsset(StrictModel):
    asset_id: Identifier
    role: Literal["master", "clip", "cover", "audio", "source", "project"]
    uri: str = Field(min_length=1, max_length=2048)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=10000)
    parent_asset_id: Identifier | None = None
    media: MediaProperties | None = None
    review: ProducerReview = Field(default_factory=ProducerReview)
    existing_posts: list[ExistingPost] = Field(default_factory=list, max_length=12)

    @field_validator("uri")
    @classmethod
    def reference_only(cls, value: str) -> str:
        parsed = urlsplit(value)
        if value.startswith("/") and "\x00" not in value:
            return value
        if (
            parsed.scheme == "https"
            and parsed.netloc
            and not (parsed.username or parsed.password or parsed.query or parsed.fragment)
        ):
            return value
        raise ValueError(
            "Use an absolute local path or an HTTPS asset reference without credentials"
        )

    @model_validator(mode="after")
    def unique_posts(self) -> ReleaseAsset:
        keys = [(item.platform, item.target_account_ref) for item in self.existing_posts]
        if len(set(keys)) != len(keys):
            raise ValueError("An asset may have only one historical post per destination")
        return self


class ReleasePackage(StrictModel):
    schema_version: Literal[1]
    release_id: Identifier
    revision: int = Field(ge=1)
    producer_namespace: Identifier
    project_id: Identifier
    title: str = Field(min_length=1, max_length=200)
    timezone: str = Field(max_length=80)
    description: str = Field(default="", max_length=10000)
    creative_brief: str = Field(default="", max_length=20000)
    assets: list[ReleaseAsset] = Field(min_length=1, max_length=100)
    targets: list[Destination] = Field(min_length=1, max_length=12)

    @field_validator("timezone")
    @classmethod
    def valid_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError("Use an IANA timezone") from error
        return value

    @model_validator(mode="after")
    def valid_graph(self) -> ReleasePackage:
        assets = {item.asset_id: item for item in self.assets}
        if len(assets) != len(self.assets):
            raise ValueError("Asset IDs must be unique")
        if sum(item.role == "master" for item in self.assets) != 1:
            raise ValueError("A release must contain exactly one master")
        targets = {(item.platform, item.target_account_ref) for item in self.targets}
        if len(targets) != len(self.targets):
            raise ValueError("Destinations must be unique")
        for asset in self.assets:
            seen = {asset.asset_id}
            parent = asset.parent_asset_id
            if asset.role == "clip" and not parent:
                raise ValueError("Clips require a parent asset")
            while parent:
                if parent in seen or parent not in assets:
                    raise ValueError("Asset parents must exist and form an acyclic graph")
                seen.add(parent)
                parent = assets[parent].parent_asset_id
            for post in asset.existing_posts:
                if (post.platform, post.target_account_ref) not in targets:
                    raise ValueError("Historical receipts must reference a package destination")
        return self


class CampaignImport(StrictModel):
    creator_profile_id: str = Field(min_length=1, max_length=80)
    package: ReleasePackage


class ScheduleChange(StrictModel):
    expected_version: int = Field(ge=1)
    dates: dict[Identifier, datetime | None] = Field(max_length=100)

    @field_validator("dates")
    @classmethod
    def aware_dates(cls, value: dict[str, datetime | None]) -> dict[str, datetime | None]:
        for key, timestamp in value.items():
            if timestamp is not None:
                if timestamp.tzinfo is None or timestamp.utcoffset() is None:
                    raise ValueError("Release dates must include a timezone")
                value[key] = timestamp.astimezone(UTC)
        return value


class ScheduleProposal(StrictModel):
    expected_version: int = Field(ge=1)
    start_date: date


class CreativeReview(StrictModel):
    expected_version: int = Field(ge=1)
    asset_id: Identifier
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    watched: bool
    listened: bool
    story_and_style: bool
    notes: str = Field(min_length=1, max_length=4000)
    accepted: bool

    @model_validator(mode="after")
    def acceptance_evidence(self) -> CreativeReview:
        if self.accepted and not (self.watched and self.listened and self.story_and_style):
            raise ValueError("Acceptance requires watching, listening and story/style review")
        return self


class RecordedCreativeReview(StrictModel):
    sha256: str
    watched: bool
    listened: bool
    story_and_style: bool
    notes: str
    accepted: bool
    reviewed_at: str


class DestinationReadiness(Destination):
    connection_status: Literal["connection_recorded", "connection_required", "adapter_pending"]
    dispatch_enabled: Literal[False]


class CampaignRead(StrictModel):
    id: int
    creator_profile_id: str
    version: int
    package: ReleasePackage
    destinations: list[DestinationReadiness]
    dates: dict[str, str]
    reviews: dict[str, RecordedCreativeReview]
    execution: Literal["planning_only"]
