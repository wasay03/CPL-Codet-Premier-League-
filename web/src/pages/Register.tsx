import clsx from "clsx";
import { ArrowRight, CheckCircle2, Lock } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { RegisterInfo } from "../api/types";
import { ThemeToggle } from "../components/Layout";
import { Button, Field, Input, PositionBadge, Spinner, textareaClass } from "../components/ui";
import { league } from "../lib/league";

const ROLE_HINT: Record<string, string> = {
  gk: "Keeps goal and organises the back line.",
  def: "Wins the ball back and starts attacks from the back.",
  mid: "Links defence and attack and covers the most ground.",
  fwd: "Scores goals and presses from the front.",
};
const MAX_DESC = 500;

/** Public sign-up form. No login: the admin reviews every sign-up before it joins the auction pool. */
export function RegisterPage() {
  const lg = league();
  const [info, setInfo] = useState<RegisterInfo | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [positionId, setPositionId] = useState<number | null>(null);
  const [description, setDescription] = useState("");
  const [website, setWebsite] = useState(""); // honeypot: people never see this field
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  useEffect(() => {
    api.get<RegisterInfo>("/register/info").then(setInfo, () => setLoadError(true));
  }, []);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!positionId) {
      setError("Pick your position");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api.post("/register", { name, email, position_id: positionId, description, website: website || null });
      setDone(true);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="relative min-h-screen bg-canvas bg-[radial-gradient(900px_380px_at_50%_-80px,rgb(var(--brand)/.14),transparent)] px-4 py-10">
      <ThemeToggle className="absolute right-4 top-4" />
      <div className="mx-auto w-full max-w-lg">
        <div className="mb-7 text-center">
          <img src={lg.logo} alt={lg.name} width={120} height={120} className="mx-auto mb-3 h-[120px] w-[120px] object-contain" />
          <span className="inline-flex items-center gap-1.5 rounded-full bg-brand-soft px-3 py-1 text-xs font-bold uppercase tracking-[.14em] text-brand-ink">
            <span className="h-1.5 w-1.5 rounded-full bg-brand" /> {lg.short} · 5-a-side
          </span>
          <h1 className="mt-4 text-3xl font-extrabold tracking-tight">Register to play</h1>
          <p className="mt-1.5 text-sm text-muted">
            Sign up for the {lg.name} player auction. The organiser reviews every registration before it joins the pool.
          </p>
        </div>

        {!info && !loadError && (
          <div className="flex justify-center py-10 text-muted"><Spinner /></div>
        )}
        {loadError && (
          <Panel>
            <p className="text-center text-sm text-danger">Couldn't load the form. Check your connection and refresh.</p>
          </Panel>
        )}

        {info && done && (
          <Panel>
            <div className="py-4 text-center">
              <CheckCircle2 size={44} className="mx-auto text-ok" />
              <h2 className="mt-3 text-xl font-bold">Thanks, {name.split(/\s+/)[0]}!</h2>
              <p className="mt-1.5 text-sm text-muted">The organiser will review your registration. You'll hear from them once you're in the auction pool.</p>
            </div>
          </Panel>
        )}

        {info && !done && !info.open && (
          <Panel>
            <div className="py-4 text-center">
              <Lock size={36} className="mx-auto text-muted" />
              <h2 className="mt-3 text-xl font-bold">Registration is closed</h2>
              <p className="mt-1.5 text-sm text-muted">Ask the organiser when sign-ups open.</p>
            </div>
          </Panel>
        )}

        {info && !done && info.open && (
          <form onSubmit={submit} className="space-y-5 rounded-3xl border border-line bg-surface p-6 shadow-card">
            <Field label="Full name">
              <Input autoFocus autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} required minLength={2} maxLength={64} />
            </Field>
            <Field label="Email" hint="Only the organiser sees your email.">
              <Input type="email" autoComplete="email" inputMode="email" value={email} onChange={(e) => setEmail(e.target.value)} required maxLength={254} />
            </Field>

            <fieldset>
              <legend className="mb-1.5 text-xs font-semibold text-fg-2">Position</legend>
              <div className="grid grid-cols-2 gap-2">
                {info.positions.map((p) => {
                  const on = positionId === p.id;
                  return (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => setPositionId(p.id)}
                      aria-pressed={on}
                      className={clsx(
                        "rounded-2xl border p-3 text-left transition-all",
                        on ? "border-brand bg-brand-soft ring-2 ring-brand/30" : "border-line-strong bg-surface hover:border-brand/50",
                      )}
                    >
                      <div className="flex items-center gap-2">
                        <PositionBadge position={p} />
                        <span className="text-sm font-bold">{p.name}</span>
                      </div>
                      <p className="mt-1.5 text-xs leading-snug text-muted">{ROLE_HINT[p.key] ?? ""}</p>
                    </button>
                  );
                })}
              </div>
            </fieldset>

            <Field label="About you" hint={`${description.length}/${MAX_DESC} · playing style, experience, and any other position you can play (e.g. "can keep goal")`}>
              <textarea
                value={description}
                onChange={(e) => setDescription(e.target.value.slice(0, MAX_DESC))}
                required
                rows={4}
                maxLength={MAX_DESC}
                className={textareaClass}
              />
            </Field>

            {/* Honeypot: hidden from people and screen readers; bots that fill it are ignored. */}
            <div aria-hidden className="absolute -left-[9999px] h-px w-px overflow-hidden">
              <label>
                Website
                <input tabIndex={-1} autoComplete="off" value={website} onChange={(e) => setWebsite(e.target.value)} />
              </label>
            </div>

            {error && <p className="rounded-xl bg-danger/10 px-3 py-2 text-sm font-medium text-danger">{error}</p>}
            <Button variant="primary" size="lg" className="w-full" disabled={busy}>
              {busy ? <Spinner /> : null}
              {busy ? "Sending…" : "Register"}
              {!busy && <ArrowRight size={18} />}
            </Button>
          </form>
        )}

        <p className="mt-6 text-center text-sm text-muted">
          Organiser or team owner? <Link to="/login" className="font-semibold text-brand-ink hover:underline">Sign in</Link>
        </p>
      </div>
    </div>
  );
}

function Panel({ children }: { children: React.ReactNode }) {
  return <div className="rounded-3xl border border-line bg-surface p-6 shadow-card">{children}</div>;
}
