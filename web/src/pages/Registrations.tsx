import { useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Check, Copy, Download, Pencil, RotateCcw, Trash2, X } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { useRegistrations, useSettings } from "../api/hooks";
import type { Position, Registration, RegistrationStatus, Tier } from "../api/types";
import { Button, Card, Empty, Field, Input, Modal, Page, PositionBadge, Segmented, Select, textareaClass, TierBadge } from "../components/ui";
import { toast } from "../lib/toast";
import { Loading } from "./Teams";

const when = (ms: number | null) =>
  ms ? new Date(ms).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";

export function RegistrationsPage() {
  const { data, isLoading } = useRegistrations();
  const { data: settings } = useSettings();
  const qc = useQueryClient();
  const [tab, setTab] = useState<RegistrationStatus>("pending");
  const [selected, setSelected] = useState<number[]>([]);
  const [bulkTier, setBulkTier] = useState("");
  const [editing, setEditing] = useState<Registration | null>(null);
  const [deleteAll, setDeleteAll] = useState(false);
  const [busy, setBusy] = useState(false);

  const items = useMemo(() => (data?.items ?? []).filter((r) => r.status === tab), [data, tab]);
  if (isLoading || !data || !settings) return <Loading />;
  const tiers = settings.tiers;
  const positions = settings.positions;
  const link = `${window.location.origin}/register`;

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["registrations"] });
    qc.invalidateQueries({ queryKey: ["players"] });
  };
  const act = async (fn: () => Promise<unknown>, ok?: string) => {
    setBusy(true);
    try {
      await fn();
      if (ok) toast.ok(ok);
      refresh();
      return true;
    } catch (e) {
      toast.error(e);
      return false;
    } finally {
      setBusy(false);
    }
  };
  const approve = async (ids: number[], tierId: number) => {
    const tier = tiers.find((t) => t.id === tierId);
    if (await act(() => api.post("/registrations/approve", { ids, tier_id: tierId }), `Approved ${ids.length} into ${tier?.name}`)) {
      setSelected((s) => s.filter((x) => !ids.includes(x)));
    }
  };
  const reject = (r: Registration) => {
    const reason = window.prompt(`Reject ${r.name}? Optional reason (only you see it):`, "");
    if (reason === null) return;
    act(() => api.post(`/registrations/${r.id}/reject`, { reason: reason || null }), `${r.name} rejected`);
  };
  const toggleOpen = () => act(() => api.put("/registrations/open", { open: !data.open }), data.open ? "Registration closed" : "Registration open");
  const copy = () => navigator.clipboard.writeText(link).then(() => toast.ok("Link copied"), () => toast.error("Couldn't copy"));

  const pendingIds = data.items.filter((r) => r.status === "pending").map((r) => r.id);
  const allSelected = tab === "pending" && pendingIds.length > 0 && pendingIds.every((id) => selected.includes(id));

  return (
    <Page
      title="Registrations"
      subtitle="Players sign up on the public form. Approve them into a category to put them in the auction pool."
      actions={
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={() => api.download("/registrations/export.csv", "cpl-football-registrations.csv").catch(toast.error)}>
            <Download size={16} /> Export CSV
          </Button>
          <Button variant="ghost" onClick={() => setDeleteAll(true)} disabled={!data.items.length}>
            <Trash2 size={16} /> Delete all data
          </Button>
        </div>
      }
    >
      <div className="mb-4 grid gap-4 lg:grid-cols-[1.2fr_1fr]">
        <Card className="p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="flex items-center gap-2 text-sm font-bold">
                <span className={clsx("h-2 w-2 rounded-full", data.open ? "bg-ok" : "bg-faint")} />
                Registration is {data.open ? "open" : "closed"}
              </div>
              <p className="mt-0.5 text-xs text-muted">
                {data.started ? "The auction has started, so registration stays closed." : "Closes automatically when the auction starts."}
              </p>
            </div>
            <Button variant={data.open ? "outline" : "primary"} onClick={toggleOpen} disabled={busy || data.started}>
              {data.open ? "Close registration" : "Open registration"}
            </Button>
          </div>
          <div className="mt-4 flex items-center gap-2 rounded-xl bg-well px-3 py-2">
            <code className="flex-1 truncate text-sm text-fg-2">{link}</code>
            <Button size="sm" variant="secondary" onClick={copy}><Copy size={13} /> Copy link</Button>
          </div>
        </Card>
        <Card className="p-5">
          <div className="mb-3 text-sm font-bold">In the pool, by position</div>
          <div className="grid grid-cols-4 gap-2">
            {positions.map((p) => {
              const have = data.pool_by_position[String(p.id)] ?? 0;
              const need = p.min_per_team * data.teams;
              const low = need > 0 && have < need;
              return (
                <div key={p.id} className={clsx("rounded-xl px-2 py-2 text-center", low ? "bg-amber-500/15 ring-1 ring-inset ring-amber-500/30" : "bg-well/70")}>
                  <PositionBadge position={p} />
                  <div className="mt-1 font-display text-2xl font-bold tabular-nums">{have}</div>
                  <div className={clsx("text-[10px] font-semibold", low ? "text-amber-700 dark:text-amber-300" : "text-muted")}>
                    {need > 0 ? `need ${need}` : "no minimum"}
                  </div>
                </div>
              );
            })}
          </div>
        </Card>
      </div>

      <div className="mb-3 flex flex-wrap items-center gap-3">
        <Segmented
          value={tab}
          onChange={(v) => setTab(v)}
          options={[
            ["pending", `Pending · ${data.counts.pending}`],
            ["approved", `Approved · ${data.counts.approved}`],
            ["rejected", `Rejected · ${data.counts.rejected}`],
          ]}
        />
        {tab === "pending" && pendingIds.length > 0 && !data.started && (
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-2 text-sm text-fg-2">
              <input type="checkbox" checked={allSelected} onChange={() => setSelected(allSelected ? [] : pendingIds)} className="h-4 w-4 accent-[rgb(var(--brand))]" />
              Select all
            </label>
            {selected.length > 0 && (
              <>
                <Select value={bulkTier} onChange={(e) => setBulkTier(e.target.value)} className="!h-9 !w-40">
                  <option value="">Category…</option>
                  {tiers.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                </Select>
                <Button variant="primary" size="sm" disabled={!bulkTier || busy} onClick={() => approve(selected, Number(bulkTier))}>
                  <Check size={14} /> Approve {selected.length}
                </Button>
              </>
            )}
          </div>
        )}
      </div>

      {items.length === 0 ? (
        <Empty>
          {tab === "pending" ? (data.open ? "No sign-ups waiting. Share the link above." : "No sign-ups waiting. Open registration and share the link.") : `No ${tab} registrations.`}
        </Empty>
      ) : (
        <div className="space-y-2">
          {items.map((r) => (
            <RegistrationRow
              key={r.id}
              r={r}
              tiers={tiers}
              positions={positions}
              started={data.started}
              busy={busy}
              selected={selected.includes(r.id)}
              onSelect={() => setSelected((s) => (s.includes(r.id) ? s.filter((x) => x !== r.id) : [...s, r.id]))}
              onApprove={(tierId) => approve([r.id], tierId)}
              onReject={() => reject(r)}
              onEdit={() => setEditing(r)}
              onReopen={() => act(() => api.post(`/registrations/${r.id}/reopen`), `${r.name} is pending again`)}
              onDelete={() => window.confirm(`Delete ${r.name}'s sign-up? This removes their details for good.`) && act(() => api.del(`/registrations/${r.id}`), "Sign-up deleted")}
            />
          ))}
        </div>
      )}

      {editing && <EditModal r={editing} positions={positions} onClose={() => setEditing(null)} onSaved={refresh} />}
      <DeleteAllModal open={deleteAll} onClose={() => setDeleteAll(false)} onDone={refresh} />
    </Page>
  );
}

