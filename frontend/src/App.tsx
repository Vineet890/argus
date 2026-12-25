import { FormEvent, useCallback, useEffect, useState } from "react";
import { Activity, ListChecks, Moon, ShieldCheck, Sun } from "lucide-react";

import { Actor, AuditVerification, CostSummary, InvestigationRecord, SystemStatus, api } from "./api";
import { Alert, AlertDescription } from "./components/ui/alert";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { InvestigationDetailView } from "./views/InvestigationDetailView";
import { InvestigationsView } from "./views/InvestigationsView";
import { SystemStatusView } from "./views/SystemStatusView";
import { NotificationsBell } from "./views/NotificationsView";
import { TraceView } from "./views/TraceView";

export const BRAND = "VERIDICT";
const TAGLINE = "Evidence-First Financial Risk Control Plane";
const DISCLAIMER =
  "Decision-support demonstration — not a trading or investment instruction.";
const DEMO_MODE = import.meta.env.VITE_DEMO_MODE === "true";

type View = "list" | "detail" | "system" | "trace";

function humanError(err: unknown, fallback: string): string {
  if (err instanceof Error && err.message) return err.message;
  if (typeof err === "string" && err) return err;
  if (err && typeof err === "object") {
    const o = err as Record<string, unknown>;
    const d = o.detail ?? o.message;
    if (typeof d === "string") return d;
    if (Array.isArray(d)) return d.map(String).join(", ");
  }
  return fallback;
}

function useTheme(): ["light" | "dark", () => void] {
  const [theme, setTheme] = useState<"light" | "dark">(() => {
    const saved = localStorage.getItem("veridict-theme");
    if (saved === "light" || saved === "dark") return saved;
    return window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  });
  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    localStorage.setItem("veridict-theme", theme);
  }, [theme]);
  return [theme, () => setTheme((t) => (t === "dark" ? "light" : "dark"))];
}

