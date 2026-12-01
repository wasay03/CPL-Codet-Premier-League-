import { ArrowLeft } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Player, Snapshot, Team } from "../api/types";
import { Pitch } from "../components/Pitch";
import { TeamCard } from "../components/TeamCard";
import { Avatar, Card, Empty, Money, Page, PositionBadge, Segmented, Spinner, Stat, TeamLogo, TierBadge } from "../components/ui";
import { isFootball } from "../lib/league";
import { useSession } from "../lib/session";
import { useAuction } from "../realtime/auctionStore";
import { pkr } from "../lib/money";

type GroupBy = "position" | "category";

export function TeamsPage() {
  const snap = useAuction((s) => s.snap);
  const me = useSession((s) => s.me);
  const football = isFootball();
  const [groupBy, setGroupBy] = useState<GroupBy>(football ? "position" : "category");
  if (!snap) return <Loading />;
  return (
    <Page
      title="Teams"
      subtitle={football ? "Purses, squads, positions and category quotas at a glance." : "Purses, squads and category quotas at a glance."}
      actions={football && <Segmented value={groupBy} onChange={setGroupBy} options={[["position", "By position"], ["category", "By category"]]} />}
    >
      <div className="grid gap-4 md:grid-cols-3">
        {snap.teams.map((t) => (
          <div key={t.id} className="space-y-3">
            <TeamCard team={t} tiers={snap.tiers} positions={snap.positions} settings={snap.settings} mine={me?.team_id === t.id} />
            <SquadList snap={snap} team={t} groupBy={groupBy} />
          </div>
        ))}
      </div>
    </Page>
  );
}

export function TeamDetailPage() {
  const { id } = useParams();
  const snap = useAuction((s) => s.snap);
  const football = isFootball();
  const [groupBy, setGroupBy] = useState<GroupBy>(football ? "position" : "category");
  if (!snap) return <Loading />;
  const team = snap.teams.find((t) => t.id === Number(id));
  if (!team) return <Page title="Team"><Empty>Team not found.</Empty></Page>;
  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
      <Link to="/teams" className="mb-4 inline-flex items-center gap-1 text-sm text-muted hover:text-fg">
        <ArrowLeft size={14} /> All teams
      </Link>
      <Card className="relative mb-4 overflow-hidden p-6" style={{ backgroundImage: `linear-gradient(135deg, ${team.color}26, transparent 55%)` }}>
        <span className="absolute inset-x-0 top-0 h-1" style={{ background: team.color }} />
        <div className="flex items-center gap-4">
          <TeamLogo team={team} size={72} />
          <div>
            <h1 className="text-3xl font-extrabold tracking-tight">{team.name}</h1>
            <p className="text-sm text-muted">Owner: {team.owner?.display_name ?? "—"}</p>
          </div>
        </div>
        <div className="mt-6 grid grid-cols-2 gap-4 sm:grid-cols-4">
          <Stat label="Purse left" value={<Money value={team.purse_remaining} />} accent />
          <Stat label="Spent" value={<Money value={team.purse_spent} />} />
          <Stat label="Squad" value={`${team.squad_size}/${snap.settings.max_squad}`} />
          <Stat label="Max bid" value={<Money value={team.squad_size >= snap.settings.max_squad ? null : team.max_bid} />} />
        </div>
      </Card>
      {football ? (
        <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
          <Card className="p-4">
            <div className="mb-3 text-sm font-bold">Line-up</div>
            <Pitch team={team} positions={snap.positions} />
          </Card>
          <div className="space-y-3">
            <Segmented value={groupBy} onChange={setGroupBy} options={[["position", "By position"], ["category", "By category"]]} />
            <SquadList snap={snap} team={team} groupBy={groupBy} showSlots />
          </div>
        </div>
      ) : (
        <SquadList snap={snap} team={team} groupBy="category" showSlots />
      )}
    </div>
  );
}

function PlayerRow({ snap, p, groupBy }: { snap: Snapshot; p: Player; groupBy: GroupBy }) {
  return (
    <li className="flex items-center gap-2.5">
      <Avatar name={p.name} imageId={p.photo_image_id} size={26} />
      <span className="flex-1 truncate text-sm font-medium">{p.name}</span>
      {groupBy === "position" ? (
        <TierBadge tier={snap.tiers.find((t) => t.id === p.tier_id)} />
      ) : (
        <PositionBadge position={snap.positions.find((x) => x.id === p.position_id)} />
      )}
      <span className="font-display text-base font-bold tabular-nums text-brand-ink">{pkr(p.sold_price)}</span>
    </li>
  );
}

function SquadList({ snap, team, groupBy, showSlots }: { snap: Snapshot; team: Team; groupBy: GroupBy; showSlots?: boolean }) {
  const groups =
    groupBy === "position"
      ? snap.positions.map((pos) => {
          const players = team.squad.filter((p) => p.position_id === pos.id);
          const missing = team.needs[pos.key] ?? 0;
          return {
            key: pos.id,
            badge: <PositionBadge position={pos} full />,
            players,
            count: pos.min_per_team > 0 ? `${players.length} · need ${pos.min_per_team}` : `${players.length}`,
            warn: missing > 0,
          };
        })
      : snap.tiers.map((tier) => {
          const players = team.squad.filter((p) => p.tier_id === tier.id);
          const open = team.open_slots[String(tier.id)] ?? 0;
          return {
            key: tier.id,
            badge: <TierBadge tier={tier} />,
            players,
            count: `${players.length}/${tier.max_per_team}${showSlots && open > 0 ? ` · ${open} open` : ""}`,
            warn: false,
          };
        });
  return (
    <Card className="px-4 py-1.5">
      {groups.map((g) => (
        <div key={g.key} className="border-b border-line py-2.5 last:border-0">
          <div className="mb-1.5 flex items-center justify-between">
            {g.badge}
            <span className={g.warn ? "text-xs font-semibold text-amber-600 dark:text-amber-300" : "text-xs text-muted"}>{g.count}</span>
          </div>
          {g.players.length === 0 ? (
            <div className="text-xs text-faint">—</div>
          ) : (
            <ul className="space-y-1">
              {g.players.map((p) => <PlayerRow key={p.id} snap={snap} p={p} groupBy={groupBy} />)}
            </ul>
          )}
        </div>
      ))}
    </Card>
  );
}

export function Loading() {
  return (
    <div className="flex h-[50vh] items-center justify-center gap-3 text-muted">
      <Spinner /> Loading…
    </div>
  );
}
