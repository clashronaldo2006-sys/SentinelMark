"""remove unique constraint on faiss_id

Revision ID: f56a36c6d9fd
Revises: cc8af26a6d12
Create Date: 2026-04-19 15:03:31.223169
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa



# revision identifiers, used by Alembic.
revision = 'f56a36c6d9fd'
down_revision = 'cc8af26a6d12'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    DO $$
    BEGIN
        IF EXISTS (
            SELECT 1 FROM pg_indexes 
            WHERE indexname = 'ix_asset_frames_faiss_id'
        ) THEN
            DROP INDEX ix_asset_frames_faiss_id;
        END IF;
    END$$;
    """)

def downgrade() -> None:
    op.create_unique_constraint('ix_asset_frames_faiss_id', 'asset_frames', ['faiss_id'])
