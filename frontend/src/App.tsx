import { FormEvent, useCallback, useEffect, useState } from "react";
import {
  Activity,
  CheckSquare,
  ChevronRight,
  ExternalLink,
  ListChecks,
  LogOut,
  Menu,
  Moon,
  RefreshCw,
  Search,
  Sun,
  X,
} from "lucide-react";

import {
  Actor,
  AuditVerification,
  CostSummary,
  InvestigationRecord,
  SystemStatus,
  api,
  normalizeInvestigation,
} from "./api";
import { CommandPalette } from "./components/CommandPalette";
import { VeridictLockup } from "./components/VeridictLogo";
import { Alert, AlertDescription } from "./components/ui/alert";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { ApproverQueueView } from "./views/ApproverQueueView";
import { AuthView } from "./views/AuthView";
import { InvestigationDetailView } from "./views/InvestigationDetailView";
import { InvestigationsView } from "./views/InvestigationsView";
import { LandingView } from "./views/LandingView";
import { NotificationsBell } from "./views/NotificationsView";
import { SystemStatusView } from "./views/SystemStatusView";
import { TraceView } from "./views/TraceView";

export const BRAND = "Veridict";
const DISCLAIMER =
  "Decision-support demonstration — not investment or trading advice.";

type View = "list" | "queue" | "detail" | "system" | "trace";
type PublicView = "landing" | "signin";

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
    const root = document.documentElement;
    root.classList.add("no-transitions");
    root.classList.toggle("dark", theme === "dark");
    localStorage.setItem("veridict-theme", theme);
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", theme === "dark" ? "#09090B" : "#F7F7F8");
    const raf = window.requestAnimationFrame(() => {
      window.requestAnimationFrame(() => root.classList.remove("no-transitions"));
    });
    return () => window.cancelAnimationFrame(raf);
  }, [theme]);
  return [theme, () => setTheme((t) => (t === "dark" ? "light" : "dark"))];
}

function writeRouteHash(view: View, caseId?: string | null) {
  let hash = "#/investigations";
  if (view === "queue") hash = "#/approvals";
  else if (view === "system") hash = "#/audit";
  else if (view === "detail" && caseId) hash = `#/cases/${encodeURIComponent(caseId)}`;
  else if (view === "trace" && caseId) hash = `#/cases/${encodeURIComponent(caseId)}/trace`;
  if (window.location.hash !== hash) {
    window.location.hash = hash;
  }
}

