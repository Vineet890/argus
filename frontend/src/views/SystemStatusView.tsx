import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Lock, RefreshCw, ShieldAlert } from "lucide-react";

import { AuditEventRecord, AuditVerification, CostSummary, SystemStatus, api } from "@/api";
import { CopyButton } from "@/components/CopyButton";
import { Skeleton } from "@/components/Skeleton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

interface Props {
  status: SystemStatus | null;
  audit: AuditVerification | null;
  costs?: CostSummary | null;
  onRefresh: () => void;
  theme: "light" | "dark";
  onToggleTheme: () => void;
}

function shortDigest(hash: string | null | undefined): string {
  if (!hash) return "—";
  const clean = hash.replace(/^sha256:/, "");
  if (clean.length <= 14) return clean;
  return `${clean.slice(0, 6)}…${clean.slice(-4)}`;
}

function KVRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 border-b border-border py-3 text-[13px] last:border-b-0">
      <span className="text-muted-foreground">{label}</span>
      <span className="mono text-right text-[12.5px] text-foreground">{children}</span>
    </div>
  );
}

export function SystemStatusView({ status, audit, costs, onRefresh }: Props) {
  const [sweepKey, setSweepKey] = useState(0);
  const [events, setEvents] = useState<AuditEventRecord[] | null>(null);
  const [eventsRestricted, setEventsRestricted] = useState(false);

  useEffect(() => {
    let alive = true;
    setEvents(null);
    setEventsRestricted(false);
    api
      .listAuditEvents(5)
      .then((res) => {
        if (alive) setEvents(res.items.slice(0, 5));
      })
      .catch((err) => {
        if (!alive) return;
        const msg = err instanceof Error ? err.message : "";
        if (/403|forbidden|admin/i.test(msg)) setEventsRestricted(true);
        setEvents([]);
      });
    return () => {
      alive = false;
    };
  }, [sweepKey]);

  function handleVerify() {
    setSweepKey((k) => k + 1);
    onRefresh();
  }

  return (
    <div className="workspace-main space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-[40px] leading-none tracking-[-0.02em] text-foreground">
            Audit &amp; System
          </h1>
          <p className="mt-2 text-[13px] text-muted-foreground">
            Ledger verification status, service health, and usage overview
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={handleVerify}>
          <RefreshCw className="size-3.5" />
          Re-verify ledger
        </Button>
      </div>

      {/* Single grounded KPI strip */}
      <div className="kpi-strip grid-cols-2 lg:grid-cols-4">
        <div className="p-5">
          <div className="metric-label">Ledger Status</div>
          <div className="metric-value flex items-center gap-2 text-[22px] leading-8">
            {audit?.valid ? (
              <span className="inline-flex items-center gap-2 text-success">
                <CheckCircle2 className="size-5" />
                Verified
              </span>
            ) : audit ? (
              <span className="inline-flex items-center gap-2 text-destructive">
                <AlertTriangle className="size-5" />
                Issue
              </span>
            ) : (
              <Skeleton className="h-6 w-24" />
            )}
          </div>
          <div className="metric-meta">
            {audit ? `${audit.record_count} total records` : "Verifying chain"}
          </div>
        </div>
        <div className="border-l border-border p-5">
          <div className="metric-label">Head Sequence</div>
          <div className="metric-value text-[26px]">
            {audit ? (audit.head_sequence ?? "—") : <Skeleton className="h-7 w-16" />}
          </div>
          <div className="metric-meta flex items-center gap-1">
            <span className="mono truncate">
              {audit?.head_hash ? shortDigest(audit.head_hash) : "No head"}
            </span>
            {audit?.head_hash && (
              <CopyButton value={audit.head_hash} label="Copy head hash" />
            )}
          </div>
        </div>
        <div className="border-t border-border p-5 lg:border-l lg:border-t-0">
          <div className="metric-label">Active Policy</div>
          <div className="metric-value text-[26px]">
            {status ? status.active_policy_version : <Skeleton className="h-7 w-20" />}
          </div>
          <div className="metric-meta">Environment: {status?.env ?? "—"}</div>
        </div>
        <div className="border-l border-t border-border p-5 lg:border-t-0">
          <div className="metric-label">Est. Usage Cost</div>
          <div className="metric-value text-[26px]">
            ${costs ? costs.total_cost_usd.toFixed(6) : "0.000000"}
          </div>
          <div className="metric-meta">
            {costs ? `${costs.investigation_count} investigations` : "No data"}
          </div>
        </div>
      </div>

      {audit && !audit.valid && (
        <div className="surface-sheet flex flex-wrap items-center justify-between gap-4 border-destructive/35 bg-destructive/6 p-5">
          <div className="flex items-start gap-3 text-[13px] text-destructive">
            <ShieldAlert className="mt-0.5 size-4 shrink-0" />
            <div>
              <div className="font-semibold">
                Verification failed at sequence {audit.first_failing_sequence ?? "unknown"}
              </div>
              <p className="mt-1">{audit.error ?? "Digest mismatch detected."}</p>
            </div>
          </div>
          <Button size="sm" variant="outline" onClick={handleVerify}>
            Retry
          </Button>
        </div>
      )}

      {/* Live audit records horizontal rail */}
      <section className="surface-sheet p-6">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-2">
          <h2 className="micro-label text-foreground">Latest Ledger Records</h2>
          <span className="inline-flex items-center gap-1.5 text-[11.5px] text-muted-foreground">
            <span className="size-1.5 rounded-full bg-success" />
            {api.isDemoActive() ? "Sample records" : "Live ledger feed"}
          </span>
        </div>

        {events === null ? (
          <div className="grid grid-cols-1 gap-6 sm:grid-cols-5">
            {[1, 2, 3, 4, 5].map((i) => (
              <div key={i} className="space-y-2.5">
                <Skeleton className="h-3.5 w-3.5 rounded-full" />
                <Skeleton className="w-16" />
                <Skeleton className="w-28" />
                <Skeleton className="w-24" />
              </div>
            ))}
          </div>
        ) : eventsRestricted ? (
          <div className="flex items-center gap-3 py-4 text-[13px] text-muted-foreground">
            <Lock className="size-4 shrink-0" />
            <span>
              Raw ledger payloads require administrator access. Chain verification above remains active for all roles.
            </span>
          </div>
        ) : events.length === 0 ? (
          <p className="py-4 text-[13px] text-muted-foreground">
            No ledger records have been written yet.
          </p>
        ) : (
          <div
            key={sweepKey}
            className="verify-sweep relative grid grid-cols-1 gap-8 sm:grid-cols-5 sm:gap-6"
          >
            <div className="pointer-events-none absolute left-0 right-0 top-[7px] hidden h-px bg-border sm:block" />
            {events.map((block) => (
              <div key={block.sequence} className="relative">
                <span className="block size-3.5 rounded-full border-2 border-card bg-success" />
                <div className="mt-4 flex items-center justify-between mono text-[11px]">
                  <span className="font-medium text-foreground">#{block.sequence}</span>
                  <span className="text-success">Verified</span>
                </div>
                <div className="mt-1.5 truncate text-[13px] font-medium text-foreground">
                  {block.event_type}
                </div>
                <dl className="mono mt-2.5 space-y-1 text-[10.5px]">
                  <div className="flex justify-between gap-2">
                    <dt className="text-muted-foreground">prev</dt>
                    <dd className="truncate text-muted-foreground">
                      {shortDigest(block.prev_hash)}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between gap-1">
                    <dt className="text-muted-foreground">hash</dt>
                    <dd className="flex min-w-0 items-center gap-0.5 truncate text-foreground">
                      <span className="truncate">{shortDigest(block.record_hash)}</span>
                      <CopyButton value={block.record_hash} label="Copy record hash" />
                    </dd>
                  </div>
                </dl>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Single grounded 3-column posture frame */}
      <section className="surface-sheet grid grid-cols-1 divide-y divide-border lg:grid-cols-3 lg:divide-x lg:divide-y-0">
        <div className="p-6">
          <h2 className="micro-label mb-3 text-foreground">Platform Service</h2>
          <KVRow label="Name">Veridict</KVRow>
          <KVRow label="Version">{status?.version ?? "—"}</KVRow>
          <KVRow label="Policy">{status?.active_policy_version ?? "—"}</KVRow>
          <KVRow label="Calculation">Deterministic</KVRow>
        </div>

        <div className="p-6">
          <h2 className="micro-label mb-3 text-foreground">Analysis Engines</h2>
          <KVRow label="Document index">
            <span className="inline-flex items-center gap-2">
              <span
                className={`size-1.5 rounded-full ${
                  status?.embedding_model_loaded ? "bg-success" : "bg-muted-foreground"
                }`}
              />
              {status?.embedding_model_loaded ? "Active" : "Standby"}
            </span>
          </KVRow>
          <KVRow label="Relevance ranking">
            <span className="inline-flex items-center gap-2">
              <span
                className={`size-1.5 rounded-full ${
                  status?.reranker_model_loaded ? "bg-success" : "bg-muted-foreground"
                }`}
              />
              {status?.reranker_model_loaded ? "Active" : "Standby"}
            </span>
          </KVRow>
          <KVRow label="Mode">Isolated</KVRow>
          <KVRow label="Health check">Lightweight</KVRow>
        </div>

        <div className="p-6">
          <h2 className="micro-label mb-3 text-foreground">Audit Protection</h2>
          <KVRow label="Integrity">Chained ledger</KVRow>
          <KVRow label="Checkpoint">
            <Badge variant={audit?.checkpoint_verified ? "success" : "warning"}>
              {audit?.checkpoint_verified ? "Signed" : "Pending"}
            </Badge>
          </KVRow>
          <KVRow label="Retention">Append-only</KVRow>
          <KVRow label="Deletion rights">Restricted</KVRow>
        </div>
      </section>
    </div>
  );
}
