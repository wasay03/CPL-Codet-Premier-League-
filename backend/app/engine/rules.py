"""Pure auction rule functions. No I/O — every function here is unit-tested directly."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True)
class TierRule:
    id: int
    rank: int
    max_per_team: int
    base_price: int
    bid_step: int
    name: str = ""


@dataclass(frozen=True)
class PositionRule:
    id: int
    min_per_team: int
    max_per_team: int
    name: str = ""


@dataclass(frozen=True)
class TeamPosition:
    id: int
    purse_remaining: int
    # tier_id -> players held in that tier
    tier_counts: Mapping[int, int] = field(default_factory=dict)
    # position_id -> players held in that position
    position_counts: Mapping[int, int] = field(default_factory=dict)

    @property
    def squad_size(self) -> int:
        return sum(self.tier_counts.values())


@dataclass(frozen=True)
class RuleConfig:
    min_squad: int
    max_squad: int
    slabs_enabled: bool = False
    slabs: Sequence[Mapping[str, int]] = ()


# Reason codes sent back to a bidder.
PAUSED = "PAUSED"
LOT_CLOSED = "LOT_CLOSED"
OWN_HIGH_BID = "OWN_HIGH_BID"
STALE_AMOUNT = "STALE_AMOUNT"
SQUAD_FULL = "SQUAD_FULL"
TIER_FULL = "TIER_FULL"
OVER_MAX_BID = "OVER_MAX_BID"
NOT_OWNER = "NOT_OWNER"
RATE_LIMITED = "RATE_LIMITED"
POSITION_FULL = "POSITION_FULL"
POSITION_NEEDED = "POSITION_NEEDED"

# Lots outside the main round (accelerated, allotment) ignore category quotas: those players all
# sit in the lowest category, so its quota would otherwise lock teams that need to fill their squad.
MAIN = "main"


def slab_step(price: int, slabs: Sequence[Mapping[str, int]], fallback: int) -> int:
    """Step from the slab the current price falls in: the slab with the largest `from` ≤ price."""
    best: Mapping[str, int] | None = None
    for slab in slabs:
        if slab.get("from", 0) <= price and (best is None or slab.get("from", 0) > best.get("from", 0)):
            best = slab
    if best is None or int(best.get("step", 0)) <= 0:
        return fallback
    return int(best["step"])


def bid_step(high_bid: int, tier_step: int, cfg: RuleConfig) -> int:
    if cfg.slabs_enabled and cfg.slabs:
        return slab_step(high_bid, cfg.slabs, tier_step)
    return tier_step


def next_bid(opening_price: int, high_bid: int | None, tier_step: int, cfg: RuleConfig) -> int:
    """The opening bid is the lot's opening price; each later bid adds the step."""
    if high_bid is None:
        return opening_price
    return high_bid + bid_step(high_bid, tier_step, cfg)


def open_slots(team: TeamPosition, tiers: Sequence[TierRule]) -> dict[int, int]:
    return {t.id: max(0, t.max_per_team - team.tier_counts.get(t.id, 0)) for t in tiers}


def cheapest_open_base(team: TeamPosition, tiers: Sequence[TierRule]) -> int:
    """Lowest base price among tiers where the team still has a slot (0 if none)."""
    slots = open_slots(team, tiers)
    prices = [t.base_price for t in tiers if slots[t.id] > 0]
    return min(prices) if prices else 0


def reserve(team: TeamPosition, tiers: Sequence[TierRule], cfg: RuleConfig) -> int:
    """Purse the team must keep to still reach the minimum squad after buying one more player."""
    still_needed = max(0, cfg.min_squad - (team.squad_size + 1))
    return still_needed * cheapest_open_base(team, tiers)


def max_bid(team: TeamPosition, tiers: Sequence[TierRule], cfg: RuleConfig) -> int:
    return max(0, team.purse_remaining - reserve(team, tiers, cfg))


def unmet_minimums(counts: Mapping[int, int], positions: Sequence[PositionRule]) -> int:
    """Squad places still owed to position minimums."""
    return sum(max(0, p.min_per_team - counts.get(p.id, 0)) for p in positions)


