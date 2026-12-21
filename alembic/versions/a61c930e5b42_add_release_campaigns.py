"""Add owner-scoped producer campaigns and durable local release intent."""

import sqlalchemy as sa
from alembic import op

revision = "a61c930e5b42"
down_revision = "f5a8b21c670d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "release_campaigns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("creator_profile_id", sa.String(80), nullable=False),
        sa.Column("producer_namespace", sa.String(120), nullable=False),
        sa.Column("release_id", sa.String(120), nullable=False),
        sa.Column("package_revision", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("package_digest", sa.String(64), nullable=False),
        sa.Column("package_json", sa.Text(), nullable=False),
        sa.Column("schedule_json", sa.Text(), nullable=False),
        sa.Column("reviews_json", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "user_id",
            "creator_profile_id",
            "producer_namespace",
            "release_id",
            name="uq_release_campaign_owner",
        ),
    )
    op.create_index("ix_release_campaigns_user_id", "release_campaigns", ["user_id"])
    op.create_index(
        "ix_release_campaigns_creator_profile_id", "release_campaigns", ["creator_profile_id"]
    )

    op.create_table(
        "campaign_slots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "campaign_id",
            sa.Integer(),
            sa.ForeignKey("release_campaigns.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("creator_profile_id", sa.String(80), nullable=False),
        sa.Column("asset_id", sa.String(120), nullable=False),
        sa.Column("platform", sa.String(20), nullable=False),
        sa.Column("target_account_ref", sa.String(255), nullable=False),
        sa.Column("checksum_sha256", sa.String(64), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "user_id",
            "creator_profile_id",
            "platform",
            "target_account_ref",
            "scheduled_at",
            name="uq_campaign_destination_slot",
        ),
        sa.UniqueConstraint(
            "user_id",
            "creator_profile_id",
            "platform",
            "target_account_ref",
            "checksum_sha256",
            name="uq_campaign_destination_media",
        ),
    )
    op.create_index("ix_campaign_slots_campaign_id", "campaign_slots", ["campaign_id"])


def downgrade() -> None:
    op.drop_table("campaign_slots")
    op.drop_table("release_campaigns")
