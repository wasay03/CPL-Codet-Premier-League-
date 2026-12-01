import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowDown, ArrowUp, Lock, Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api/client";
import { usePlayers, useSettings } from "../api/hooks";
import type { Position, Settings, Tier, TierColor } from "../api/types";
import { Button, Card, Field, Input, Modal, Page, PositionBadge, SectionTitle, TIER_COLORS, TIER_DOT, TierBadge } from "../components/ui";
import { fromMillions, pkr, toMillions } from "../lib/money";
import { toast } from "../lib/toast";
import { useAuction } from "../realtime/auctionStore";
import { refreshSnapshot } from "../realtime/poll";
import { Loading } from "./Teams";

type Form = Omit<Settings, "locked" | "registration_open"> & { tiers: Tier[]; positions: Position[] };

let tempId = -1; // new categories get a negative id until they're saved

export function RulesPage() {
  const { data } = useSettings();
  const { data: players } = usePlayers();
  const teamCount = useAuction((s) => s.snap?.teams.length) ?? 3;
  const qc = useQueryClient();
  const [form, setForm] = useState<Form | null>(null);
  const [resetOpen, setResetOpen] = useState(false);
  useEffect(() => {
    if (data) setForm(structuredClone(data));
  }, [data]);
  if (!data || !form) return <Loading />;
  const locked = data.locked;

  const num = (k: keyof Form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: Number(e.target.value) });
  const tierNum = (i: number, k: keyof Tier) => (e: React.ChangeEvent<HTMLInputElement>) => setTier(i, k, k === "name" ? e.target.value : Number(e.target.value));
  const setTier = (i: number, k: keyof Tier, v: string | number) => {
    const tiers = [...form.tiers];
    tiers[i] = { ...tiers[i], [k]: v };
    setForm({ ...form, tiers });
  };
  const setPos = (i: number, k: keyof Position, v: string | number) =>
    setForm({ ...form, positions: form.positions.map((p, j) => (j === i ? { ...p, [k]: v } : p)) });
  const moveTier = (i: number, dir: -1 | 1) => {
    const j = i + dir;
    if (j < 0 || j >= form.tiers.length) return;
    const tiers = [...form.tiers];
    [tiers[i], tiers[j]] = [tiers[j], tiers[i]];
    setForm({ ...form, tiers });
  };
  const addTier = () => {
    const used = new Set(form.tiers.map((t) => t.color));
    const color = TIER_COLORS.find((c) => !used.has(c)) ?? "zinc";
    const last = form.tiers[form.tiers.length - 1];
    setForm({
      ...form,
      tiers: [...form.tiers, { id: tempId--, key: "", name: "New category", rank: form.tiers.length + 1, max_per_team: 1, base_price: last?.base_price ?? 10, bid_step: last?.bid_step ?? 2, color }],
    });
  };
  const playersIn = (tierId: number) => (players ?? []).filter((p) => p.tier_id === tierId || p.original_tier_id === tierId).length;
  const poolBy = (positionId: number) => (players ?? []).filter((p) => p.position_id === positionId).length;

  const setSlab = (i: number, k: "from" | "step", v: number) =>
    setForm({ ...form, slabs: form.slabs.map((x, j) => (j === i ? { ...x, [k]: v } : x)) });

  const maxSquadFromTiers = form.tiers.reduce((s, t) => s + t.max_per_team, 0);
  const minimums = form.positions.reduce((s, p) => s + p.min_per_team, 0);
  const warnings: string[] = [];
  if (maxSquadFromTiers < form.min_squad) warnings.push(`Category quotas add up to ${maxSquadFromTiers}, fewer than the minimum squad of ${form.min_squad}.`);
  if (minimums > form.max_squad) warnings.push(`Position minimums add up to ${minimums}, more than the maximum squad of ${form.max_squad}.`);
  for (const p of form.positions) {
    if (p.min_per_team > p.max_per_team) warnings.push(`${p.name}: the minimum is larger than the maximum.`);
    const need = p.min_per_team * teamCount;
    if (need > 0 && players && poolBy(p.id) < need) warnings.push(`Only ${poolBy(p.id)} ${p.name.toLowerCase()}(s) in the pool; the ${teamCount} teams need ${need}.`);
  }
  // Cheapest squad of the minimum size: fill the cheapest category slots first.
  const slotPrices = form.tiers.flatMap((t) => Array<number>(Math.max(0, t.max_per_team)).fill(t.base_price)).sort((x, y) => x - y);
  const fullAtBase = slotPrices.slice(0, form.min_squad).reduce((s, v) => s + v, 0);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      // New categories go up without an id; the list order is the auction order.
      await api.put("/settings", { ...form, tiers: form.tiers.map((t) => (t.id < 0 ? { ...t, id: undefined } : t)) });
      toast.ok("Rules saved");
      qc.invalidateQueries({ queryKey: ["settings"] });
    } catch (err) {
      toast.error(err);
    }
  };

  return (
    <Page
      title="Auction rules"
      actions={locked && <span className="inline-flex items-center gap-1.5 rounded-full bg-well px-3 py-1.5 text-sm text-fg-2"><Lock size={14} /> Locked — the auction has started</span>}
    >
      <form onSubmit={save} className="space-y-5">
        {warnings.length > 0 && !locked && (
          <div className="space-y-1 rounded-2xl border border-amber-500/30 bg-amber-500/10 p-4 text-sm text-amber-800 dark:text-amber-200">
            {warnings.map((w) => (
              <p key={w} className="flex items-start gap-2"><AlertTriangle size={15} className="mt-0.5 shrink-0" /> {w}</p>
            ))}
          </div>
        )}
        <fieldset disabled={locked} className="space-y-5">
          <Card className="p-5">
            <SectionTitle>Purse & squad</SectionTitle>
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Purse per team (Rs millions)"><MoneyInput units={form.purse} min={0.1} onUnits={(v) => setForm({ ...form, purse: v })} /></Field>
              <Field label="Minimum squad"><Input type="number" min={0} value={form.min_squad} onChange={num("min_squad")} /></Field>
              <Field label="Maximum squad" hint={`Category quotas add up to ${maxSquadFromTiers}`}><Input type="number" min={1} value={form.max_squad} onChange={num("max_squad")} /></Field>
            </div>
            <p className="mt-3 text-xs text-muted">
              The cheapest {form.min_squad}-player squad at base prices costs <b className="text-fg-2">{pkr(fullAtBase)}</b>, leaving <b className="text-fg-2">{pkr(form.purse - fullAtBase)}</b> for bidding wars.
            </p>
          </Card>

          <Card className="p-5">
            <SectionTitle right={!locked && <Button type="button" variant="outline" size="sm" onClick={addTier}><Plus size={14} /> Add category</Button>}>Categories</SectionTitle>
            <p className="-mt-2 mb-3 text-xs text-muted">
              The auction runs top to bottom, one category at a time. An unsold player drops to the next category down.
            </p>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[720px] text-sm">
                <thead>
                  <tr className="text-left text-[11px] font-semibold uppercase tracking-[.1em] text-muted">
                    <th className="pb-2 pr-2">Order</th>
                    <th className="pb-2 pr-2">Name</th>
                    <th className="pb-2 pr-2">Colour</th>
                    <th className="pb-2 pr-2">Max / team</th>
                    <th className="pb-2 pr-2">Base price · millions</th>
                    <th className="pb-2 pr-2">{form.slabs_enabled ? "Bid step · off (bands on)" : "Bid step · millions"}</th>
                    <th className="pb-2" />
                  </tr>
                </thead>
                <tbody>
                  {form.tiers.map((t, i) => {
                    const used = t.id > 0 ? playersIn(t.id) : 0;
                    return (
                      <tr key={t.id}>
                        <td className="py-1 pr-2">
                          <div className="flex items-center gap-1">
                            <span className="w-4 text-xs font-bold tabular-nums text-muted">{i + 1}</span>
                            <button type="button" onClick={() => moveTier(i, -1)} disabled={i === 0} className="rounded p-1 text-muted hover:bg-well disabled:opacity-30" title="Move up"><ArrowUp size={14} /></button>
                            <button type="button" onClick={() => moveTier(i, 1)} disabled={i === form.tiers.length - 1} className="rounded p-1 text-muted hover:bg-well disabled:opacity-30" title="Move down"><ArrowDown size={14} /></button>
                          </div>
                        </td>
                        <td className="py-1 pr-2"><Input value={t.name} onChange={tierNum(i, "name")} maxLength={32} /></td>
                        <td className="py-1 pr-2">
                          <div className="flex gap-1">
                            {TIER_COLORS.map((c) => (
                              <button
                                key={c}
                                type="button"
                                onClick={() => setTier(i, "color", c)}
                                className={`h-5 w-5 rounded-full ${TIER_DOT[c as TierColor]} ${t.color === c ? "ring-2 ring-fg ring-offset-2 ring-offset-surface" : "opacity-60 hover:opacity-100"}`}
                                title={c}
                                aria-label={c}
                              />
                            ))}
                          </div>
                        </td>
                        <td className="py-1 pr-2"><Input type="number" min={0} value={t.max_per_team} onChange={tierNum(i, "max_per_team")} /></td>
                        <td className="py-1 pr-2"><MoneyInput units={t.base_price} min={0.1} onUnits={(v) => setTier(i, "base_price", v)} /></td>
                        <td className="py-1 pr-2"><MoneyInput units={t.bid_step} min={0.1} onUnits={(v) => setTier(i, "bid_step", v)} disabled={form.slabs_enabled} /></td>
                        <td className="py-1">
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            disabled={used > 0 || form.tiers.length <= 1}
                            title={used > 0 ? `${used} player(s) in this category: move them first` : "Remove category"}
                            onClick={() => setForm({ ...form, tiers: form.tiers.filter((_, j) => j !== i) })}
                          >
                            <Trash2 size={15} />
                          </Button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="mt-3 flex flex-wrap gap-1.5">{form.tiers.map((t) => <TierBadge key={t.id} tier={t} />)}</div>
          </Card>

          {form.positions.length > 0 && (
          <Card className="p-5">
            <SectionTitle>Positions</SectionTitle>
            <p className="-mt-2 mb-3 text-xs text-muted">
              Every team must end with at least the minimum in each position. A team can't buy a player if that would leave too few places for the positions it still needs.
            </p>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[520px] text-sm">
                <thead>
                  <tr className="text-left text-[11px] font-semibold uppercase tracking-[.1em] text-muted">
                    <th className="pb-2 pr-2">Position</th>
                    <th className="pb-2 pr-2">Name</th>
                    <th className="pb-2 pr-2">Min / team</th>
                    <th className="pb-2 pr-2">Max / team</th>
                    <th className="pb-2">In pool</th>
                  </tr>
                </thead>
                <tbody>
                  {form.positions.map((p, i) => (
                    <tr key={p.id}>
                      <td className="py-1 pr-2"><PositionBadge position={p} /></td>
                      <td className="py-1 pr-2"><Input value={p.name} maxLength={32} onChange={(e) => setPos(i, "name", e.target.value)} /></td>
                      <td className="py-1 pr-2"><Input type="number" min={0} value={p.min_per_team} onChange={(e) => setPos(i, "min_per_team", Number(e.target.value))} /></td>
                      <td className="py-1 pr-2"><Input type="number" min={0} value={p.max_per_team} onChange={(e) => setPos(i, "max_per_team", Number(e.target.value))} /></td>
                      <td className="py-1 tabular-nums text-fg-2">{players ? poolBy(p.id) : "…"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          )}

          <Card className="p-5">
            <SectionTitle>Timers</SectionTitle>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Opening timer (seconds)" hint="Clock for the first bid"><Input type="number" min={1} value={form.opening_timer_s} onChange={num("opening_timer_s")} /></Field>
              <Field label="Reset timer (seconds)" hint="Clock after each new bid"><Input type="number" min={1} value={form.reset_timer_s} onChange={num("reset_timer_s")} /></Field>
            </div>
          </Card>

          <Card className="p-5">
            <SectionTitle>Bid steps</SectionTitle>
            <Toggle checked={form.slabs_enabled} onChange={(v) => setForm({ ...form, slabs_enabled: v })} label="IPL-style price bands: the step grows as the price climbs (instead of a fixed step per tier)" />
            {form.slabs_enabled && (
              <div className="mt-4 space-y-2">
                {form.slabs.map((s, i) => (
                  <div key={i} className="flex items-end gap-2">
                    <Field label="From price (Rs M)"><MoneyInput units={s.from} min={0} onUnits={(v) => setSlab(i, "from", v)} /></Field>
                    <Field label="Each bid adds (Rs M)"><MoneyInput units={s.step} min={0.1} onUnits={(v) => setSlab(i, "step", v)} /></Field>
                    <Button type="button" variant="ghost" onClick={() => setForm({ ...form, slabs: form.slabs.filter((_, j) => j !== i) })}><Trash2 size={16} /></Button>
                  </div>
                ))}
                <Button type="button" variant="outline" size="sm" onClick={() => setForm({ ...form, slabs: [...form.slabs, { from: 0, step: 5 }] })}>
                  <Plus size={14} /> Add band
                </Button>
              </div>
            )}
          </Card>

          <Card className="p-5">
            <SectionTitle>Accelerated round</SectionTitle>
            <Toggle checked={form.accelerated_enabled} onChange={(v) => setForm({ ...form, accelerated_enabled: v })} label="After the last category, owners nominate unsold players to offer again at the lowest base price. Category quotas don't apply in this round; squad size and position rules do." />
          </Card>
        </fieldset>
        {!locked && <Button variant="primary" size="lg">Save rules</Button>}
      </form>

      <Card className="mt-8 border-danger/30 p-5">
        <SectionTitle>Danger zone</SectionTitle>
        <p className="mb-3 text-sm text-muted">Reset wipes every sale and bid, refills purses and unlocks the rules. Players, teams and users stay.</p>
        <Button variant="danger" onClick={() => setResetOpen(true)}>Reset auction…</Button>
      </Card>
      <ResetModal open={resetOpen} onClose={() => setResetOpen(false)} />
    </Page>
  );
}

/** A money field typed in Rs millions (2.5) and stored in API units of Rs 100,000 (25). */
function MoneyInput({ units, onUnits, min, disabled }: { units: number; onUnits: (units: number) => void; min?: number; disabled?: boolean }) {
  return (
    <div className="relative">
      <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-xs font-semibold text-muted">Rs</span>
      <Input
        type="number"
        min={min}
        step={0.1}
        disabled={disabled}
        value={toMillions(units)}
        onChange={(e) => onUnits(fromMillions(Number(e.target.value)))}
        className="pl-9"
      />
    </div>
  );
}

function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className="flex cursor-pointer items-center gap-3 text-sm text-fg-2">
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        onClick={() => onChange(!checked)}
        className={`relative h-6 w-11 shrink-0 rounded-full transition ${checked ? "bg-brand" : "bg-line-strong"}`}
      >
        <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white transition-all ${checked ? "left-[22px]" : "left-0.5"}`} />
      </button>
      {label}
    </label>
  );
}

function ResetModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [text, setText] = useState("");
  const reset = async () => {
    try {
      await api.post("/auction/reset", { confirm: text });
      await refreshSnapshot();
      toast.ok("Auction reset");
      setText("");
      onClose();
    } catch (err) {
      toast.error(err);
    }
  };
  return (
    <Modal open={open} onClose={onClose} title="Reset the auction">
      <p className="mb-3 text-sm text-muted">This can't be undone. Type <b className="text-fg">RESET</b> to confirm.</p>
      <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="RESET" />
      <div className="mt-4 flex justify-end gap-2">
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button variant="danger" disabled={text !== "RESET"} onClick={reset}>Reset everything</Button>
      </div>
    </Modal>
  );
}
