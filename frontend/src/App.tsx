import { FormEvent, useCallback, useEffect, useState } from "react";
import { Activity, ListChecks, Moon, ShieldCheck, Sun } from "lucide-react";

import { Actor, AuditVerification, CostSummary, InvestigationRecord, SystemStatus, api } from "./api";
import { Alert, AlertDescription } from "./components/ui/alert";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "./components/ui/card";
import { Input } from "./components/ui/input";
import { Separator } from "./components/ui/separator";
import { InvestigationDetailView } from "./views/InvestigationDetailView";
import { InvestigationsView } from "./views/InvestigationsView";
import { SystemStatusView } from "./views/SystemStatusView";
import { NotificationsBell } from "./views/NotificationsView";
import { TraceView } from "./views/TraceView";

const DISCLAIMER =
  "Decision-support demonstration — not a trading or investment instruction.";
const DEMO_MODE = import.meta.env.VITE_DEMO_MODE === "true";

type View = "list" | "detail" | "system" | "trace";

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

  const refreshAll = useCallback(async () => {
    const [invRes, auditRes, sysRes, costRes] = await Promise.all([
      api.listInvestigations(),
      api.verifyAudit(),
      api.systemStatus(),
      api.getCosts(),
    ]);
    setItems(invRes.items);
    setAudit(auditRes);
    setStatus(sysRes);
    setCosts(costRes);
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
      setError(err instanceof Error ? err.message : "Sign-in failed");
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
      setError(err instanceof Error ? err.message : "Investigation failed");
    }
  }

  async function handleSelect(id: string) {
    setError(null);
    try {
      const detail = await api.getInvestigation(id);
      setSelected(detail);
      setView("detail");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load investigation");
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
      setError(err instanceof Error ? err.message : "Approval action failed");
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
      setError(err instanceof Error ? err.message : "Replay failed");
    }
  }

  const navItem = (v: View, label: string, icon: React.ReactNode) => (
    <button
      key={v}
      onClick={() => setView(v)}
      className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition-colors cursor-pointer ${
        view === v
          ? "bg-accent text-accent-foreground"
          : "text-muted-foreground hover:bg-accent/60 hover:text-foreground"
      }`}
    >
      {icon}
      {label}
    </button>
  );

  return (
    <div className="mx-auto min-h-screen max-w-6xl px-4 py-6 sm:px-6">
      {DEMO_MODE && (
        <div className="mb-4 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-center text-xs font-medium text-warning">
          DEMO MODE — Seeded data, no backend connected
        </div>
      )}
      <div className="mb-4 rounded-md bg-primary px-4 py-2 text-center text-xs tracking-wide text-primary-foreground">
        {DISCLAIMER}
      </div>

      <header className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <ShieldCheck className="size-7 text-primary" />
          <div>
            <h1 className="text-2xl font-bold tracking-tight">VERIDICT</h1>
            <p className="text-xs text-muted-foreground">
              Evidence-First Financial Risk Control Plane
            </p>
          </div>
        </div>
        {actor && (
          <div className="flex items-center gap-3">
            <Badge variant="secondary" className="mono">
              {actor.username || actor.actor_id}
              <span className="text-muted-foreground">· {actor.role}</span>
            </Badge>
            <NotificationsBell onCount={() => undefined} />
            <Button variant="ghost" size="sm" onClick={toggleTheme}>
              {theme === "dark" ? <Sun /> : <Moon />}
            </Button>
            <Button variant="outline" size="sm" onClick={refreshAll}>
              Refresh
            </Button>
            <Button variant="outline" size="sm" onClick={handleLogout}>
              Sign Out
            </Button>
          </div>
        )}
      </header>

      {error && (
        <Alert variant="destructive" className="mb-4">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {!actor ? (
        <Card className="mx-auto max-w-md">
          <CardHeader>
            <CardTitle>Sign In</CardTitle>
            <p className="text-sm text-muted-foreground">
              Accounts are provisioned server-side. No default admin password is
              shipped.
            </p>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleLogin} className="space-y-4">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">
                  Username
                </label>
                <Input
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  autoComplete="username"
                  required
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">
                  Password
                </label>
                <Input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  autoComplete="current-password"
                  required
                />
              </div>
              <Button type="submit" className="w-full">
                Sign In
              </Button>
            </form>
          </CardContent>
        </Card>
      ) : (
        <main className="space-y-6">
          <nav className="flex items-center gap-1">
            {navItem("list", "Investigations", <ListChecks className="size-4" />)}
            {navItem("system", "System & Audit", <Activity className="size-4" />)}
          </nav>
          <Separator />

          {view === "list" && (
            <>
              {showCreate && (
                <Card>
                  <CardHeader className="pb-3">
                    <CardTitle className="text-base">Submit Investigation</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <form
                      onSubmit={handleCreateInvestigation}
                      className="flex flex-col gap-3 sm:flex-row sm:items-end"
                    >
                      <div className="flex-1 space-y-1.5">
                        <label className="text-xs font-medium text-muted-foreground">
                          Event headline
                        </label>
                        <Input
                          value={headline}
                          onChange={(e) => setHeadline(e.target.value)}
                          maxLength={500}
                          required
                        />
                      </div>
                      <div className="flex gap-2">
                        <Button type="submit" disabled={actor.role === "viewer"}>
                          Run Investigation
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          onClick={() => setShowCreate(false)}
                        >
                          Cancel
                        </Button>
                      </div>
                    </form>
                  </CardContent>
                </Card>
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
            <TraceView
              investigationId={traceInvestigationId}
              onBack={() => setView("detail")}
            />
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
        </main>
      )}
    </div>
  );
}
