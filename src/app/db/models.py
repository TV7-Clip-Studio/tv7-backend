from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)

# ... (skipping unchanged lines)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

__all__ = [
    "User",
    "UserOAuthAccount",
    "Video",
    "Clip",
    "CloudAiCreditTransaction",
    "CloudAiCreditTransactionKind",
    "CloudAiRequest",
    "CloudAiRequestStatus",
    "PublishJob",
    "UploadedAsset",
    "PublishJobStatus",
    "YouTubeCredential",
    "YouTubeOAuthState",
    "VideoStatus",
    "ClipStatus",
    "AuthProvider",
    "ClipGenerationMode",
    "VideoIngestType",
]


class VideoStatus(StrEnum):
    INGESTED = "ingested"
    PROCESSING = "processing"
    READY = "ready"
    ERROR = "error"


class ClipStatus(StrEnum):
    RENDERING = "rendering"
    READY = "ready"
    PUBLISHED_PARTIAL = "published_partial"
    PUBLISHED_ALL = "published_all"
    ERROR = "error"


class AuthProvider(StrEnum):
    EMAIL = "email"
    GOOGLE = "google"


class ClipGenerationMode(StrEnum):
    REPLACE = "replace"
    APPEND = "append"


class VideoIngestType(StrEnum):
    YOUTUBE = "youtube"
    UPLOAD = "upload"


class CloudAiCreditTransactionKind(StrEnum):
    GRANT = "grant"
    USAGE = "usage"
    ADJUSTMENT = "adjustment"


class CloudAiRequestStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class UserOAuthAccount(Base):
    __tablename__ = "user_oauth_accounts"
    __table_args__ = (
        UniqueConstraint("provider", "provider_user_id", name="uq_oauth_provider_user"),
        UniqueConstraint("user_id", "provider", name="uq_user_provider"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    provider_user_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    picture_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    user: Mapped[User] = relationship(
        "User",
        back_populates="oauth_accounts",
    )


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(255))
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    primary_auth_provider: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=AuthProvider.EMAIL.value,
        server_default=AuthProvider.EMAIL.value,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("TRUE"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    oauth_accounts: Mapped[list[UserOAuthAccount]] = relationship(
        "UserOAuthAccount",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    youtube_credentials: Mapped[list[YouTubeCredential]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    cloud_ai_credit_transactions: Mapped[list[CloudAiCreditTransaction]] = relationship(
        "CloudAiCreditTransaction",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    cloud_ai_requests: Mapped[list[CloudAiRequest]] = relationship(
        "CloudAiRequest",
        back_populates="user",
        cascade="all, delete-orphan",
    )


class CloudAiCreditTransaction(Base):
    __tablename__ = "cloud_ai_credit_transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    request_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("cloud_ai_requests.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user: Mapped[User] = relationship(
        "User",
        back_populates="cloud_ai_credit_transactions",
        foreign_keys=[user_id],
    )
    request: Mapped[CloudAiRequest | None] = relationship(
        "CloudAiRequest",
        back_populates="credit_transactions",
        foreign_keys=[request_id],
    )


class CloudAiRequest(Base):
    __tablename__ = "cloud_ai_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    credits_charged: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user: Mapped[User] = relationship("User", back_populates="cloud_ai_requests")
    credit_transactions: Mapped[list[CloudAiCreditTransaction]] = relationship(
        "CloudAiCreditTransaction",
        back_populates="request",
        foreign_keys=[CloudAiCreditTransaction.request_id],
    )


class Video(Base):
    __tablename__ = "videos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_url: Mapped[str] = mapped_column(String(512), nullable=False)
    local_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    ingest_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=VideoIngestType.YOUTUBE.value,
        server_default=VideoIngestType.YOUTUBE.value,
    )
    original_filename: Mapped[str | None] = mapped_column(String(512), nullable=True)
    upload_checksum: Mapped[str | None] = mapped_column(String(128), nullable=True)
    upload_file_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    upload_original_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    transcript_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    transcript_language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    requested_by_user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    workspace_root: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    render_batch_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=VideoStatus.INGESTED.value,
        server_default=VideoStatus.INGESTED.value,
    )
    clip_generation_mode: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=ClipGenerationMode.REPLACE.value,
        server_default=ClipGenerationMode.REPLACE.value,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    clips: Mapped[list[Clip]] = relationship(
        back_populates="video",
        cascade="all, delete-orphan",
    )
    requested_by: Mapped[User | None] = relationship(foreign_keys=[requested_by_user_id])


class Clip(Base):
    __tablename__ = "clips"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    video_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("videos.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    start_sec: Mapped[float] = mapped_column(Float, nullable=False)
    end_sec: Mapped[float] = mapped_column(Float, nullable=False)
    local_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    asset_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    asset_checksum: Mapped[str | None] = mapped_column(String(128), nullable=True)
    asset_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    ready_local_only: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("FALSE"), default=False
    )
    caption_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    render_width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    render_height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    frame_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    thumbnail_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=ClipStatus.RENDERING.value,
        server_default=ClipStatus.RENDERING.value,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    video: Mapped[Video] = relationship(back_populates="clips")


class PublishJobStatus(StrEnum):
    PENDING = "pending"
    CANCELLED = "cancelled"
    QUEUED = "queued"
    PUBLISHING = "publishing"
    PARTIAL = "partial"
    COMPLETE = "complete"
    FAILED = "failed"
    RECONCILE = "reconcile"


class PublishJob(Base):
    __tablename__ = "publish_jobs"
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_publish_jobs_user_idempotency"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    clip_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("clips.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    platform: Mapped[str] = mapped_column(String(64), nullable=False)
    user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    asset_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("uploaded_assets.id", ondelete="SET NULL"), nullable=True
    )
    scheduled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    target_account_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    creator_profile_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    caption: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    attempt_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0", default=0
    )
    next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    lease_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    remote_post_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    provider_upload_uri_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=PublishJobStatus.PENDING.value,
        server_default=PublishJobStatus.PENDING.value,
    )
    asset_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    asset_checksum: Mapped[str | None] = mapped_column(String(128), nullable=True)
    asset_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    response_payload: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    clip: Mapped[Clip] = relationship("Clip")


