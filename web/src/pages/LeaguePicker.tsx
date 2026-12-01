import clsx from "clsx";
import { ArrowRight, UserPlus } from "lucide-react";
import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { ThemeToggle } from "../components/Layout";
import { LEAGUES, type LeagueInfo, type LeagueKey } from "../lib/league";

interface LeagueStatus {
  key: LeagueKey;
  status: "not_started" | "running" | "paused" | "accelerated" | "finished" | "unavailable";
  registration_open: boolean;
}

const STATUS: Record<LeagueStatus["status"], { label: string; live?: boolean }> = {
  not_started: { label: "Auction not started" },
  running: { label: "Auction live", live: true },
  paused: { label: "Auction paused" },
  accelerated: { label: "Accelerated round", live: true },
  finished: { label: "Auction complete" },
  unavailable: { label: "Coming soon" },
};

// Each league's card stage: cricket in the CPL purple, football on pitch green.
const STAGE: Record<LeagueKey, string> = {
  cricket: "from-[#2a0f6b] via-[#3b1499] to-[#160838]",
  football: "from-[#064e3b] via-[#047857] to-[#022c22]",
};

/** `/`: choose a league. Each league's app lives under its own prefix (/cricket, /football). */
export function LeaguePickerPage() {
  const { data } = useQuery({
    queryKey: ["leagues"],
    queryFn: async () => {
      const res = await fetch("/api/leagues");
      if (!res.ok) throw new Error("Couldn't load leagues");
      return (await res.json()) as LeagueStatus[];
    },
    refetchInterval: 15_000,
  });
  const status = (key: LeagueKey) => data?.find((l) => l.key === key);

  return (
    <div className="relative min-h-screen bg-canvas bg-[radial-gradient(1100px_420px_at_50%_-120px,rgb(var(--brand)/.12),transparent)] px-4 py-10 sm:py-16">
      <ThemeToggle className="absolute right-4 top-4" />
      <div className="mx-auto max-w-5xl">
        <header className="mb-10 text-center">
          <p className="text-xs font-bold uppercase tracking-[.3em] text-brand-ink">Codet</p>
          <h1 className="mt-2 text-4xl font-extrabold tracking-tight sm:text-5xl">Player Auctions</h1>
          <p className="mt-2 text-muted">Pick a league to enter its auction room.</p>
        </header>
        <div className="grid gap-5 md:grid-cols-2">
          {(Object.values(LEAGUES) as LeagueInfo[]).map((lg) => (
            <LeagueCard key={lg.key} league={lg} status={status(lg.key)} />
          ))}
        </div>
      </div>
    </div>
  );
}

function LeagueCard({ league, status }: { league: LeagueInfo; status?: LeagueStatus }) {
  const s = STATUS[status?.status ?? "unavailable"];
  const ready = status && status.status !== "unavailable";
  return (
    <div className="group relative overflow-hidden rounded-3xl border border-line bg-surface shadow-card transition-all hover:-translate-y-1 hover:shadow-pop">
      <a href={`/${league.key}/room`} className="block" aria-label={`Enter the ${league.name}`}>
        <div className={clsx("relative flex h-64 items-center justify-center overflow-hidden bg-gradient-to-br", STAGE[league.key])}>
          <div className="absolute inset-0 opacity-[.08] [background-image:linear-gradient(white_1px,transparent_1px),linear-gradient(90deg,white_1px,transparent_1px)] [background-size:40px_40px]" />
          <img
            src={league.logo}
            alt=""
            width={200}
            height={200}
            className="relative h-52 w-52 object-contain drop-shadow-[0_24px_40px_rgba(0,0,0,.45)] transition-transform duration-300 group-hover:scale-105"
          />
          {status && (
            <span className="absolute left-4 top-4 inline-flex items-center gap-1.5 rounded-full bg-black/35 px-3 py-1 text-xs font-bold text-white backdrop-blur">
              <span className={clsx("h-2 w-2 rounded-full", s.live ? "animate-pulse bg-emerald-400" : "bg-white/60")} />
              {s.label}
            </span>
          )}
        </div>
        <div className="p-6 pb-3">
          <div className="text-xs font-bold uppercase tracking-[.18em] text-muted">{league.tagline}</div>
          <h2 className="mt-1 text-2xl font-extrabold tracking-tight">{league.name}</h2>
          <span className="mt-4 inline-flex items-center gap-2 text-sm font-bold text-brand-ink">
            {ready ? "Enter the auction" : "Open"} <ArrowRight size={16} className="transition-transform group-hover:translate-x-1" />
          </span>
        </div>
      </a>
      <div className="px-6 pb-6">
        {status?.registration_open ? (
          <a
            href={`/${league.key}/register`}
            className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2 text-sm font-bold text-white shadow-sm hover:bg-emerald-700"
          >
            <UserPlus size={16} /> Register to play
          </a>
        ) : (
          <span className="block h-9" />
        )}
      </div>
    </div>
  );
}

/** Links from before leagues existed (/room, /login, /teams/2, ...) all belonged to cricket. */
export function LegacyRedirect() {
  useEffect(() => {
    const { pathname, search, hash } = window.location;
    window.location.replace(`/cricket${pathname}${search}${hash}`);
  }, []);
  return null;
}
