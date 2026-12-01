import type { Position, Snapshot, Team } from "../api/types";
import { pkr } from "./money";

/** "a goalkeeper and a defender" from the positions a team still needs. */
export function needsText(team: Team, positions: Position[]): string {
  const names = positions.filter((p) => team.needs[p.key]).map((p) => `a ${p.name.toLowerCase()}`);
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0] ?? "";
}

/** Server rule, mirrored: would buying a player in `positionId` leave too few places for the positions still owed? */
export function positionBlock(team: Team, positionId: number | null, snap: Snapshot): "full" | "needed" | null {
  const pos = snap.positions.find((p) => p.id === positionId);
  const held = (id: number) => team.position_counts[String(id)] ?? 0;
  if (pos && held(pos.id) >= pos.max_per_team) return "full";
  const unmetAfter = snap.positions.reduce((sum, p) => sum + Math.max(0, p.min_per_team - held(p.id) - (p.id === positionId ? 1 : 0)), 0);
  const freeAfter = snap.settings.max_squad - (team.squad_size + 1);
  return unmetAfter > freeAfter ? "needed" : null;
}

/** Plain-words reason an owner can't bid right now, or null when the bid button should be live. */
export function bidBlockReason(snap: Snapshot, team: Team | undefined, msLeft: number): string | null {
  const lot = snap.lot;
  if (!team) return "Your account isn't linked to a team";
  if (snap.status === "paused") return "Auction paused";
  if (snap.status === "not_started") return "The auction hasn't started";
  if (snap.status === "finished") return "The auction is over";
  if (!lot) return "Waiting for the next player";
  if (msLeft <= 0) return "Time's up";
  if (lot.high_team_id === team.id) return "You hold the high bid";
  if (team.squad_size >= snap.settings.max_squad) return `Squad full (${team.squad_size}/${snap.settings.max_squad})`;
  const tier = snap.tiers.find((t) => t.id === lot.tier_id);
  // Category quotas only apply in the main round.
  if (lot.round === "main" && tier && (team.tier_counts[String(tier.id)] ?? 0) >= tier.max_per_team) return `${tier.name} slots full`;
  const block = positionBlock(team, lot.player.position_id, snap);
  if (block === "full") {
    const pos = snap.positions.find((p) => p.id === lot.player.position_id);
    return `${pos?.name ?? "Position"} places full`;
  }
  if (block === "needed") return `Keep your last places for ${needsText(team, snap.positions)}`;
  if (lot.next_bid > team.max_bid) return `Over your max bid of ${pkr(team.max_bid)}`;
  return null;
}

export const REJECTION_TEXT: Record<string, string> = {
  LOT_CLOSED: "Too late — the lot closed",
  PAUSED: "The auction is paused",
  STALE_AMOUNT: "Someone bid first — try the new amount",
  OWN_HIGH_BID: "You already hold the high bid",
  TIER_FULL: "Your slots in this category are full",
  SQUAD_FULL: "Your squad is full",
  OVER_MAX_BID: "That's over your max bid",
  POSITION_FULL: "You already have the most you can take in this position",
  POSITION_NEEDED: "Keep your last places for the positions you still need",
  RATE_LIMITED: "Slow down — too many bids",
  NOT_OWNER: "Only team owners can bid",
  BAD_REQUEST: "Bad bid request",
};
