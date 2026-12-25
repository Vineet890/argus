import { FormEvent, useEffect, useMemo, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ExternalLink,
  Plus,
  Search,
  Trash2,
} from "lucide-react";

import {
  Actor,
  AuditVerification,
  Filing,
  InvestigationRecord,
  SystemStatus,
  WatchlistEntry,
  api,
  isSafeHttpUrl,
} from "@/api";
import { FlagBadge, OutcomeBadge } from "@/components/OutcomeBadge";
import {
  SEVERITY_META,
  SeverityChip,
  SeverityCode,
  deriveSeverity,
} from "@/components/SeverityBar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

interface Props {
  actor: Actor;
  items: InvestigationRecord[];
  audit: AuditVerification | null;
  status: SystemStatus | null;
  searchQuery: string;
  onSearchChange: (q: string) => void;
  onSelect: (id: string) => void;
  onCreateNew: () => void;
}

type SortKey = "severity" | "headline" | "loss" | "outcome" | "created";
type ViewFilter = "all" | "pending" | "s2plus" | "abstain" | "security";

const VIEW_TABS: Array<{ id: ViewFilter; label: string }> = [
  { id: "all", label: "All" },
  { id: "pending", label: "In review" },
  { id: "s2plus", label: "Elevated" },
  { id: "abstain", label: "Abstained" },
  { id: "security", label: "Blocked input" },
];

