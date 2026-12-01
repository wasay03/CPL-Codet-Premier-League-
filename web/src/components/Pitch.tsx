import type { Player, Position, Team } from "../api/types";
import { autoLineup, positionOf } from "../lib/positions";
import { pkr } from "../lib/money";
import { Avatar, PositionBadge } from "./ui";

// Pitch rows from the attacking end down: forwards, midfielders, defenders, keeper (as % of height).
const ROW_Y: Record<string, number> = { fwd: 18, mid: 44, def: 68, gk: 88 };

function firstName(name: string) {
  return name.split(/\s+/)[0];
}

/** A 5-a-side half-pitch with the automatic line-up, and the substitutes underneath. */
export function Pitch({ team, positions }: { team: Team; positions: Position[] }) {
  const { starters, bench } = autoLineup(team.squad, positions);
  const rows: Record<string, Player[]> = {};
  for (const p of starters) (rows[positionOf(positions, p.position_id)?.key ?? "mid"] ??= []).push(p);

  return (
    <div>
      <div
        className="relative aspect-[4/5] w-full overflow-hidden rounded-2xl bg-gradient-to-b from-emerald-600 to-emerald-700 ring-1 ring-inset ring-black/10 dark:from-emerald-800 dark:to-emerald-900"
        aria-label={`${team.name} line-up`}
      >
        {/* Mown stripes and markings */}
        <div className="absolute inset-0 opacity-20 [background-image:repeating-linear-gradient(0deg,transparent_0,transparent_10%,rgba(255,255,255,.35)_10%,rgba(255,255,255,.35)_20%)]" />
        <svg viewBox="0 0 100 125" className="absolute inset-0 h-full w-full" preserveAspectRatio="none" aria-hidden>
          <g fill="none" stroke="rgba(255,255,255,.55)" strokeWidth="0.6">
            <rect x="4" y="4" width="92" height="117" rx="1" />
            <line x1="4" y1="4" x2="96" y2="4" />
            <path d="M 34 4 A 16 16 0 0 0 66 4" />
            <rect x="26" y="97" width="48" height="24" />
            <rect x="40" y="117" width="20" height="4" />
            <circle cx="50" cy="104" r="0.9" fill="rgba(255,255,255,.7)" />
          </g>
        </svg>
        {Object.entries(rows).map(([key, players]) =>
          players.map((p, i) => {
            const x = ((i + 1) / (players.length + 1)) * 100;
            const pos = positionOf(positions, p.position_id);
            return (
              <div
                key={p.id}
                className="absolute flex w-20 -translate-x-1/2 -translate-y-1/2 flex-col items-center text-center"
                style={{ left: `${x}%`, top: `${ROW_Y[key] ?? 44}%` }}
              >
                <span className="rounded-full p-[2px] shadow-lg" style={{ background: team.color }}>
                  <Avatar name={p.name} imageId={p.photo_image_id} size={40} className="ring-2 ring-white/90" />
                </span>
                <span className="mt-1 max-w-full truncate rounded-md bg-black/45 px-1.5 py-0.5 text-[11px] font-semibold text-white backdrop-blur-sm">
                  {firstName(p.name)}
                </span>
                <PositionBadge position={pos} className="mt-0.5 !px-1 !py-0 !text-[9px]" />
              </div>
            );
          }),
        )}
        {starters.length === 0 && (
          <div className="absolute inset-0 flex items-center justify-center text-sm font-semibold text-white/80">No players yet</div>
        )}
      </div>
      <div className="mt-3">
        <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-[.12em] text-muted">Substitutes</div>
        {bench.length === 0 ? (
          <div className="text-xs text-faint">—</div>
        ) : (
          <ul className="space-y-1">
            {bench.map((p) => (
              <li key={p.id} className="flex items-center gap-2 text-sm">
                <PositionBadge position={positionOf(positions, p.position_id)} />
                <span className="flex-1 truncate font-medium">{p.name}</span>
                <span className="text-xs tabular-nums text-muted">{pkr(p.sold_price)}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
