"""seed (moved): seeding now runs in 0005_multi_league, for whichever league is migrated

This revision seeded the cricket schema on databases created before the multi-league change
(the live `public` schema already ran it). The seed now writes columns that don't exist yet at
this revision (tiers.color, players.position_id, ...), so it no longer seeds anything here.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-18
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    for table in ("bids", "nominations", "audit_log"):
        op.execute(f"DELETE FROM {table}")
    op.execute("UPDATE auction_state SET current_lot_id = NULL")
    for table in ("lots", "players", "users", "auction_state", "settings", "teams", "tiers", "images"):
        op.execute(f"DELETE FROM {table}")
