"""Seed data for each league: categories, positions, teams, users, settings and auction state.

- Cricket (Codet Premier League): 5 tiers, squads of 7-9, Rs 200M purse and the 41-player pool.
- Football (Codet Football League, 5-a-side): squads of exactly 8, at least one goalkeeper and one
  defender, Rs 150M purse and no players: the pool comes from the public registration form.
  SEED_DEMO_PLAYERS=true (local development, tests) adds 30 made-up players.

Called from the Alembic migration (sync connection, per league schema) and from tests.
"""

from dataclasses import dataclass

from sqlalchemy import insert
from sqlalchemy.engine import Connection

from .config import Settings, get_settings
from .models import AuctionSettings, AuctionState, Player, Position, Team, Tier, User
from .passwords import hash_password

# Money is stored as whole units of Rs 100,000 (one lakh); the UI shows it in millions,
# so 10 units = Rs 1M.

# IPL-style bid steps that grow with the price: +0.5M under 10M, +1M to 20M, +2M to 50M, +2.5M above.
DEFAULT_SLABS = [
    {"from": 0, "step": 5},
    {"from": 100, "step": 10},
    {"from": 200, "step": 20},
    {"from": 500, "step": 25},
]

TEAMS = [
    ("Team One", "T1", "#e11d48"),
    ("Team Two", "T2", "#2563eb"),
    ("Team Three", "T3", "#16a34a"),
]

# ------------------------------------------------------------------ cricket

CRICKET_TIERS = [
    # key, name, rank, max_per_team, base_price, bid_step (fallback when slabs are off), colour
    # Base prices: Rs 20M, 10M, 5M, 2.5M, 1M.
    ("platinum", "Platinum", 1, 2, 200, 20, "indigo"),
    ("diamond", "Diamond", 2, 2, 100, 10, "sky"),
    ("gold", "Gold", 3, 2, 50, 5, "amber"),
    ("silver", "Silver", 4, 2, 25, 5, "zinc"),
    ("emerging", "Emerging", 5, 1, 10, 2, "emerald"),
]

CRICKET_PLAYERS: dict[str, list[str]] = {
    "platinum": ["Rahim Khan", "Baqal", "Ahmed Raza", "Sanaullah", "Farzeen", "Hazim"],
    "diamond": ["Murtaza", "Muaz", "Yasir Jalal", "Areeb", "Rafey", "Wasay", "Zain"],
    "gold": [
        "Sarim", "Aashiq", "Mubashir Rao", "Zahid", "Hashmani (?)",
        "Yasir Raza", "Danial", "Danish", "Shahzaib",
    ],
    "silver": [
        "Ruh (?)", "Ayubi", "Abd (?)", "Aham Ali (?)", "Hassan",
        "Mudassir Rizwan", "Ammar", "Kaleem", "Anwar", "Kashif",
    ],
    "emerging": [
        "Nazeer", "Shaheer", "Hussam", "Jahanzaib", "Ali",
        "Bilal", "Sharjeel", "Wajahat", "Mudassir Naeem",
    ],
}

# ------------------------------------------------------------------ football

FOOTBALL_SQUAD = 8  # 5-a-side: 5 on the pitch and 3 substitutes

FOOTBALL_TIERS = [
    # Quotas add up to 11, more than the 8-player squad, so a team that misses out in one
    # category can still fill its squad from the others.
    ("platinum", "Platinum", 1, 1, 200, 20, "indigo"),
    ("diamond", "Diamond", 2, 2, 100, 10, "sky"),
    ("gold", "Gold", 3, 3, 50, 5, "amber"),
    ("silver", "Silver", 4, 3, 25, 5, "zinc"),
    ("emerging", "Emerging", 5, 2, 10, 2, "emerald"),
]

POSITIONS = [
    # key, name, short, sort, min_per_team, max_per_team
    ("gk", "Goalkeeper", "GK", 1, 1, 1),
    ("def", "Defender", "DEF", 2, 1, FOOTBALL_SQUAD),
    ("mid", "Midfielder", "MID", 3, 0, FOOTBALL_SQUAD),
    ("fwd", "Forward", "FWD", 4, 0, FOOTBALL_SQUAD),
]

