/**
 * Which league this page is for. The first URL segment picks it (/cricket/room, /football/register);
 * the app is then served under that prefix (react-router basename), every API call goes to
 * /api/{league}, the socket to /ws/{league}, and the login is stored per league.
 * Pages outside a league (/, old links) show the league picker or redirect.
 */
export type LeagueKey = "cricket" | "football";
export type Sport = "cricket" | "football";

export interface LeagueInfo {
  key: LeagueKey;
  sport: Sport;
  name: string;
  short: string;
  tagline: string;
  logo: string;
  logoSmall: string;
}

export const LEAGUES: Record<LeagueKey, LeagueInfo> = {
  cricket: {
    key: "cricket",
    sport: "cricket",
    name: "Codet Premier League",
    short: "CPL",
    tagline: "Cricket · Player Auction",
    logo: "/logo.webp",
    logoSmall: "/logo-192.webp",
  },
  football: {
    key: "football",
    sport: "football",
    name: "Codet Football League",
    short: "CFL",
    tagline: "5-a-side Football · Player Auction",
    logo: "/football-logo.svg",
    logoSmall: "/football-logo.svg",
  },
};

function detect(): LeagueInfo | null {
  const first = window.location.pathname.split("/")[1];
  return first in LEAGUES ? LEAGUES[first as LeagueKey] : null;
}

/** The current league, or null on the picker page. Fixed for the life of the page. */
export const CURRENT: LeagueInfo | null = detect();

/** The current league (only call inside a league's app). */
export function league(): LeagueInfo {
  if (!CURRENT) throw new Error("Not inside a league");
  return CURRENT;
}

export const isFootball = () => CURRENT?.sport === "football";
