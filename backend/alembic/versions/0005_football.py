"""football edition: positions, public registrations, category colours, then the seed

Adds the `positions` and `registrations` tables, gives players a position (dropping the
cricket role and batting/bowling style), gives categories a badge colour, adds the
`registration_open` switch, and seeds a fresh database. A football database always starts
empty (it never shares a database with the cricket app), so the seed runs unconditionally.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-01
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.seed import seed

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DATA_TABLES = ("bids", "nominations", "audit_log", "registrations")
SEEDED_TABLES = ("lots", "players", "users", "auction_state", "settings", "teams", "tiers", "positions", "images")


def upgrade() -> None:
    op.create_table(
        "positions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(length=8), nullable=False, unique=True),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("short", sa.String(length=4), nullable=False),
        sa.Column("sort", sa.Integer(), nullable=False),
        sa.Column("min_per_team", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_per_team", sa.Integer(), nullable=False, server_default="8"),
    )
    op.add_column("tiers", sa.Column("color", sa.String(length=16), nullable=False, server_default="zinc"))
    op.add_column("settings", sa.Column("registration_open", sa.Boolean(), nullable=False, server_default=sa.false()))

    # The football database starts empty; clear any cricket players before players need a position.
    op.execute("UPDATE auction_state SET current_lot_id = NULL")
    for table in ("bids", "nominations", "lots", "players"):
        op.execute(f"DELETE FROM {table}")
    for col in ("role", "batting_style", "bowling_style"):
        op.drop_column("players", col)
    op.add_column("players", sa.Column("position_id", sa.Integer(), sa.ForeignKey("positions.id"), nullable=False))

    op.create_table(
        "registrations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False, unique=True),
        sa.Column("position_id", sa.Integer(), sa.ForeignKey("positions.id"), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("reject_reason", sa.String(length=200), nullable=True),
        sa.Column("player_id", sa.Integer(), sa.ForeignKey("players.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_registrations_status", "registrations", ["status"])

    bind = op.get_bind()
    # Only seed an empty database (a cricket database migrated by mistake keeps its users).
    if not bind.execute(sa.text("SELECT 1 FROM users LIMIT 1")).first():
        seed(bind)


def downgrade() -> None:
    for table in DATA_TABLES:
        op.execute(f"DELETE FROM {table}")
    op.execute("UPDATE auction_state SET current_lot_id = NULL")
    for table in SEEDED_TABLES:
        op.execute(f"DELETE FROM {table}")
    op.drop_index("ix_registrations_status", table_name="registrations")
    op.drop_table("registrations")
    op.drop_column("players", "position_id")
    op.add_column("players", sa.Column("role", sa.String(length=32), nullable=True))
    op.add_column("players", sa.Column("batting_style", sa.String(length=64), nullable=True))
    op.add_column("players", sa.Column("bowling_style", sa.String(length=64), nullable=True))
    op.drop_column("settings", "registration_open")
    op.drop_column("tiers", "color")
    op.drop_table("positions")