# Made-up demo pool: category -> [(name, position)]. 30 players: 4 GK, 8 DEF, 9 MID, 9 FWD.
DEMO_PLAYERS: dict[str, list[tuple[str, str]]] = {
    "platinum": [("Ayaan Malik", "fwd"), ("Bilal Qureshi", "mid"), ("Faraz Siddiqui", "def"), ("Hamza Tariq", "fwd")],
    "diamond": [
        ("Daniyal Shah", "gk"), ("Ibrahim Khan", "mid"), ("Junaid Iqbal", "def"),
        ("Kamran Aziz", "fwd"), ("Moiz Ahmed", "mid"), ("Nabeel Raza", "def"),
    ],
    "gold": [
        ("Omer Farooq", "gk"), ("Rayyan Ali", "fwd"), ("Saad Hussain", "mid"), ("Talha Javed", "def"),
        ("Usman Butt", "mid"), ("Waleed Akram", "fwd"), ("Yahya Saleem", "def"),
    ],
    "silver": [
        ("Zaid Anwar", "gk"), ("Arham Nadeem", "mid"), ("Basit Mirza", "fwd"), ("Fahad Riaz", "def"),
        ("Haris Latif", "mid"), ("Imran Sheikh", "fwd"), ("Mustafa Gill", "def"),
    ],
    "emerging": [
        ("Noman Yousuf", "gk"), ("Owais Rafiq", "mid"), ("Qasim Rehman", "fwd"),
        ("Rehan Zafar", "def"), ("Sufyan Haider", "mid"), ("Taimur Baig", "fwd"),
    ],
}


@dataclass(frozen=True)
class LeagueDefaults:
    tiers: list[tuple]
    purse: int
    min_squad: int
    max_squad: int


DEFAULTS = {
    "cricket": LeagueDefaults(CRICKET_TIERS, purse=2000, min_squad=7, max_squad=9),  # Rs 200M
    "football": LeagueDefaults(FOOTBALL_TIERS, purse=1500, min_squad=FOOTBALL_SQUAD, max_squad=FOOTBALL_SQUAD),  # Rs 150M
}


def _passwords(s: Settings, league: str) -> dict[str, str]:
    """Seed passwords. Football can have its own (FOOTBALL_ADMIN_PASSWORD, ...); otherwise it reuses
    the cricket variables."""
    base = {
        "admin": s.admin_password, "owner1": s.owner1_password, "owner2": s.owner2_password,
        "owner3": s.owner3_password, "viewer": s.viewer_password,
    }
    if league != "football":
        return base
    return {k: getattr(s, f"football_{k}_password") or v for k, v in base.items()}


def seed(conn: Connection, league: str = "cricket", demo_players: bool | None = None) -> None:
    """Seed an empty schema for `league`. The connection must already target that schema."""
    s = get_settings()
    d = DEFAULTS[league]
    if demo_players is None:
        demo_players = s.seed_demo_players

    tier_ids: dict[str, int] = {}
    for key, name, rank, max_per_team, base, step, color in d.tiers:
        tier_ids[key] = conn.execute(
            insert(Tier)
            .values(key=key, name=name, rank=rank, max_per_team=max_per_team, base_price=base, bid_step=step,
                    color=color)
            .returning(Tier.id)
        ).scalar_one()

    position_ids: dict[str, int] = {}
    if league == "football":
        for key, name, short, sort, lo, hi in POSITIONS:
            position_ids[key] = conn.execute(
                insert(Position)
                .values(key=key, name=name, short=short, sort=sort, min_per_team=lo, max_per_team=hi)
                .returning(Position.id)
            ).scalar_one()

    team_ids = [
        conn.execute(
            insert(Team).values(name=name, short_code=code, color=color, purse_remaining=d.purse).returning(Team.id)
        ).scalar_one()
        for name, code, color in TEAMS
    ]

    pw = _passwords(s, league)
    users = [
        ("admin", "Auctioneer", "admin", None),
        ("owner1", "Owner 1", "owner", team_ids[0]),
        ("owner2", "Owner 2", "owner", team_ids[1]),
        ("owner3", "Owner 3", "owner", team_ids[2]),
        ("viewer", "Viewer", "viewer", None),
    ]
    for username, display, role, team_id in users:
        conn.execute(
            insert(User).values(
                username=username,
                display_name=display,
                role=role,
                team_id=team_id,
                password_hash=hash_password(pw[username]),
                # The viewer login is shared, so it is never forced to change its password.
                must_change_password=s.require_password_change and role != "viewer",
            )
        )

    conn.execute(
        insert(AuctionSettings).values(
            id=1,
            purse=d.purse,
            min_squad=d.min_squad,
            max_squad=d.max_squad,
            opening_timer_s=30,
            reset_timer_s=15,
            slabs_enabled=True,
            slabs=DEFAULT_SLABS,
            accelerated_enabled=True,
            locked=False,
            registration_open=False,
        )
    )
    conn.execute(insert(AuctionState).values(id=1, status="not_started", version=0))

    if league == "cricket":
        for key, names in CRICKET_PLAYERS.items():
            for pos, name in enumerate(names):
                conn.execute(insert(Player).values(
                    name=name, original_tier_id=tier_ids[key], current_tier_id=tier_ids[key],
                    status="queued", queue_pos=pos, drop_count=0,
                ))
    elif demo_players:
        for key, players in DEMO_PLAYERS.items():
            for pos, (name, position) in enumerate(players):
                conn.execute(insert(Player).values(
                    name=name, original_tier_id=tier_ids[key], current_tier_id=tier_ids[key],
                    position_id=position_ids[position], status="queued", queue_pos=pos, drop_count=0,
                ))