class UploadedAsset(Base):
    __tablename__ = "uploaded_assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    storage_backend: Mapped[str] = mapped_column(
        String(16), nullable=False, default="local", server_default="local"
    )
    checksum: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    content_type: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class YouTubeCredential(Base):
    __tablename__ = "youtube_credentials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    access_token: Mapped[str] = mapped_column(String(2048), nullable=False)
    refresh_token: Mapped[str] = mapped_column(String(2048), nullable=False)
    token_encryption_version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    channel_id: Mapped[str | None] = mapped_column(String(128), nullable=True, unique=True)
    channel_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    creator_profile_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    token_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scope: Mapped[str | None] = mapped_column(String(512), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    user: Mapped[User] = relationship(back_populates="youtube_credentials")


class YouTubeOAuthState(Base):
    __tablename__ = "youtube_oauth_states"

    state_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    creator_profile_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    code_verifier_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SocialCredential(Base):
    __tablename__ = "social_credentials"
    __table_args__ = (UniqueConstraint("platform", "provider_account_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    platform: Mapped[str] = mapped_column(String(20))
    provider_account_id: Mapped[str] = mapped_column(String(128))
    display_name: Mapped[str] = mapped_column(String(255))
    creator_profile_id: Mapped[str] = mapped_column(String(80))
    access_token_encrypted: Mapped[str] = mapped_column(Text)
    refresh_token_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    scope: Mapped[str] = mapped_column(String(512))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    refresh_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SocialOAuthState(Base):
    __tablename__ = "social_oauth_states"
    state_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    platform: Mapped[str] = mapped_column(String(20))
    creator_profile_id: Mapped[str] = mapped_column(String(80))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LocalYouTubeUpload(Base):
    """Provider upload metadata; source/clip bytes never enter Backend."""

    __tablename__ = "local_youtube_uploads"
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_local_youtube_owner_key"),
        UniqueConstraint(
            "user_id",
            "creator_profile_id",
            "target_account_ref",
            "checksum_sha256",
            "size_bytes",
            "content_type",
            name="uq_local_youtube_render_target",
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    creator_profile_id: Mapped[str] = mapped_column(String(80), index=True)
    target_account_ref: Mapped[str] = mapped_column(String(255))
    local_clip_id: Mapped[str] = mapped_column(String(255))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    title: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    checksum_sha256: Mapped[str] = mapped_column(String(64))
    content_type: Mapped[str] = mapped_column(String(64))
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="initiating")
    provider_upload_uri_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    remote_video_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(255), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ReleaseCampaign(Base):
    """Owner-scoped release intent; imported posts remain producer observations."""

    __tablename__ = "release_campaigns"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "creator_profile_id",
            "producer_namespace",
            "release_id",
            name="uq_release_campaign_owner",
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    creator_profile_id: Mapped[str] = mapped_column(String(80), index=True)
    producer_namespace: Mapped[str] = mapped_column(String(120))
    release_id: Mapped[str] = mapped_column(String(120))
    package_revision: Mapped[int] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer, default=1)
    package_digest: Mapped[str] = mapped_column(String(64))
    package_json: Mapped[str] = mapped_column(Text)
    schedule_json: Mapped[str] = mapped_column(Text, default="{}")
    reviews_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class CampaignSlot(Base):
    """Reserved proposed slot per destination, with concurrent collision protection."""

    __tablename__ = "campaign_slots"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "creator_profile_id",
            "platform",
            "target_account_ref",
            "scheduled_at",
            name="uq_campaign_destination_slot",
        ),
        UniqueConstraint(
            "user_id",
            "creator_profile_id",
            "platform",
            "target_account_ref",
            "checksum_sha256",
            name="uq_campaign_destination_media",
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    campaign_id: Mapped[int] = mapped_column(
        ForeignKey("release_campaigns.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    creator_profile_id: Mapped[str] = mapped_column(String(80))
    asset_id: Mapped[str] = mapped_column(String(120))
    platform: Mapped[str] = mapped_column(String(20))
    target_account_ref: Mapped[str] = mapped_column(String(255))
    checksum_sha256: Mapped[str] = mapped_column(String(64))
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