export default function App() {
  const [theme, toggleTheme] = useTheme();
  const [publicView, setPublicView] = useState<PublicView>("landing");
  const [view, setView] = useState<View>("list");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [showCreate, setShowCreate] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");

  const [actor, setActor] = useState<Actor | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [items, setItems] = useState<InvestigationRecord[]>([]);
  const [selected, setSelected] = useState<InvestigationRecord | null>(null);
  const [traceInvestigationId, setTraceInvestigationId] = useState<string | null>(null);
  const [audit, setAudit] = useState<AuditVerification | null>(null);
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [costs, setCosts] = useState<CostSummary | null>(null);
  const [panelErrors, setPanelErrors] = useState<Record<string, string>>({});

  const [headline, setHeadline] = useState(
    "Apple faces new supply chain sanctions"
  );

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
    const [inv, aud, sys, cost] = results;
        if (inv.status === "fulfilled") setItems(inv.value.items.map(normalizeInvestigation));
    else errs.investigations = cause(inv);
    if (aud.status === "fulfilled") setAudit(aud.value);
    else errs.audit = cause(aud);
    if (sys.status === "fulfilled") setStatus(sys.value);
    else errs.system = cause(sys);
    if (cost.status === "fulfilled") setCosts(cost.value);
    else errs.costs = cause(cost);
    setPanelErrors(errs);
  }, []);

  // Global Cmd/Ctrl+K command palette shortcut
  useEffect(() => {
    if (!actor) return;
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [actor]);

  // Keep view synced with URL hash for refresh & back/forward navigation
  useEffect(() => {
    if (!actor) return;
    function syncFromHash() {
      const h = window.location.hash;
      if (h === "#/approvals") setView("queue");
      else if (h === "#/audit") setView("system");
      else if (h.startsWith("#/cases/")) {
        const parts = h.replace("#/cases/", "").split("/");
        const id = decodeURIComponent(parts[0] || "");
        if (!id) return;
        const found = items.find((i) => i.investigation_id === id);
        if (found) {
          setSelected(found);
          setTraceInvestigationId(id);
          setView(parts[1] === "trace" ? "trace" : "detail");
        }
      } else if (h === "#/investigations" || h === "") {
        setView("list");
      }
    }
    window.addEventListener("hashchange", syncFromHash);
    return () => window.removeEventListener("hashchange", syncFromHash);
  }, [actor, items]);

  async function handleLogin(username: string, password: string) {
    setError(null);
    api.setDemoPreview(false);
    try {
      const res = await api.login(username, password);
      api.setTokens(res.access_token, res.csrf_token);
      setActor(res.actor);
      setView("list");
      await refreshAll();
    } catch (err) {
      setError(humanError(err, "Sign-in failed"));
    }
  }

  async function handleEnterDemo() {
    setError(null);
    api.setDemoPreview(true);
    const res = await api.login("sample", "sample");
    api.setTokens(res.access_token, res.csrf_token);
    setActor(res.actor);
    setView("list");
    await refreshAll();
  }

  async function handleLogout() {
    await api.logout().catch(() => undefined);
    api.setTokens(null, null);
    api.setDemoPreview(false);
    setActor(null);
    setItems([]);
    setSelected(null);
    setAudit(null);
    setStatus(null);
    setCosts(null);
    setPanelErrors({});
    setView("list");
    setMobileNavOpen(false);
    setPublicView("landing");
  }

  async function handleCreateInvestigation(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api.createInvestigation({
        headline,
        portfolio_name: "Institutional Book",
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
      setSelected(normalizeInvestigation(detail));
      setTraceInvestigationId(id);
      setView("detail");
      writeRouteHash("detail", id);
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
      setSelected(normalizeInvestigation(updated));
      await refreshAll();
    } catch (err) {
      setError(humanError(err, "Approval action failed"));
    }
  }

  async function handleBulkDecision(
    ids: string[],
    decision: "approve" | "reject",
    reason: string
  ) {
    setError(null);
    try {
      for (const id of ids) {
        await api.submitApproval(id, {
          decision,
          reason,
          idempotency_key: `${id}-${decision}-${Date.now()}`,
        });
      }
      await refreshAll();
    } catch (err) {
      setError(humanError(err, "Bulk approval action failed"));
    }
  }

  async function handleReplay(mode: "exact" | "re_evaluate") {
    if (!selected) return;
    setError(null);
    try {
      await api.replay(selected.investigation_id, mode);
      const updated = await api.getInvestigation(selected.investigation_id);
      setSelected(normalizeInvestigation(updated));
      await refreshAll();
    } catch (err) {
      setError(humanError(err, "Replay failed"));
    }
  }

  function navigate(target: View) {
    setView(target);
    setMobileNavOpen(false);
    writeRouteHash(target, target === "detail" ? selected?.investigation_id : traceInvestigationId);
  }

  if (!actor) {
    if (publicView === "landing") {
      return (
        <LandingView
          theme={theme}
          onToggleTheme={toggleTheme}
          onEnterDemo={handleEnterDemo}
          onSignIn={() => {
            setError(null);
            setPublicView("signin");
          }}
        />
      );
    }
    return (
      <AuthView
        theme={theme}
        onToggleTheme={toggleTheme}
        onBackToLanding={() => setPublicView("landing")}
        onEnterDemo={handleEnterDemo}
        onLogin={handleLogin}
        error={error}
      />
    );
  }

  const pendingCount = items.filter((i) => i.outcome === "REVIEW_REQUIRED").length;
  const sampleMode = api.isDemoActive();

  const sidebarContent = (
    <>
      <div className="flex h-[56px] shrink-0 items-center justify-between border-b border-border px-5">
        <VeridictLockup size={22} />
        <button
          onClick={() => setMobileNavOpen(false)}
          className="cursor-pointer text-muted-foreground hover:text-foreground lg:hidden"
          aria-label="Close navigation"
        >
          <X className="size-4" />
        </button>
      </div>

      <nav className="flex-1 space-y-1 overflow-y-auto p-3.5">
        <div className="micro-label px-2.5 pb-2 pt-2">Workspace</div>
        <button
          className="nav-item"
          data-active={view === "list" || view === "detail" || view === "trace"}
          onClick={() => navigate("list")}
        >
          <ListChecks className="size-4 shrink-0" />
          <span className="truncate">Investigations</span>
          <span className="mono ml-auto text-[11px] text-muted-foreground">
            {items.length}
          </span>
        </button>

        <button
          className="nav-item"
          data-active={view === "queue"}
          onClick={() => navigate("queue")}
        >
          <CheckSquare className="size-4 shrink-0" />
          <span className="truncate">Approvals</span>
          {pendingCount > 0 && (
            <span className="mono ml-auto rounded-[4px] bg-warning/15 px-1.5 py-0.5 text-[10px] font-medium leading-none text-warning">
              {pendingCount}
            </span>
          )}
        </button>

        <div className="micro-label px-2.5 pb-2 pt-6">Governance</div>
        <button
          className="nav-item"
          data-active={view === "system"}
          onClick={() => navigate("system")}
        >
          <Activity className="size-4 shrink-0" />
          <span className="truncate">Audit &amp; System</span>
        </button>

        <button className="nav-item" onClick={handleLogout}>
          <ExternalLink className="size-4 shrink-0" />
          <span className="truncate">Public Site</span>
        </button>
      </nav>

      <div className="border-t border-border p-4">
        <div className="flex items-center gap-2.5">
          <div className="mono flex size-8 shrink-0 items-center justify-center rounded-full bg-secondary text-[11px] font-semibold uppercase text-foreground">
            {(actor.username || actor.actor_id).slice(0, 2)}
          </div>
          <div className="min-w-0 flex-1">
            <div className="truncate text-[13px] font-medium text-foreground">
              {actor.username || actor.actor_id}
            </div>
            <div className="truncate text-[11px] capitalize text-muted-foreground">
              {actor.role}
            </div>
          </div>
        </div>
        <Button
          variant="ghost"
          size="sm"
          className="mt-3 w-full justify-start px-2"
          onClick={handleLogout}
        >
          <LogOut className="size-3.5" />
          Sign out
        </Button>
      </div>
    </>
  );

  return (
    <div className="app-shell">
      {/* Desktop persistent sidebar */}
      <aside className="rail hidden lg:flex">{sidebarContent}</aside>

      {/* Mobile slide-over sidebar */}
      {mobileNavOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <aside className="flex h-full w-[260px] flex-col border-r border-border bg-card drawer-in">
            {sidebarContent}
          </aside>
          <button
            className="flex-1 bg-black/40"
            aria-label="Close navigation overlay"
            onClick={() => setMobileNavOpen(false)}
          />
        </div>
      )}

      {/* Main area */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Aligned 56px contextual breadcrumb topbar */}
        <header className="command-bar">
          <Button
            variant="ghost"
            size="icon"
            className="lg:hidden"
            onClick={() => setMobileNavOpen(true)}
            aria-label="Open navigation"
          >
            <Menu />
          </Button>

          <nav className="flex min-w-0 items-center gap-1.5 text-[12.5px] text-muted-foreground">
            <button
              onClick={() => navigate("list")}
              className="shrink-0 cursor-pointer hover:text-foreground"
            >
              Workspace
            </button>
            <ChevronRight className="size-3.5 shrink-0 opacity-50" />
            {view === "list" && (
              <span className="truncate font-medium text-foreground">
                Investigations
              </span>
            )}
            {view === "queue" && (
              <span className="truncate font-medium text-foreground">
                Approvals
              </span>
            )}
            {view === "system" && (
              <span className="truncate font-medium text-foreground">
                Audit &amp; System
              </span>
            )}
            {view === "detail" && selected && (
              <>
                <button
                  onClick={() => navigate("list")}
                  className="hidden shrink-0 cursor-pointer hover:text-foreground sm:inline"
                >
                  Investigations
                </button>
                <ChevronRight className="hidden size-3.5 shrink-0 opacity-50 sm:inline" />
                <span className="mono truncate font-medium text-foreground">
                  {selected.investigation_id}
                </span>
              </>
            )}
            {view === "trace" && traceInvestigationId && (
              <>
                <button
                  onClick={() => navigate("detail")}
                  className="hidden shrink-0 cursor-pointer hover:text-foreground sm:inline"
                >
                  Case Review
                </button>
                <ChevronRight className="hidden size-3.5 shrink-0 opacity-50 sm:inline" />
                <span className="truncate font-medium text-foreground">
                  Execution Trace
                </span>
              </>
            )}
          </nav>

          <div className="ml-auto flex shrink-0 items-center gap-2">
            <button
              type="button"
              onClick={() => setPaletteOpen(true)}
              className="hidden cursor-pointer items-center gap-2 rounded-[6px] border border-border bg-background px-2.5 py-1 text-[12px] text-muted-foreground transition-colors duration-[150ms] hover:border-border-strong hover:text-foreground md:inline-flex"
              aria-label="Open command menu"
            >
              <Search className="size-3.5" />
              <span>Jump</span>
              <kbd className="mono rounded-[3px] border border-border bg-card px-1 text-[10px]">
                ⌘K
              </kbd>
            </button>
            {sampleMode && (
              <span className="hidden rounded-[5px] bg-secondary px-2 py-1 text-[11px] font-medium text-muted-foreground sm:inline-flex">
                Sample data
              </span>
            )}
            <NotificationsBell onSelectCase={handleSelect} />
            <Button
              variant="ghost"
              size="icon"
              onClick={refreshAll}
              aria-label="Refresh data"
              title="Refresh"
            >
              <RefreshCw />
            </Button>
            <Button
              variant="ghost"
              size="icon"
              onClick={toggleTheme}
              aria-label="Toggle theme"
              title={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
            >
              {theme === "dark" ? <Sun /> : <Moon />}
            </Button>
          </div>
        </header>

        {(Object.keys(panelErrors).length > 0 || error) && (
          <div className="mx-auto w-full max-w-[1440px] space-y-2 px-6 pt-6 lg:px-9">
            {Object.keys(panelErrors).length > 0 && (
              <Alert variant="destructive">
                <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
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
              <Alert variant="destructive">
                <AlertDescription>{error}</AlertDescription>
              </Alert>
            )}
          </div>
        )}

        {showCreate && view === "list" && (
          <div className="mx-auto w-full max-w-[1440px] px-6 pt-6 lg:px-9">
            <form
              onSubmit={handleCreateInvestigation}
              className="flex flex-col gap-4 border-b border-border pb-6 sm:flex-row sm:items-end"
            >
              <div className="flex-1 space-y-1.5">
                <label htmlFor="new-headline" className="micro-label block">
                  Market event headline
                </label>
                <Input
                  id="new-headline"
                  value={headline}
                  onChange={(e) => setHeadline(e.target.value)}
                  maxLength={500}
                  required
                />
              </div>
              <div className="flex gap-2">
                <Button type="submit" size="sm" disabled={actor.role === "viewer"}>
                  Run investigation
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setShowCreate(false)}
                >
                  Cancel
                </Button>
              </div>
            </form>
          </div>
        )}

        <main className="flex-1 motion-view" key={view}>
          {view === "list" && (
            <InvestigationsView
              actor={actor}
              items={items}
              audit={audit}
              status={status}
              searchQuery={searchQuery}
              onSearchChange={setSearchQuery}
              onSelect={handleSelect}
              onCreateNew={() => setShowCreate((s) => !s)}
            />
          )}

          {view === "queue" && (
            <ApproverQueueView
              actor={actor}
              items={items}
              onInspect={handleSelect}
              onBulkDecision={handleBulkDecision}
            />
          )}

          {view === "detail" && selected && (
            <InvestigationDetailView
              actor={actor}
              investigation={selected}
              onBack={() => navigate("list")}
              onApproval={handleApproval}
              onReplay={handleReplay}
              onShowTrace={() => {
                setTraceInvestigationId(selected.investigation_id);
                navigate("trace");
              }}
            />
          )}

          {view === "trace" && traceInvestigationId && (
            <TraceView
              investigationId={traceInvestigationId}
              onBack={() => navigate("detail")}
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

        <footer className="legal-footer">
          <span className="truncate">{DISCLAIMER}</span>
          <span className="shrink-0 font-medium">{BRAND}</span>
        </footer>
      </div>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        items={items}
        theme={theme}
        canCreate={actor.role !== "viewer"}
        onNavigate={(v) => navigate(v)}
        onSelectCase={handleSelect}
        onCreateNew={() => {
          navigate("list");
          setShowCreate(true);
        }}
        onToggleTheme={toggleTheme}
      />
    </div>
  );
}
