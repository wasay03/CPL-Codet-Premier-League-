import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import type { Snapshot } from "../api/types";
import { league } from "../lib/league";
import { useSession } from "../lib/session";
import { toast } from "../lib/toast";
import { useAuction } from "./auctionStore";
import { POLL_MS, refreshSnapshot, setPollQueryClient } from "./poll";
import { pkr } from "../lib/money";

type Msg = { type: string; version: number; data: any };

let activeSocket: WebSocket | null = null;

export function sendBid(lotId: number, amount: number): boolean {
  if (!activeSocket || activeSocket.readyState !== WebSocket.OPEN) return false;
  useAuction.getState().setPending(true);
  activeSocket.send(JSON.stringify({ type: "bid", data: { lot_id: lotId, amount } }));
  return true;
}

function teamName(snap: Snapshot | null, id: number | null | undefined) {
  return snap?.teams.find((t) => t.id === id)?.name ?? "a team";
}
function tierName(snap: Snapshot | null, id: number | null | undefined) {
  return snap?.tiers.find((t) => t.id === id)?.name ?? "";
}

/** One socket per signed-in browser tab. Reconnects with 1, 2, 4 … 10 s backoff; pings every 20 s. */
export function useAuctionSocket() {
  const token = useSession((s) => s.token);
  const mustChange = useSession((s) => s.me?.must_change_password);
  const logout = useSession((s) => s.logout);
  const qc = useQueryClient();
  const retry = useRef(0);

  useEffect(() => {
    if (!token || mustChange) return;
    let ws: WebSocket | null = null;
    let pingTimer: number | undefined;
    let retryTimer: number | undefined;
    let stopped = false;
    const store = useAuction.getState;

    const handle = (msg: Msg) => {
      const st = store();
      const snap = st.snap;
      switch (msg.type) {
        case "state":
          st.setSnapshot(msg.data as Snapshot);
          break;
        case "pong":
          st.syncClock(msg.data.server_now);
          break;
        case "lot_opened":
          st.syncClock(msg.data.server_now);
          st.pushFeed({ kind: "info", text: `${msg.data.player.name} is on the block at ${pkr(msg.data.opening_price)}` });
          break;
        case "bid_placed":
          st.syncClock(msg.data.server_now);
          if (msg.data.user_id === useSession.getState().me?.id) st.setPending(false);
          st.pushFeed({ kind: "bid", text: `${teamName(snap, msg.data.team_id)} bid ${pkr(msg.data.amount)}`, teamId: msg.data.team_id });
          break;
        case "bid_rejected":
          st.reject(msg.data.reason);
          break;
        case "lot_closed": {
          const d = msg.data;
          const name = d.player?.name ?? "Player";
          if (d.result === "sold") {
            st.showOverlay({ result: "sold", playerName: name, teamId: d.team_id, price: d.price });
            st.pushFeed({ kind: "sold", text: `${name} SOLD to ${teamName(snap, d.team_id)} for ${pkr(d.price)}`, teamId: d.team_id });
          } else {
            st.showOverlay({ result: "unsold", playerName: name, droppedToTierId: d.dropped_to_tier_id, toPool: d.to_pool });
            st.pushFeed({
              kind: "unsold",
              text: d.to_pool ? `${name} unsold — to the pool` : `${name} unsold — drops to ${tierName(snap, d.dropped_to_tier_id)}`,
            });
          }
          qc.invalidateQueries({ queryKey: ["history"] });
          break;
        }
        case "tier_closed": {
          // No team could legally buy these players where they were (category, position or squad
          // full), so they skipped the block: down to a category with a buyer, or to the pool.
          const d = msg.data as { tier_ids: number[]; moves: { player_name: string; to_tier_id: number | null }[] };
          const byTarget = new Map<number | null, string[]>();
          for (const m of d.moves) byTarget.set(m.to_tier_id, [...(byTarget.get(m.to_tier_id) ?? []), m.player_name]);
          for (const [to, names] of byTarget) {
            const where = to == null ? "go to the unsold pool" : `drop to ${tierName(snap, to)}`;
            st.pushFeed({ kind: "unsold", text: `No team can take ${names.join(", ")} here — ${names.length === 1 ? "they" : "they all"} ${where}` });
          }
          toast.info(`${d.moves.length} player${d.moves.length === 1 ? "" : "s"} no team can buy skipped the block`);
          qc.invalidateQueries({ queryKey: ["players"] });
          break;
        }
        case "sale_undone":
          st.pushFeed({ kind: "undo", text: `Sale undone: ${msg.data.player_name} (${pkr(msg.data.price)}) back to the queue` });
          qc.invalidateQueries({ queryKey: ["history"] });
          break;
        case "auction_status":
          st.pushFeed({ kind: "info", text: `Auction ${String(msg.data.status).replace("_", " ")}` });
          break;
        case "settings_updated":
          qc.invalidateQueries();
          break;
      }
    };

    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/ws/${league().key}?token=${encodeURIComponent(token)}`);
      activeSocket = ws;
      ws.onopen = () => {
        retry.current = 0;
        store().setConnected(true);
        pingTimer = window.setInterval(() => ws?.readyState === WebSocket.OPEN && ws.send('{"type":"ping","data":{}}'), 20000);
        ws?.send('{"type":"ping","data":{}}');
      };
      ws.onmessage = (ev) => {
        try {
          handle(JSON.parse(ev.data));
        } catch (e) {
          console.error("bad message", e);
        }
      };
      ws.onclose = (ev) => {
        window.clearInterval(pingTimer);
        store().setConnected(false);
        store().setPending(false);
        if (activeSocket === ws) activeSocket = null;
        if (stopped) return;
        if (ev.code === 4401) {
          logout();
          return;
        }
        // 4429: the server refused us for too many connections or messages, so back off longer.
        // Polling keeps the room updating in the meantime.
        const delay = Math.max(ev.code === 4429 ? 5000 : 0, Math.min(10000, 1000 * 2 ** retry.current));
        retry.current += 1;
        retryTimer = window.setTimeout(connect, delay);
      };
    };

    connect();
    const onVisible = () => {
      if (document.visibilityState === "visible" && ws?.readyState === WebSocket.OPEN) ws.send('{"type":"sync","data":{}}');
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      stopped = true;
      document.removeEventListener("visibilitychange", onVisible);
      window.clearInterval(pingTimer);
      window.clearTimeout(retryTimer);
      ws?.close();
      store().reset();
    };
  }, [token, mustChange, logout, qc]);

  // Polling fallback: runs only while the socket is down (always, on hosts without WebSockets).
  useEffect(() => {
    if (!token || mustChange) return;
    setPollQueryClient(qc);
    const tick = () => {
      if (document.visibilityState === "visible") void refreshSnapshot();
    };
    tick(); // first paint shouldn't wait on a socket that may never connect
    const id = window.setInterval(tick, POLL_MS);
    return () => window.clearInterval(id);
  }, [token, mustChange, qc]);
}