function RegistrationRow(props: {
  r: Registration;
  tiers: Tier[];
  positions: Position[];
  started: boolean;
  busy: boolean;
  selected: boolean;
  onSelect: () => void;
  onApprove: (tierId: number) => void;
  onReject: () => void;
  onEdit: () => void;
  onReopen: () => void;
  onDelete: () => void;
}) {
  const { r, tiers, positions, started, busy } = props;
  const [tierId, setTierId] = useState("");
  const pos = positions.find((p) => p.id === r.position_id);
  return (
    <Card className={clsx("p-4", props.selected && "ring-2 ring-brand/40")}>
      <div className="flex flex-wrap items-start gap-3">
        {r.status === "pending" && !started && (
          <input type="checkbox" checked={props.selected} onChange={props.onSelect} className="mt-1.5 h-4 w-4 accent-[rgb(var(--brand))]" aria-label={`Select ${r.name}`} />
        )}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-base font-bold">{r.name}</span>
            <PositionBadge position={pos} full />
            {r.status === "approved" && <TierBadge tier={tiers.find((t) => t.id === r.tier_id)} />}
          </div>
          <div className="mt-0.5 text-xs text-muted">
            <a href={`mailto:${r.email}`} className="hover:text-brand-ink hover:underline">{r.email}</a> · {when(r.created_at)}
          </div>
          <p className="mt-2 whitespace-pre-line text-sm text-fg-2">{r.description}</p>
          {r.status === "rejected" && r.reject_reason && <p className="mt-1.5 text-xs text-danger">Reason: {r.reject_reason}</p>}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {r.status === "pending" && (
            <>
              <Button size="sm" variant="ghost" onClick={props.onEdit} title="Fix name, position or description"><Pencil size={14} /></Button>
              {!started && (
                <>
                  <Select value={tierId} onChange={(e) => setTierId(e.target.value)} className="!h-8 !w-36 !text-xs">
                    <option value="">Category…</option>
                    {tiers.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                  </Select>
                  <Button size="sm" variant="primary" disabled={!tierId || busy} onClick={() => props.onApprove(Number(tierId))}>
                    <Check size={14} /> Approve
                  </Button>
                </>
              )}
              <Button size="sm" variant="outline" disabled={busy} onClick={props.onReject}><X size={14} /> Reject</Button>
            </>
          )}
          {r.status === "approved" && (
            <Link to="/players" className="text-xs font-semibold text-brand-ink hover:underline">Manage on Players →</Link>
          )}
          {r.status === "rejected" && (
            <>
              <Button size="sm" variant="outline" disabled={busy} onClick={props.onReopen}><RotateCcw size={14} /> Back to pending</Button>
              <Button size="sm" variant="ghost" disabled={busy} onClick={props.onDelete} title="Delete sign-up"><Trash2 size={14} /></Button>
            </>
          )}
        </div>
      </div>
    </Card>
  );
}

function EditModal({ r, positions, onClose, onSaved }: { r: Registration; positions: Position[]; onClose: () => void; onSaved: () => void }) {
  const [form, setForm] = useState({ name: r.name, position_id: r.position_id, description: r.description });
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.patch(`/registrations/${r.id}`, form);
      toast.ok("Sign-up updated");
      onSaved();
      onClose();
    } catch (err) {
      toast.error(err);
    }
  };
  return (
    <Modal open onClose={onClose} title={`Edit ${r.name}`}>
      <form onSubmit={save} className="space-y-3">
        <Field label="Name"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required minLength={2} maxLength={64} /></Field>
        <Field label="Position">
          <Select value={form.position_id} onChange={(e) => setForm({ ...form, position_id: Number(e.target.value) })}>
            {positions.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        </Field>
        <Field label="Description">
          <textarea value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} required maxLength={500} rows={4} className={textareaClass} />
        </Field>
        <div className="flex justify-end gap-2 pt-2">
          <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary">Save</Button>
        </div>
      </form>
    </Modal>
  );
}

function DeleteAllModal({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const [text, setText] = useState("");
  const run = async () => {
    try {
      const res = await api.post<{ deleted: number }>("/registrations/delete-all", { confirm: text });
      toast.ok(`Deleted ${res.deleted} sign-up(s)`);
      setText("");
      onDone();
      onClose();
    } catch (err) {
      toast.error(err);
    }
  };
  return (
    <Modal open={open} onClose={onClose} title="Delete all registration data">
      <p className="mb-3 text-sm text-muted">
        This erases every sign-up: names, emails and descriptions. Approved players stay in the pool and the auction results are kept. Type <b className="text-fg">DELETE</b> to confirm.
      </p>
      <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="DELETE" />
      <div className="mt-4 flex justify-end gap-2">
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button variant="danger" disabled={text !== "DELETE"} onClick={run}>Delete everything</Button>
      </div>
    </Modal>
  );
}