export function InvestigationsView({
  actor,
  items,
  audit,
  status,
  searchQuery,
  onSearchChange,
  onSelect,
  onCreateNew,
}: Props) {
  const [sortKey, setSortKey] = useState<SortKey>("created");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [activeFilter, setActiveFilter] = useState<ViewFilter>("all");

  const [watchlist, setWatchlist] = useState<WatchlistEntry[]>([]);
  const [newTicker, setNewTicker] = useState("");
  const [wlError, setWlError] = useState<string | null>(null);
  const [latestFilings, setLatestFilings] = useState<Filing[]>([]);

  useEffect(() => {
    api
      .listWatchlist()
      .then((r) => setWatchlist(r.items))
      .catch(() => setWatchlist([]));
  }, []);

  useEffect(() => {
    const tickers =
      watchlist.length > 0
        ? watchlist.slice(0, 3).map((w) => w.issuer_ticker)
        : ["AAPL", "NVDA", "TSLA"];
    Promise.allSettled(tickers.map((t) => api.issuerFilings(t))).then((results) => {
      const merged: Filing[] = [];
      for (const r of results) {
        if (r.status === "fulfilled") merged.push(...r.value.filings);
      }
      merged.sort((a, b) => (b.published_at ?? "").localeCompare(a.published_at ?? ""));
      setLatestFilings(merged.slice(0, 4));
    });
  }, [watchlist]);

  async function handleAddWatch(e: FormEvent) {
    e.preventDefault();
    const cleaned = newTicker.trim().toUpperCase();
    if (!/^[A-Z.]{1,10}$/.test(cleaned)) {
      setWlError("Use a valid ticker symbol.");
      return;
    }
    setWlError(null);
    try {
      const added = await api.addWatchlist(cleaned);
      setWatchlist((prev) => [
        added,
        ...prev.filter((w) => w.issuer_ticker !== added.issuer_ticker),
      ]);
      setNewTicker("");
    } catch (err) {
      setWlError(err instanceof Error ? err.message : "Failed to add ticker");
    }
  }

  async function handleRemoveWatch(id: string) {
    try {
      await api.removeWatchlist(id);
      setWatchlist((prev) => prev.filter((w) => w.id !== id));
    } catch {
      setWlError("Unable to remove ticker.");
    }
  }

  function toggleSort(key: SortKey) {
    if (sortKey === key) setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    else {
      setSortKey(key);
      setSortDir(key === "headline" || key === "outcome" ? "asc" : "desc");
    }
  }

  const enriched = useMemo(
    () =>
      items.map((item) => ({
        item,
        sev: deriveSeverity(item),
        lossNum: Number.parseFloat(item.expected_loss) || 0,
      })),
    [items]
  );

  const filtered = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return enriched
      .filter(({ item, sev }) => {
        if (activeFilter === "pending" && item.outcome !== "REVIEW_REQUIRED") return false;
        if (activeFilter === "s2plus" && sev !== "S2" && sev !== "S3") return false;
        if (activeFilter === "abstain" && !item.model_abstained) return false;
        if (
          activeFilter === "security" &&
          !item.policy_flags.some((f) => /INJECTION|SECURITY|BREACH/i.test(f))
        ) {
          return false;
        }
        if (!q) return true;
        return (
          item.headline.toLowerCase().includes(q) ||
          item.investigation_id.toLowerCase().includes(q) ||
          item.affected_tickers.some((t) => t.toLowerCase().includes(q)) ||
          item.outcome.toLowerCase().includes(q)
        );
      })
      .sort((a, b) => {
        let cmp = 0;
        if (sortKey === "severity") cmp = SEVERITY_META[a.sev].rank - SEVERITY_META[b.sev].rank;
        else if (sortKey === "headline") cmp = a.item.headline.localeCompare(b.item.headline);
        else if (sortKey === "loss") cmp = a.lossNum - b.lossNum;
        else if (sortKey === "outcome") cmp = a.item.outcome.localeCompare(b.item.outcome);
        else cmp = a.item.created_at.localeCompare(b.item.created_at);
        return sortDir === "asc" ? cmp : -cmp;
      });
  }, [enriched, activeFilter, searchQuery, sortKey, sortDir]);

  const totalCount = items.length;
  const pendingCount = items.filter((i) => i.outcome === "REVIEW_REQUIRED").length;
  const abstainCount = items.filter((i) => i.model_abstained).length;
  const totalLoss = enriched.reduce((sum, e) => sum + e.lossNum, 0);

  const lossBySev = (["S3", "S2", "S1", "S0"] as SeverityCode[]).map((code) => ({
    code,
    amount: enriched.filter((e) => e.sev === code).reduce((s, e) => s + e.lossNum, 0),
    count: enriched.filter((e) => e.sev === code).length,
  }));
  const maxSevLoss = Math.max(...lossBySev.map((d) => d.amount), 1);

  const sortIcon = (key: SortKey) => {
    if (sortKey !== key) return null;
    return sortDir === "asc" ? (
      <ArrowUp className="inline size-3 text-foreground" />
    ) : (
      <ArrowDown className="inline size-3 text-foreground" />
    );
  };

  return (
    <div className="workspace-main space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-[40px] leading-none tracking-[-0.02em] text-foreground">
            Investigations
          </h1>
          <p className="mt-2 text-[13px] text-muted-foreground">
            {filtered.length} of {totalCount} records · Policy{" "}
            {status?.active_policy_version ?? "v1.2.0"}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="relative w-64">
            <Search className="pointer-events-none absolute left-3 top-2.5 size-4 text-muted-foreground" />
            <Input
              value={searchQuery}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Search headline or issuer…"
              className="pl-9"
              aria-label="Filter investigations"
            />
          </div>
          <Button onClick={onCreateNew} disabled={actor.role === "viewer"}>
            <Plus className="size-3.5" />
            New investigation
          </Button>
        </div>
      </div>

      {/* Single grounded KPI strip */}
      <div className="kpi-strip grid-cols-2 lg:grid-cols-4">
        <div className="p-5">
          <div className="metric-label">In Review</div>
          <div className="metric-value text-[26px]">{pendingCount}</div>
          <div className="metric-meta">
            {totalCount ? `${pendingCount} of ${totalCount} records` : "No records"}
          </div>
        </div>
        <div className="border-l border-border p-5">
          <div className="metric-label">Estimated Exposure</div>
          <div className="metric-value text-[26px]">${totalLoss.toFixed(2)}</div>
          <div className="metric-meta">
            Across {totalCount} tracked record{totalCount === 1 ? "" : "s"}
          </div>
        </div>
        <div className="border-t border-border p-5 lg:border-l lg:border-t-0">
          <div className="metric-label">Abstained</div>
          <div className="metric-value text-[26px]">{abstainCount}</div>
          <div className="metric-meta">
            {totalCount ? `${abstainCount} held automatically` : "No records"}
          </div>
        </div>
        <div className="border-l border-t border-border p-5 lg:border-t-0">
          <div className="metric-label">Ledger Integrity</div>
          <div className="metric-value text-[26px]">
            {audit ? (audit.valid ? "Verified" : "Issue") : "—"}
          </div>
          <div className="metric-meta">
            {audit ? `${audit.record_count} chained records` : "Checking…"}
          </div>
        </div>
      </div>

      {/* ROW 2 — Balanced equal-height split (ZERO dead space under table!) */}
      <div className="grid grid-cols-1 items-stretch gap-6 xl:grid-cols-12">
        {/* Left: Table Sheet */}
        <section className="surface-sheet flex flex-col overflow-hidden xl:col-span-8">
          <div className="flex items-center justify-between gap-4 border-b border-border px-5">
            <div className="flex items-center gap-5 overflow-x-auto">
              {VIEW_TABS.map((t) => {
                const active = activeFilter === t.id;
                return (
                  <button
                    key={t.id}
                    onClick={() => setActiveFilter(t.id)}
                    className={`relative cursor-pointer whitespace-nowrap py-3.5 text-[12.5px] font-medium transition-colors duration-[150ms] ${
                      active
                        ? "text-foreground"
                        : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {t.label}
                    {active && (
                      <span className="absolute inset-x-0 bottom-0 h-[2px] bg-foreground" />
                    )}
                  </button>
                );
              })}
            </div>
            <span className="mono hidden shrink-0 text-[11px] text-muted-foreground sm:inline">
              {filtered.length} shown
            </span>
          </div>

          {filtered.length === 0 ? (
            <div className="flex flex-1 flex-col items-center justify-center px-6 py-16 text-center">
              <p className="text-[14px] font-medium text-foreground">
                No matching investigations
              </p>
              <p className="mt-1.5 text-[13px] text-muted-foreground">
                Try clearing your filters or run a new event investigation.
              </p>
              {(activeFilter !== "all" || searchQuery) && (
                <Button
                  variant="outline"
                  size="sm"
                  className="mt-4"
                  onClick={() => {
                    setActiveFilter("all");
                    onSearchChange("");
                  }}
                >
                  Clear filters
                </Button>
              )}
            </div>
          ) : (
            <div className="flex-1 overflow-x-auto">
              <table className="data-table min-w-[660px]">
                <thead>
                  <tr>
                    <th className="w-[84px]">
                      <button
                        className="inline-flex cursor-pointer items-center gap-1 uppercase"
                        onClick={() => toggleSort("severity")}
                      >
                        Level {sortIcon("severity")}
                      </button>
                    </th>
                    <th>
                      <button
                        className="inline-flex cursor-pointer items-center gap-1 uppercase"
                        onClick={() => toggleSort("headline")}
                      >
                        Investigation {sortIcon("headline")}
                      </button>
                    </th>
                    <th className="w-[82px]">Issuer</th>
                    <th className="w-[116px]">
                      <button
                        className="inline-flex cursor-pointer items-center gap-1 uppercase"
                        onClick={() => toggleSort("outcome")}
                      >
                        Status {sortIcon("outcome")}
                      </button>
                    </th>
                    <th className="w-[112px] text-right">
                      <button
                        className="ml-auto inline-flex cursor-pointer items-center gap-1 uppercase"
                        onClick={() => toggleSort("loss")}
                      >
                        Exposure {sortIcon("loss")}
                      </button>
                    </th>
                    <th className="w-[106px] text-right">
                      <button
                        className="ml-auto inline-flex cursor-pointer items-center gap-1 uppercase"
                        onClick={() => toggleSort("created")}
                      >
                        Date {sortIcon("created")}
                      </button>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map(({ item, sev }, idx) => (
                    <tr
                      key={item.investigation_id || `row-${idx}`}
                      className="cursor-pointer"
                      onClick={() => onSelect(item.investigation_id)}
                    >
                      <td>
                        <SeverityChip code={sev} />
                      </td>
                      <td className="max-w-[300px]">
                        <div className="line-clamp-1 font-medium text-foreground">
                          {item.headline}
                        </div>
                        <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                          <span className="mono">{item.investigation_id}</span>
                          {item.policy_flags.slice(0, 1).map((f) => (
                            <FlagBadge key={f} label={f} />
                          ))}
                        </div>
                      </td>
                      <td>
                        {item.affected_tickers[0] ? (
                          <Badge variant="outline" className="mono">
                            {item.affected_tickers[0]}
                          </Badge>
                        ) : (
                          <span className="mono text-[11px] text-muted-foreground">—</span>
                        )}
                      </td>
                      <td>
                        <OutcomeBadge outcome={item.outcome} />
                      </td>
                      <td className="num">
                        <div className="font-medium text-foreground">
                          ${item.expected_loss}
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          {item.loss_pct_of_portfolio}%
                        </div>
                      </td>
                      <td className="num text-[12px] text-muted-foreground">
                        {item.created_at.slice(0, 10)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Right: Matching-height grounded panel (Watchlist + Exposure by Severity) */}
        <aside className="surface-sheet flex flex-col divide-y divide-border xl:col-span-4">
          <div className="p-5">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="micro-label text-foreground">Watchlist</h2>
              <span className="mono text-[11px] text-muted-foreground">
                {watchlist.length} issuers
              </span>
            </div>
            <form onSubmit={handleAddWatch} className="flex gap-2">
              <Input
                value={newTicker}
                onChange={(e) => setNewTicker(e.target.value)}
                placeholder="Add ticker (e.g. NVDA)"
                className="h-8 mono uppercase text-[12px]"
                aria-label="Add issuer ticker to watchlist"
              />
              <Button type="submit" size="sm" variant="outline" className="px-2.5">
                <Plus className="size-3.5" />
              </Button>
            </form>
            {wlError && <p className="mt-2 text-[11.5px] text-destructive">{wlError}</p>}
            <ul className="mt-3 divide-y divide-border">
              {watchlist.length === 0 ? (
                <li className="py-2 text-[12.5px] text-muted-foreground">
                  No issuers watched yet.
                </li>
              ) : (
                watchlist.slice(0, 5).map((w) => (
                  <li key={w.id} className="flex items-center justify-between py-2.5">
                    <button
                      className="mono cursor-pointer text-[12.5px] font-medium text-foreground hover:text-signal"
                      onClick={() => onSearchChange(w.issuer_ticker)}
                    >
                      {w.issuer_ticker}
                    </button>
                    <button
                      onClick={() => handleRemoveWatch(w.id)}
                      className="cursor-pointer text-muted-foreground hover:text-destructive"
                      aria-label={`Remove ${w.issuer_ticker}`}
                    >
                      <Trash2 className="size-3.5" />
                    </button>
                  </li>
                ))
              )}
            </ul>
          </div>

          <div className="p-5 space-y-6">
            <div>
              <h2 className="micro-label mb-3.5 text-foreground">
                Exposure by Severity
              </h2>
              <div className="space-y-3">
                {lossBySev.map((d) => {
                  const meta = SEVERITY_META[d.code];
                  const pct = Math.max(d.amount > 0 ? 5 : 0, (d.amount / maxSevLoss) * 100);
                  return (
                    <div key={d.code} className="space-y-1.5">
                      <div className="flex items-center justify-between text-[12px] mono">
                        <span className="text-muted-foreground">
                          {d.code} · {meta.label} ({d.count})
                        </span>
                        <span className="font-medium text-foreground">
                          ${d.amount.toFixed(2)}
                        </span>
                      </div>
                      <div className="h-[3px] w-full rounded-full bg-secondary">
                        <div
                          className="h-full rounded-full"
                          style={{ width: `${pct}%`, background: meta.cssVar }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="border-t border-border pt-5">
              <h2 className="micro-label mb-3 text-foreground">By Status</h2>
              <div className="grid grid-cols-2 gap-x-4 gap-y-2.5 text-[12px]">
                {[
                  { label: "In review", count: pendingCount, cls: "text-signal" },
                  {
                    label: "Approved",
                    count: items.filter((i) => i.outcome === "APPROVED").length,
                    cls: "text-success",
                  },
                  {
                    label: "Rejected",
                    count: items.filter((i) => i.outcome === "REJECTED").length,
                    cls: "text-destructive",
                  },
                  { label: "Abstained", count: abstainCount, cls: "text-muted-foreground" },
                ].map((s) => (
                  <div key={s.label} className="flex items-center justify-between">
                    <span className={s.cls}>{s.label}</span>
                    <span className="mono font-medium text-foreground">{s.count}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </aside>
      </div>

      {/* ROW 3 — Balanced full-width lower band (Filings + Live Pipeline Status) */}
      <div className="grid grid-cols-1 items-stretch gap-6 lg:grid-cols-12">
        <section className="surface-sheet p-5 lg:col-span-7">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="micro-label text-foreground">Latest Indexed Filings</h2>
            <span className="mono text-[11px] text-muted-foreground">
              Primary disclosures
            </span>
          </div>
          {latestFilings.length === 0 ? (
            <p className="py-4 text-[12.5px] text-muted-foreground">
              No indexed filings available for the current watchlist.
            </p>
          ) : (
            <div className="grid grid-cols-1 gap-x-8 border-t border-border sm:grid-cols-2">
              {latestFilings.map((f, idx) => (
                <div
                  key={f.source_id}
                  className={`py-3.5 ${idx >= 2 ? "border-t border-border" : idx === 1 ? "border-t border-border sm:border-t-0" : ""}`}
                >
                  <div className="flex items-center justify-between gap-2 text-[11px] mono">
                    <span className="font-semibold text-foreground">
                      {f.form ?? "SEC"}
                    </span>
                    <span className="text-muted-foreground">
                      {(f.published_at ?? "").slice(0, 10)}
                    </span>
                  </div>
                  <div className="mt-1 line-clamp-1 text-[12.5px] text-foreground">
                    {f.title}
                  </div>
                  {isSafeHttpUrl(f.url) && (
                    <a
                      href={f.url!}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="mono mt-1.5 inline-flex items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground"
                    >
                      {f.accession ?? "View archive"} <ExternalLink className="size-3" />
                    </a>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="surface-sheet flex flex-col justify-between p-5 lg:col-span-5">
          <div>
            <div className="mb-3 flex items-center justify-between">
              <h2 className="micro-label text-foreground">Control Plane Telemetry</h2>
              <span className="inline-flex items-center gap-1.5 text-[11px] text-success">
                <span className="pulse-dot size-1.5 rounded-full bg-success" />
                Operational
              </span>
            </div>
            <div className="divide-y divide-border text-[12.5px]">
              <div className="flex items-center justify-between py-2.5">
                <span className="text-muted-foreground">Filing feed</span>
                <span className="mono text-foreground">Indexed</span>
              </div>
              <div className="flex items-center justify-between py-2.5">
                <span className="text-muted-foreground">Evaluation policy</span>
                <span className="mono text-foreground">{status?.active_policy_version ?? "v1.2.0"}</span>
              </div>
              <div className="flex items-center justify-between py-2.5">
                <span className="text-muted-foreground">Audit ledger</span>
                <span className="mono text-foreground">
                  {audit?.valid ? `${audit.record_count} verified` : "Checking"}
                </span>
              </div>
            </div>
          </div>

          <div className="mt-4 border-t border-border pt-3.5">
            <div className="mono flex items-center justify-between text-[10.5px] tracking-[0.08em] text-muted-foreground">
              {["SIGNALS", "EVIDENCE", "POLICY", "LEDGER"].map((stage) => (
                <span key={stage} className="inline-flex items-center gap-1.5">
                  <span className="size-1.5 rounded-full bg-success" />
                  {stage}
                </span>
              ))}
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