export default function App() {
  const [theme, toggleTheme] = useTheme();
  const [view, setView] = useState<View>("list");
  const [showCreate, setShowCreate] = useState(false);

  const [actor, setActor] = useState<Actor | null>(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);

  const [items, setItems] = useState<InvestigationRecord[]>([]);
  const [selected, setSelected] = useState<InvestigationRecord | null>(null);
  const [traceInvestigationId, setTraceInvestigationId] = useState<string | null>(null);
  const [audit, setAudit] = useState<AuditVerification | null>(null);
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [costs, setCosts] = useState<CostSummary | null>(null);

  const [headline, setHeadline] = useState(
    "Apple faces new supply chain sanctions"
  );

  const [panelErrors, setPanelErrors] = useState<Record<string, string>>({});

  const refreshAll = useCallback(async () => {
    const results = await Promise.allSettled([
      api.listInvestigations(),
      api.verifyAudit(),
      api.systemStatus(),
      api.getCosts(),
    ]);
    const errs: Record<string, string> = {};
    const cause = (r: PromiseRejectedResult) =>
      r.reason instanceof Error ? r.reason.message : String(r.reason);
    const [inv, audit, sys, cost] = results;
    if (inv.status === "fulfilled") setItems(inv.value.items);
    else errs.investigations = cause(inv);
    if (audit.status === "fulfilled") setAudit(audit.value);
    else errs.audit = cause(audit);
    if (sys.status === "fulfilled") setStatus(sys.value);
    else errs.system = cause(sys);
    if (cost.status === "fulfilled") setCosts(cost.value);
    else errs.costs = cause(cost);
    setPanelErrors(errs);
  }, []);

  async function handleLogin(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const res = await api.login(username, password);
      api.setTokens(res.access_token, res.csrf_token);
      setActor(res.actor);
      setPassword("");
      await refreshAll();
    } catch (err) {
      setError(humanError(err, "Sign-in failed"));
    }
  }

  async function handleLogout() {
    await api.logout().catch(() => undefined);
    api.setTokens(null, null);
    setActor(null);
    setItems([]);
    setSelected(null);
    setAudit(null);
    setStatus(null);
    setView("list");
  }

  async function handleCreateInvestigation(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api.createInvestigation({
        headline,
        portfolio_name: "Demo Book (Fixture)",
        positions: [
          { ticker: "AAPL", quantity: 10, unit_price: 200, currency: "USD" },
          { ticker: "TSLA", quantity: 5, unit_price: 100, currency: "USD" },
        ],
      });
      setShowCreate(false);
      await refreshAll();
    } catch (err) {
      setError(humanError(err, "Investigation failed"));
    }
  }

  async function handleSelect(id: string) {
    setError(null);
    try {
      const detail = await api.getInvestigation(id);
      setSelected(detail);
      setView("detail");
    } catch (err) {
      setError(humanError(err, "Failed to load investigation"));
    }
  }

  async function handleApproval(
    decision: "approve" | "reject" | "request_more_evidence",
    reason: string
  ) {
    if (!selected) return;
    setError(null);
    try {
      await api.submitApproval(selected.investigation_id, {
        decision,
        reason,
        idempotency_key: `${selected.investigation_id}-${decision}-${Date.now()}`,
      });
      const updated = await api.getInvestigation(selected.investigation_id);
      setSelected(updated);
      await refreshAll();
    } catch (err) {
      setError(humanError(err, "Approval action failed"));
    }
  }

  async function handleReplay(mode: "exact" | "re_evaluate") {
    if (!selected) return;
    setError(null);
    try {
      await api.replay(selected.investigation_id, mode);
      const updated = await api.getInvestigation(selected.investigation_id);
      setSelected(updated);
      await refreshAll();
    } catch (err) {
      setError(humanError(err, "Replay failed"));
    }
  }

  const navItem = (v: View, label: string) => (
    <button
      key={v}
      onClick={() => setView(v)}
      className={`w-full rounded-sm px-3 py-1.5 text-left text-[13px] font-medium transition-colors duration-[var(--motion-micro)] motion-micro cursor-pointer ${
        view === v
          ? "bg-accent text-accent-foreground"
          : "text-muted-foreground hover:bg-accent/60 hover:text-foreground"
      }`}
    >
      {label}
    </button>
  );

  return (
    <div className="app-shell">
      {/* 224px rail */}
      <aside className="rail">
        <div className="flex items-center gap-2 border-b px-4 py-3">
          <ShieldCheck className="size-5 text-primary" />
          <div className="min-w-0">
            <div className="mono text-sm font-bold tracking-wide">{BRAND}</div>
            <div className="truncate text-[10px] text-muted-foreground">{TAGLINE}</div>
          </div>
        </div>
        {actor ? (
          <nav className="flex-1 space-y-0.5 overflow-y-auto p-2">
            {navItem("list", "Investigations")}
            {navItem("system", "System & Audit")}
          </nav>
        ) : (
          <div className="flex-1" />
        )}
        <div className="border-t px-4 py-3">
          {actor ? (
            <div className="space-y-1">
              <Badge variant="secondary" className="mono w-full justify-start">
                <span className="truncate">{actor.username || actor.actor_id}</span>
                <span className="text-muted-foreground">· {actor.role}</span>
              </Badge>
              <Button variant="ghost" size="sm" className="w-full justify-start" onClick={handleLogout}>
                Sign Out
              </Button>
            </div>
          ) : (
            <p className="text-[10px] leading-relaxed text-muted-foreground">
              Accounts provisioned server-side.
            </p>
          )}
        </div>
      </aside>

      {/* Fluid primary column */}
      <div className="layout-primary flex min-w-0 flex-col">
        {/* 48px sticky command bar */}
        <div className="command-bar">
          {DEMO_MODE && (
            <span className="demo-strip rounded-sm px-2 py-0.5 text-[10px] font-semibold tracking-widest">
              DEMO
            </span>
          )}
          <span className="hidden text-[11px] text-muted-foreground sm:inline">
            {DISCLAIMER}
          </span>
          <div className="ml-auto flex items-center gap-1.5">
            {actor && <NotificationsBell onCount={() => undefined} />}
            {actor && (
              <Button variant="ghost" size="sm" onClick={refreshAll}>
                Refresh
              </Button>
            )}
            <Button variant="ghost" size="sm" onClick={toggleTheme} aria-label="Toggle theme">
              {theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
            </Button>
          </div>
        </div>

        <main className="flex-1 px-4 py-4 sm:px-6">
          {Object.keys(panelErrors).length > 0 && (
            <Alert variant="destructive" className="mb-4 motion-micro">
              <AlertDescription className="flex flex-wrap items-center gap-2">
                <span>
                  {Object.entries(panelErrors)
                    .map(([k, v]) => `${k}: ${v}`)
                    .join(" · ")}
                </span>
                <Button variant="outline" size="sm" onClick={refreshAll}>
                  Retry
                </Button>
              </AlertDescription>
            </Alert>
          )}
          {error && (
            <Alert variant="destructive" className="mb-4 motion-micro">
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}

          {!actor ? (
            <div className="mx-auto mt-16 max-w-sm">
              <h2 className="mb-1 text-lg font-semibold">Sign In</h2>
              <p className="mb-4 text-xs text-muted-foreground">
                Accounts are provisioned server-side. No default admin password is shipped.
              </p>
              <form onSubmit={handleLogin} className="space-y-3">
                <div className="space-y-1">
                  <label className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
                    Username
                  </label>
                  <Input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required />
                </div>
                <div className="space-y-1">
                  <label className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
                    Password
                  </label>
                  <Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
                </div>
                <Button type="submit" className="w-full">Sign In</Button>
              </form>
            </div>
          ) : (
            <div className="motion-view">
              {view === "list" && (
                <>
                  {showCreate && (
                    <form onSubmit={handleCreateInvestigation} className="mb-3 flex flex-col gap-2 rounded-sm border p-3 motion-micro sm:flex-row sm:items-end">
                      <div className="flex-1 space-y-1">
                        <label className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
                          Event headline
                        </label>
                        <Input value={headline} onChange={(e) => setHeadline(e.target.value)} maxLength={500} required />
                      </div>
                      <div className="flex gap-2">
                        <Button type="submit" size="sm" disabled={actor.role === "viewer"}>
                          Run Investigation
                        </Button>
                        <Button type="button" variant="ghost" size="sm" onClick={() => setShowCreate(false)}>
                          Cancel
                        </Button>
                      </div>
                    </form>
                  )}
                  <InvestigationsView
                    actor={actor}
                    items={items}
                    onSelect={handleSelect}
                    onCreateNew={() => setShowCreate(true)}
                  />
                </>
              )}

              {view === "detail" && selected && (
                <InvestigationDetailView
                  actor={actor}
                  investigation={selected}
                  onBack={() => setView("list")}
                  onApproval={handleApproval}
                  onReplay={handleReplay}
                  onShowTrace={() => {
                    setTraceInvestigationId(selected.investigation_id);
                    setView("trace");
                  }}
                />
              )}

              {view === "trace" && traceInvestigationId && (
                <TraceView investigationId={traceInvestigationId} onBack={() => setView("detail")} />
              )}

              {view === "system" && (
                <SystemStatusView
                  status={status}
                  audit={audit}
                  costs={costs}
                  onRefresh={refreshAll}
                  theme={theme}
                  onToggleTheme={toggleTheme}
                />
              )}
            </div>
          )}
        </main>

        {/* Single-line legal footer */}
        <footer className="legal-footer">{DISCLAIMER} · {BRAND} is a decision-support demonstration.</footer>
      </div>
    </div>
  );
}
