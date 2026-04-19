from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "20260419_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("external_ref", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_organizations_id", "organizations", ["id"], unique=False)
    op.create_index("ix_organizations_name", "organizations", ["name"], unique=True)
    op.create_index("ix_organizations_external_ref", "organizations", ["external_ref"], unique=True)

    op.create_table(
        "assets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id"), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("original_filename", sa.String(length=512), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("processing_task_id", sa.String(length=255), nullable=True),
        sa.Column("processing_error", sa.Text(), nullable=True),
        sa.Column("blockchain_payload_hash", sa.String(length=128), nullable=True),
        sa.Column("blockchain_tx_hash", sa.String(length=128), nullable=True),
        sa.Column("duration_sec", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_assets_id", "assets", ["id"], unique=False)
    op.create_index("ix_assets_organization_id", "assets", ["organization_id"], unique=False)
    op.create_index("ix_assets_name", "assets", ["name"], unique=False)
    op.create_index("ix_assets_status", "assets", ["status"], unique=False)
    op.create_index("ix_assets_processing_task_id", "assets", ["processing_task_id"], unique=False)
    op.create_index("ix_assets_blockchain_payload_hash", "assets", ["blockchain_payload_hash"], unique=False)
    op.create_index("ix_assets_blockchain_tx_hash", "assets", ["blockchain_tx_hash"], unique=False)

    op.create_table(
        "asset_frames",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("asset_id", sa.Integer(), sa.ForeignKey("assets.id"), nullable=False),
        sa.Column("timestamp", sa.Float(), nullable=False),
        sa.Column("phash", sa.String(length=64), nullable=False),
        sa.Column("faiss_id", sa.Integer(), nullable=True),
        sa.Column("frame_path", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_asset_frames_id", "asset_frames", ["id"], unique=False)
    op.create_index("ix_asset_frames_asset_id", "asset_frames", ["asset_id"], unique=False)
    op.create_index("ix_asset_frames_timestamp", "asset_frames", ["timestamp"], unique=False)
    op.create_index("ix_asset_frames_phash", "asset_frames", ["phash"], unique=False)
    op.create_index("ix_asset_frames_faiss_id", "asset_frames", ["faiss_id"], unique=True)

    op.create_unique_constraint("uq_asset_org_name", "assets", ["organization_id", "name"])


def downgrade() -> None:
    op.drop_constraint("uq_asset_org_name", "assets", type_="unique")
    op.drop_index("ix_asset_frames_faiss_id", table_name="asset_frames")
    op.drop_index("ix_asset_frames_phash", table_name="asset_frames")
    op.drop_index("ix_asset_frames_timestamp", table_name="asset_frames")
    op.drop_index("ix_asset_frames_asset_id", table_name="asset_frames")
    op.drop_index("ix_asset_frames_id", table_name="asset_frames")
    op.drop_table("asset_frames")

    op.drop_index("ix_assets_blockchain_tx_hash", table_name="assets")
    op.drop_index("ix_assets_blockchain_payload_hash", table_name="assets")
    op.drop_index("ix_assets_processing_task_id", table_name="assets")
    op.drop_index("ix_assets_status", table_name="assets")
    op.drop_index("ix_assets_name", table_name="assets")
    op.drop_index("ix_assets_organization_id", table_name="assets")
    op.drop_index("ix_assets_id", table_name="assets")
    op.drop_table("assets")

    op.drop_index("ix_organizations_external_ref", table_name="organizations")
    op.drop_index("ix_organizations_name", table_name="organizations")
    op.drop_index("ix_organizations_id", table_name="organizations")
    op.drop_table("organizations")
