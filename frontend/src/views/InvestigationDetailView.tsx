import { useEffect, useState } from "react";
import { ArrowLeft, ExternalLink, RefreshCw } from "lucide-react";

import {
  Actor,
  Filing,
  InvestigationRecord,
  api,
  isSafeHttpUrl,
} from "@/api";
import { CaseFlowMini } from "@/components/CaseFlowMini";
import { CopyButton } from "@/components/CopyButton";
import { FlagBadge, OutcomeBadge } from "@/components/OutcomeBadge";
import { ReasonModal } from "@/components/ReasonModal";
import { SeverityChip, deriveSeverity } from "@/components/SeverityBar";
import { Skeleton } from "@/components/Skeleton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DEMO_ISSUER_META } from "@/demo_data";
import { TraceView } from "@/views/TraceView";

interface Props {
  actor: Actor;
  investigation: InvestigationRecord;
  onBack: () => void;
  onApproval: (
    decision: "approve" | "reject" | "request_more_evidence",
    reason: string
  ) => void;
  onReplay: (mode: "exact" | "re_evaluate") => void;
  onShowTrace?: () => void;
}

type DetailTab = "evidence" | "approvals" | "replays" | "trace";

export function InvestigationDetailView({
  actor,
  investigation: inv,
  onBack,
  onApproval,
  onReplay,
}: Props) {
  const [tab, setTab] = useState<DetailTab>("evidence");
  const [filings, setFilings] = useState<Filing[] | null>(null);
  const [filingsError, setFilingsError] = useState<string | null>(null);
  const [modalDecision, setModalDecision] = useState<
    "approve" | "reject" | "request_more_evidence" | null
  >(null);

  const canApprove = actor.role === "approver" || actor.role === "admin";
  const canAct = actor.role !== "viewer";
  const primaryTicker = inv.affected_tickers[0] ?? null;
  const issuerMeta = primaryTicker ? DEMO_ISSUER_META[primaryTicker] : null;
  const sev = deriveSeverity(inv);

  useEffect(() => {
    if (!primaryTicker) {
      setFilings([]);
      setFilingsError(null);
      return;
    }
    setFilings(null);
    setFilingsError(null);
    api
      .issuerFilings(primaryTicker)
      .then((r) => setFilings(r.filings))
      .catch((e) => {
        setFilings([]);
        setFilingsError(e instanceof Error ? e.message : "Unable to load filings");
      });
  }, [primaryTicker]);

  function retryFilings() {
    if (!primaryTicker) return;
    setFilings(null);
    setFilingsError(null);
    api
      .issuerFilings(primaryTicker)
      .then((r) => setFilings(r.filings))
      .catch((e) => {
        setFilings([]);
        setFilingsError(e instanceof Error ? e.message : "Unable to load filings");
      });
  }

  return (
    <div className="workspace-main space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-5">
        <div className="min-w-0 flex-1 space-y-2.5">
          <div className="flex flex-wrap items-center gap-3 text-[12px] text-muted-foreground">
            <button
              onClick={onBack}
              className="inline-flex cursor-pointer items-center gap-1.5 font-medium hover:text-foreground"
            >
              <ArrowLeft className="size-3.5" />
              All investigations
            </button>
            <span className="inline-flex items-center gap-1 mono text-[11px]">
              {inv.investigation_id}
              <CopyButton value={inv.investigation_id} label="Copy case ID" />
            </span>
          </div>
          <h1 className="font-display text-[34px] leading-[1.06] tracking-[-0.02em] text-foreground sm:text-[38px]">
            {inv.headline}
          </h1>
          <div className="flex flex-wrap items-center gap-2">
            <SeverityChip code={sev} showLabel />
            <OutcomeBadge outcome={inv.outcome} />
            {inv.affected_tickers.map((t) => (
              <Badge key={t} variant="outline" className="mono">
                {t}
              </Badge>
            ))}
            {inv.fallback_used && <FlagBadge label="FALLBACK" />}
            {inv.policy_flags.map((f) => (
              <FlagBadge key={f} label={f} />
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 pt-1">
          <Button size="sm" variant="outline" disabled={!canAct} onClick={() => onReplay("exact")}>
            Exact replay
          </Button>
          <Button size="sm" variant="outline" disabled={!canAct} onClick={() => onReplay("re_evaluate")}>
            Re-evaluate
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={!canApprove}
            onClick={() => setModalDecision("request_more_evidence")}
          >
            Request evidence
          </Button>
          <Button
            size="sm"
            variant="destructive"
            disabled={!canApprove}
            onClick={() => setModalDecision("reject")}
          >
            Reject
          </Button>
          <Button size="sm" disabled={!canApprove} onClick={() => setModalDecision("approve")}>
            Approve
          </Button>
        </div>
      </div>

      {/* Crisp native lifecycle stepper */}
      <section className="surface-sheet overflow-hidden">
        <CaseFlowMini investigation={inv} />
      </section>

      {/* Single grounded KPI strip */}
      <div className="kpi-strip grid-cols-1 md:grid-cols-3">
        <div className="p-5">
          <div className="metric-label">Estimated Exposure</div>
          <div className="metric-value text-[26px]">${inv.expected_loss}</div>
          <div className="metric-meta">{inv.loss_pct_of_portfolio}% of portfolio value</div>
        </div>
        <div className="border-t border-border p-5 md:border-l md:border-t-0">
          <div className="metric-label">Assessment</div>
          <div className="metric-value text-[20px] leading-8">{inv.machine_outcome}</div>
          <div className="metric-meta">Entity status: {inv.resolution_status.toLowerCase()}</div>
        </div>
        <div className="border-t border-border p-5 md:border-l md:border-t-0">
          <div className="metric-label">Policy Version</div>
          <div className="metric-value text-[20px] leading-8">{inv.policy_version}</div>
          <div className="metric-meta">
            Owner {inv.owner_id} · {inv.created_at.slice(0, 10)}
          </div>
        </div>
      </div>

      {/* Balanced equal-height split (ZERO dead space) */}
      <div className="grid grid-cols-1 items-stretch gap-6 xl:grid-cols-12">
        <section className="surface-sheet flex flex-col overflow-hidden xl:col-span-8">
          {/* Underline tab bar */}
          <div className="flex items-center gap-6 overflow-x-auto border-b border-border px-6">
            {(
              [
                { id: "evidence", label: `Evidence (${inv.evidence.length})` },
                { id: "approvals", label: `Approvals (${inv.approvals.length})` },
                { id: "replays", label: `Replays (${inv.replays.length})` },
                { id: "trace", label: "Trace" },
              ] as const
            ).map((t) => {
              const active = tab === t.id;
              return (
                <button
                  key={t.id}
                  onClick={() => setTab(t.id)}
                  className={`relative cursor-pointer whitespace-nowrap py-3.5 text-[12.5px] font-medium transition-colors duration-[150ms] ${
                    active ? "text-foreground" : "text-muted-foreground hover:text-foreground"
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

          <div className="flex-1 px-6 py-5">
            {tab === "evidence" && (
              <div className="space-y-4">
                {inv.policy_reasons.length > 0 && (
                  <div className="rounded-[8px] border border-border bg-secondary/45 px-4 py-3">
                    <div className="micro-label mb-1.5 text-foreground">Policy Rationale</div>
                    <ul className="space-y-1 text-[12.5px] text-muted-foreground">
                      {inv.policy_reasons.map((r, i) => (
                        <li key={i} className="flex gap-2">
                          <span className="mono text-[11px] text-foreground">{i + 1}.</span>
                          <span>{r}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <div className="divide-y divide-border">
                  {inv.evidence.length === 0 ? (
                    <div className="py-6">
                      <p className="text-[14px] font-medium text-foreground">
                        No primary-source evidence attached
                      </p>
                      <p className="mt-2 text-[13px] text-muted-foreground">
                        {inv.resolution_status === "UNRESOLVED"
                          ? "No matching issuer record was found for this headline."
                          : inv.model_abstained
                            ? "This assessment was held back automatically before citing filings."
                            : "No filing excerpts met the relevance threshold."}
                      </p>
                    </div>
                  ) : (
                    inv.evidence.map((ev) => (
                      <article key={ev.evidence_id} className="py-4 first:pt-1 last:pb-1">
                        <div className="flex flex-wrap items-baseline justify-between gap-3">
                          <div>
                            <span className="mono text-[11px] text-muted-foreground">
                              {ev.evidence_id}
                            </span>
                            <h3 className="mt-1 text-[15px] font-semibold text-foreground">
                              {ev.title}
                            </h3>
                          </div>
                          {isSafeHttpUrl(ev.url) && (
                            <a
                              href={ev.url!}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex items-center gap-1.5 text-[12px] font-medium text-foreground hover:underline"
                            >
                              Source filing <ExternalLink className="size-3" />
                            </a>
                          )}
                        </div>
                        {(ev.section || ev.locator) && (
                          <p className="mt-1.5 text-[13px] text-muted-foreground">
                            {ev.section}
                            {ev.locator ? ` · ${ev.locator}` : ""}
                          </p>
                        )}
                        <div className="mono mt-2.5 flex flex-wrap items-center gap-x-5 gap-y-1 text-[11px] text-muted-foreground">
                          <span className="inline-flex items-center gap-1">
                            Digest{" "}
                            <span className="text-foreground">
                              {ev.content_hash ? `${ev.content_hash.slice(0, 20)}…` : "n/a"}
                            </span>
                            {ev.content_hash && (
                              <CopyButton value={ev.content_hash} label="Copy content digest" />
                            )}
                          </span>
                          {ev.rerank_score != null && (
                            <span>Relevance {ev.rerank_score.toFixed(3)}</span>
                          )}
                          {ev.chunk_id != null && <span>Section #{ev.chunk_id}</span>}
                        </div>
                      </article>
                    ))
                  )}
                </div>
              </div>
            )}

            {tab === "approvals" && (
              <div className="divide-y divide-border">
                {inv.approvals.length === 0 ? (
                  <div className="py-8">
                    <p className="text-[14px] font-medium text-foreground">
                      No approval actions recorded yet
                    </p>
                    <p className="mt-2 text-[13px] text-muted-foreground">
                      {canApprove
                        ? "Use Approve or Reject above to record a signed decision with written rationale."
                        : "Only designated approvers or administrators can sign off on cases."}
                    </p>
                  </div>
                ) : (
                  inv.approvals.map((a) => (
                    <article key={a.action_id} className="py-5 first:pt-1 last:pb-1">
                      <div className="flex flex-wrap items-center gap-2.5">
                        <OutcomeBadge outcome={a.resulting_outcome} />
                        <Badge variant="outline" className="capitalize">
                          {a.actor_role}
                        </Badge>
                        <span className="mono text-[12px] text-foreground">{a.actor_id}</span>
                        <span className="mono ml-auto text-[11.5px] text-muted-foreground">
                          {a.created_at}
                        </span>
                      </div>
                      <p className="mt-3 text-[13.5px] text-foreground">{a.reason}</p>
                      <div className="mono mt-2.5 text-[11px] text-muted-foreground">
                        {a.action_id} · {a.prior_outcome} → {a.resulting_outcome}
                      </div>
                    </article>
                  ))
                )}
              </div>
            )}

            {tab === "replays" && (
              <div className="divide-y divide-border">
                {inv.replays.length === 0 ? (
                  <div className="py-8">
                    <p className="text-[14px] font-medium text-foreground">
                      No replay runs recorded
                    </p>
                    <p className="mt-2 text-[13px] text-muted-foreground">
                      Run Exact replay to verify prior results or Re-evaluate under the active policy.
                    </p>
                  </div>
                ) : (
                  inv.replays.map((rp) => (
                    <article key={rp.replay_id} className="py-5 first:pt-1 last:pb-1">
                      <div className="flex flex-wrap items-center gap-2.5">
                        <Badge variant="outline">{rp.mode}</Badge>
                        <Badge variant={rp.exact_match ? "success" : "warning"}>
                          {rp.exact_match ? "Exact match" : "Differs"}
                        </Badge>
                        <span className="mono text-[11.5px] text-muted-foreground">
                          {rp.original_outcome} → {rp.replay_outcome}
                        </span>
                        <span className="mono ml-auto text-[11.5px] text-muted-foreground">
                          {rp.created_at}
                        </span>
                      </div>
                      {rp.diffs.length > 0 && (
                        <p className="mt-3 text-[12.5px] text-warning">
                          Differences: {rp.diffs.join("; ")}
                        </p>
                      )}
                    </article>
                  ))
                )}
              </div>
            )}

            {tab === "trace" && (
              <TraceView
                investigationId={inv.investigation_id}
                onBack={() => setTab("evidence")}
                embedded
              />
            )}
          </div>
        </section>

        {/* Grounded matching-height Issuer Dossier */}
        <aside className="surface-sheet flex flex-col divide-y divide-border xl:col-span-4">
          <section className="p-6">
            <h2 className="micro-label mb-4 text-foreground">Issuer Profile</h2>
            {!primaryTicker ? (
              <p className="text-[13px] text-muted-foreground">
                No issuer could be matched to this headline.
              </p>
            ) : (
              <dl className="divide-y divide-border text-[13px]">
                <div className="flex justify-between gap-3 py-2.5">
                  <dt className="text-muted-foreground">Ticker</dt>
                  <dd className="mono font-semibold text-foreground">{primaryTicker}</dd>
                </div>
                <div className="flex justify-between gap-3 py-2.5">
                  <dt className="text-muted-foreground">Issuer</dt>
                  <dd className="truncate text-right text-foreground">
                    {issuerMeta?.name ?? "External"}
                  </dd>
                </div>
                <div className="flex justify-between gap-3 py-2.5">
                  <dt className="text-muted-foreground">CIK</dt>
                  <dd className="mono text-foreground">{issuerMeta?.cik ?? "Pending"}</dd>
                </div>
                <div className="flex justify-between gap-3 py-2.5">
                  <dt className="text-muted-foreground">Exchange</dt>
                  <dd className="mono text-foreground">{issuerMeta?.exchange ?? "—"}</dd>
                </div>
              </dl>
            )}
          </section>

          <section className="flex-1 p-6">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="micro-label text-foreground">Indexed Filings</h2>
              {primaryTicker && (
                <button
                  onClick={retryFilings}
                  className="cursor-pointer text-muted-foreground hover:text-foreground"
                  aria-label="Reload filings"
                >
                  <RefreshCw className="size-3.5" />
                </button>
              )}
            </div>

            {!primaryTicker ? (
              <p className="text-[12.5px] text-muted-foreground">
                No issuer linked to this case.
              </p>
            ) : filings === null ? (
              <div className="space-y-4 py-2">
                {[1, 2].map((i) => (
                  <div key={i} className="space-y-2">
                    <div className="flex justify-between">
                      <Skeleton className="w-12" />
                      <Skeleton className="w-20" />
                    </div>
                    <Skeleton className="w-full" />
                  </div>
                ))}
              </div>
            ) : filingsError ? (
              <div className="text-[12.5px] text-destructive">
                <div>{filingsError}</div>
                <button onClick={retryFilings} className="mt-1.5 cursor-pointer underline">
                  Try again
                </button>
              </div>
            ) : filings.length === 0 ? (
              <p className="text-[12.5px] text-muted-foreground">
                No indexed filings found for {primaryTicker}.
              </p>
            ) : (
              <ul className="divide-y divide-border">
                {filings.map((f) => (
                  <li key={f.source_id} className="py-3.5 first:pt-1">
                    <div className="flex items-center justify-between gap-2 text-[11px] mono">
                      <span className="font-semibold text-foreground">
                        {f.form ?? "SEC"}
                      </span>
                      <span className="text-muted-foreground">
                        {(f.published_at ?? "").slice(0, 10)}
                      </span>
                    </div>
                    <div className="mt-1 text-[12.5px] text-foreground">{f.title}</div>
                    {isSafeHttpUrl(f.url) && (
                      <a
                        href={f.url!}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="mt-1.5 inline-flex items-center gap-1 text-[11.5px] font-medium text-muted-foreground hover:text-foreground"
                      >
                        Open archive <ExternalLink className="size-3" />
                      </a>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </aside>
      </div>

      <ReasonModal
        open={modalDecision !== null}
        title={
          modalDecision === "approve"
            ? "Approve investigation"
            : modalDecision === "reject"
              ? "Reject investigation"
              : "Request additional evidence"
        }
        actionLabel={
          modalDecision === "approve"
            ? "Record approval"
            : modalDecision === "reject"
              ? "Record rejection"
              : "Record request"
        }
        decisionVariant={modalDecision === "reject" ? "destructive" : "default"}
        summaryLine={`${(modalDecision ?? "").toUpperCase()} → ${inv.investigation_id} ($${inv.expected_loss})`}
        onCancel={() => setModalDecision(null)}
        onConfirm={(reason) => {
          if (modalDecision) onApproval(modalDecision, reason);
          setModalDecision(null);
        }}
      />
    </div>
  );
}
