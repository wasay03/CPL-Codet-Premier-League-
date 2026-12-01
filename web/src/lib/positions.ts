import type { Player, Position, Snapshot, Team } from "../api/types";
import { positionBlock } from "./rules";

export const positionOf = (positions: Position[], id: number | null | undefined) => positions.find((p) => p.id === id);

/** Could `team` take this player outside the main round (accelerated round or squad fill)?
 * Category quotas don't apply there; the squad cap and position rules do. */
export function canTakeOutsideMain(team: Team, player: Player, snap: Snapshot): boolean {
  if (team.squad_size >= snap.settings.max_squad) return false;
  return positionBlock(team, player.position_id, snap) === null;
}

/** Automatic 5-a-side line-up: the keeper, the priciest defender, then the 3 priciest of the rest.
 * Everyone else is on the bench. */
export function autoLineup(squad: Player[], positions: Position[]): { starters: Player[]; bench: Player[] } {
  const key = (p: Player) => positionOf(positions, p.position_id)?.key;
  const byPrice = [...squad].sort((a, b) => (b.sold_price ?? 0) - (a.sold_price ?? 0));
  const starters: Player[] = [];
  const take = (p: Player | undefined) => p && !starters.includes(p) && starters.push(p);
  take(byPrice.find((p) => key(p) === "gk"));
  take(byPrice.find((p) => key(p) === "def"));
  for (const p of byPrice) {
    if (starters.length >= 5) break;
    if (key(p) !== "gk") take(p);
  }
  return { starters, bench: byPrice.filter((p) => !starters.includes(p)) };
}