def position_block(
    team: TeamPosition, position_id: int | None, positions: Sequence[PositionRule], cfg: RuleConfig
) -> str | None:
    """POSITION_FULL at the position's cap; POSITION_NEEDED when buying this player would leave
    fewer free squad places than the positions the team still has to fill."""
    rule = next((p for p in positions if p.id == position_id), None)
    if rule is not None and team.position_counts.get(rule.id, 0) >= rule.max_per_team:
        return POSITION_FULL
    after = dict(team.position_counts)
    if position_id is not None:
        after[position_id] = after.get(position_id, 0) + 1
    free_after = cfg.max_squad - (team.squad_size + 1)
    if unmet_minimums(after, positions) > free_after:
        return POSITION_NEEDED
    return None


def bid_block_reason(
    team: TeamPosition,
    tier: TierRule,
    tiers: Sequence[TierRule],
    cfg: RuleConfig,
    amount: int,
    high_team_id: int | None,
    positions: Sequence[PositionRule] = (),
    position_id: int | None = None,
    round: str = MAIN,
) -> str | None:
    """Team-level checks for a bid of `amount` on a lot in `tier`. None means allowed.

    Order matches the engine: own high bid, squad cap, tier quota (main round only),
    position cap and needs, purse reserve.
    """
    if high_team_id == team.id:
        return OWN_HIGH_BID
    if reason := buy_block_reason(team, tier, cfg, positions, position_id, round):
        return reason
    if amount > max_bid(team, tiers, cfg):
        return OVER_MAX_BID
    return None


def buy_block_reason(
    team: TeamPosition,
    tier: TierRule,
    cfg: RuleConfig,
    positions: Sequence[PositionRule] = (),
    position_id: int | None = None,
    round: str = MAIN,
) -> str | None:
    """Every rule except price and the high bidder: could this team take this player at all?"""
    if team.squad_size >= cfg.max_squad:
        return SQUAD_FULL
    if round == MAIN and team.tier_counts.get(tier.id, 0) >= tier.max_per_team:
        return TIER_FULL
    return position_block(team, position_id, positions, cfg)


def can_buy(
    team: TeamPosition,
    tier: TierRule,
    cfg: RuleConfig,
    positions: Sequence[PositionRule] = (),
    position_id: int | None = None,
    round: str = MAIN,
) -> bool:
    return buy_block_reason(team, tier, cfg, positions, position_id, round) is None


def can_any_team_bid(
    teams: Sequence[TeamPosition], tier: TierRule, tiers: Sequence[TierRule], cfg: RuleConfig, amount: int
) -> bool:
    return any(bid_block_reason(t, tier, tiers, cfg, amount, None) is None for t in teams)


def drop_tier(current: TierRule, tiers: Sequence[TierRule]) -> TierRule | None:
    """The next tier down by rank, or None when the player was already in the lowest tier."""
    lower = sorted((t for t in tiers if t.rank > current.rank), key=lambda t: t.rank)
    return lower[0] if lower else None


def has_buyer(
    teams: Sequence[TeamPosition],
    tier: TierRule,
    cfg: RuleConfig,
    positions: Sequence[PositionRule] = (),
    position_id: int | None = None,
    round: str = MAIN,
) -> bool:
    """True while at least one team could still take a player of this position in this tier."""
    return any(can_buy(t, tier, cfg, positions, position_id, round) for t in teams)


def drop_target_for(
    current: TierRule,
    position_id: int | None,
    teams: Sequence[TeamPosition],
    tiers: Sequence[TierRule],
    cfg: RuleConfig,
    positions: Sequence[PositionRule] = (),
) -> tuple[TierRule | None, int]:
    """Where a queued player should wait: the first tier at or below the current one where some team
    could buy them. Returns (tier, tiers dropped). (current, 0) means the player stays put; a None tier
    means no tier has a buyer (the player goes to the unsold pool).
    """
    if not teams:
        return current, 0
    candidates = [current] + sorted((t for t in tiers if t.rank > current.rank), key=lambda t: t.rank)
    for steps, t in enumerate(candidates):
        if has_buyer(teams, t, cfg, positions, position_id):
            return t, steps
    return None, len(candidates) - 1


def current_category(queued_tier_ids: Iterable[int], tiers: Sequence[TierRule]) -> TierRule | None:
    """The category being auctioned: the highest-ranked tier that still has players waiting.

    The auction runs category by category, so Next, Random and hand-picks all draw from this tier
    only. Unsold players drop into a lower tier and wait their turn there.
    """
    waiting = set(queued_tier_ids)
    open_tiers = sorted((t for t in tiers if t.id in waiting), key=lambda t: t.rank)
    return open_tiers[0] if open_tiers else None
