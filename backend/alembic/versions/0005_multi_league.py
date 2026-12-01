"""multi-league: positions, public registrations, category colours; seed an empty league

Additive only, so it is safe on the live cricket schema (`public`) and the cricket code deployed
before this change keeps working after it:

- new tables `positions` and `registrations`
- new nullable `players.position_id`, `tiers.color` (default "zinc"), `settings.registration_open`
- colours for the five standard category keys
- row-level security on the new tables; on the football schema, RLS on every table and no access
  for Supabase's `anon` / `authenticated` roles (skipped where those roles don't exist)
- seeds the league's defaults when its schema has no users yet (a fresh football schema, or a
  fresh local cricket database)

Run once per league: `alembic -x league=cricket upgrade head`, `alembic -x league=football upgrade head`.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-01
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.leagues import migration_league
from app.seed import seed

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLORS = {"platinum": "indigo", "diamond": "sky", "gold": "amber", "silver": "zinc", "emerging": "emerald"}
NEW_TABLES = ("positions", "registrations")
ALL_TABLES = (
    "images", "settings", "tiers", "auction_state", "teams", "players", "users", "audit_log", "lots",
    "nominations", "bids", "positions", "registrations", "alembic_version",
)


def _lock_down(schema: str, tables: Sequence[str], whole_schema: bool) -> None:
    """Keep Supabase's Data API (roles anon / authenticated) away from these tables.

    The app connects as the tables' owner, so neither RLS nor these revokes affect it. On `public`
    only the new tables are touched; a league schema of its own is closed off entirely.
    """
    for t in tables:
        op.execute(f'ALTER TABLE "{schema}"."{t}" ENABLE ROW LEVEL SECURITY')
    revokes = [f'REVOKE ALL ON "{schema}"."{t}" FROM anon, authenticated' for t in tables]
    if whole_schema:
        revokes.append(f'REVOKE ALL ON SCHEMA "{schema}" FROM anon, authenticated')
    body = "\n".join(f"    EXECUTE '{r.replace(chr(39), chr(39) * 2)}';" for r in revokes)
    op.execute(
        "DO $$\nBEGIN\n  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN\n"
        + body + "\n  END IF;\nEND $$;"
    )


def upgrade() -> None:
    league = migration_league()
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
    for key, color in COLORS.items():
        op.execute(sa.text("UPDATE tiers SET color = :c WHERE key = :k").bindparams(c=color, k=key))
    op.add_column("settings", sa.Column("registration_open", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("players", sa.Column("position_id", sa.Integer(), sa.ForeignKey("positions.id"), nullable=True))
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

    own_schema = league.schema != "public"
    _lock_down(league.schema, ALL_TABLES if own_schema else NEW_TABLES, whole_schema=own_schema)

    bind = op.get_bind()
    if not bind.execute(sa.text("SELECT 1 FROM users LIMIT 1")).first():
        seed(bind, league.key)


def downgrade() -> None:
    league = migration_league()
    if league.schema != "public":
        # A league schema created by this chain: its data goes with it.
        for table in ("bids", "nominations", "audit_log", "registrations"):
            op.execute(f"DELETE FROM {table}")
        op.execute("UPDATE auction_state SET current_lot_id = NULL")
        for table in ("lots", "players", "users", "auction_state", "settings", "teams", "tiers", "images"):
            op.execute(f"DELETE FROM {table}")
    op.drop_index("ix_registrations_status", table_name="registrations")
    op.drop_table("registrations")
    op.drop_column("players", "position_id")
    op.drop_column("settings", "registration_open")
    op.drop_column("tiers", "color")
    op.drop_table("positions")
