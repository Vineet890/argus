import { useMemo, useState } from "react";
import { CheckSquare, Lock, Square } from "lucide-react";

import type { Actor, InvestigationRecord } from "@/api";
import { OutcomeBadge } from "@/components/OutcomeBadge";
import { ReasonModal } from "@/components/ReasonModal";
import { SeverityChip, deriveSeverity } from "@/components/SeverityBar";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

interface Props {
  actor: Actor;
  items: InvestigationRecord[];
  onInspect: (id: string) => void;
  onBulkDecision: (
    ids: string[],
    decision: "approve" | "reject",
    reason: string
  ) => Promise<void>;
}

type QueueTab = "pending" | "resolved" | "all";

export function ApproverQueueView({
  actor,
  items,
  onInspect,
  onBulkDecision,
}: Props) {
  const [tab, setTab] = useState<QueueTab>("pending");
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [modal, setModal] = useState<{
    decision: "approve" | "reject";
    ids: string[];
  } | null>(null);

  const canApprove = actor.role === "approver" || actor.role === "admin";

  const rows = useMemo(() => {
    return items.filter((item) => {
      if (tab === "pending") return item.outcome === "REVIEW_REQUIRED";
      if (tab === "resolved")
        return item.outcome === "APPROVED" || item.outcome === "REJECTED";
      return true;
    });
  }, [items, tab]);

  const pendingCount = items.filter((i) => i.outcome === "REVIEW_REQUIRED").length;
  const approvedCount = items.filter((i) => i.outcome === "APPROVED").length;
  const rejectedCount = items.filter((i) => i.outcome === "REJECTED").length;

  const allChecked =
    rows.length > 0 && rows.every((r) => selectedIds.includes(r.investigation_id));

  function toggleAll() {
    setSelectedIds(allChecked ? [] : rows.map((r) => r.investigation_id));
  }

  function toggleOne(id: string) {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  }

  async function confirmModal(reason: string) {
    if (!modal) return;
    const { ids, decision } = modal;
    setModal(null);
    await onBulkDecision(ids, decision, reason);
    setSelectedIds([]);
  }

  return (
    <div className="workspace-main space-y-10">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-[42px] leading-none tracking-[-0.02em] text-foreground">
            Approvals
          </h1>
          <p className="mt-2.5 text-[13.5px] text-muted-foreground">
            Human-gated sign-off queue · every decision is permanently recorded
          </p>
        </div>
      </div>

      {/* Single grounded KPI strip */}
      <div className="kpi-strip grid-cols-2 lg:grid-cols-4">
        <div className="p-5">
          <div className="metric-label">Pending Review</div>
          <div className="metric-value text-[26px]">{pendingCount}</div>
          <div className="metric-meta flex items-center gap-1.5">
            {pendingCount > 0 && <span className="pulse-dot size-1.5 rounded-full bg-signal" />}
            Awaiting sign-off
          </div>
        </div>
        <div className="border-l border-border p-5">
          <div className="metric-label">Approved</div>
          <div className="metric-value text-[26px] text-success">{approvedCount}</div>
          <div className="metric-meta">Recorded in ledger</div>
        </div>
        <div className="border-t border-border p-5 lg:border-l lg:border-t-0">
          <div className="metric-label">Rejected</div>
          <div className="metric-value text-[26px] text-destructive">{rejectedCount}</div>
          <div className="metric-meta">Recorded in ledger</div>
        </div>
        <div className="border-l border-t border-border p-5 lg:border-t-0">
          <div className="metric-label">Your Access</div>
          <div className="metric-value text-[22px] leading-8">
            {canApprove ? "Approver" : "Read-only"}
          </div>
          <div className="metric-meta capitalize">Role: {actor.role}</div>
        </div>
      </div>

      {!canApprove && (
        <Alert variant="warning">
          <Lock />
          <AlertDescription>
            Read-only access. Only approvers or administrators can approve or reject cases.
          </AlertDescription>
        </Alert>
      )}

      <div className="space-y-5">
        {/* Clean underline tabs + contextual bulk actions */}
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border">
          <div className="flex items-center gap-6 overflow-x-auto">
            {(
              [
                { id: "pending", label: `Pending (${pendingCount})` },
                { id: "resolved", label: `Resolved (${approvedCount + rejectedCount})` },
                { id: "all", label: `All (${items.length})` },
              ] as const
            ).map((t) => {
              const active = tab === t.id;
              return (
                <button
                  key={t.id}
                  onClick={() => {
                    setTab(t.id);
                    setSelectedIds([]);
                  }}
                  className={`relative cursor-pointer whitespace-nowrap pb-3 text-[13px] font-medium transition-colors duration-[150ms] ${
                    active ? "text-foreground" : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {t.label}
                  {active && (
                    <span className="absolute inset-x-0 bottom-[-1px] h-[2px] bg-foreground" />
                  )}
                </button>
              );
            })}
          </div>

          {selectedIds.length > 0 && (
            <div className="flex items-center gap-2 pb-2">
              <span className="text-[12.5px] font-medium text-foreground">
                {selectedIds.length} selected
              </span>
              <Button
                size="sm"
                disabled={!canApprove}
                onClick={() => setModal({ decision: "approve", ids: selectedIds })}
              >
                Approve
              </Button>
              <Button
                size="sm"
                variant="destructive"
                disabled={!canApprove}
                onClick={() => setModal({ decision: "reject", ids: selectedIds })}
              >
                Reject
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setSelectedIds([])}>
                Clear
              </Button>
            </div>
          )}
        </div>

        {/* Single table sheet */}
        <div className="surface-sheet overflow-hidden">
          {rows.length === 0 ? (
            <div className="px-6 py-16 text-center">
              <p className="text-[14px] font-medium text-foreground">Queue is clear</p>
              <p className="mt-1.5 text-[13px] text-muted-foreground">
                No investigations currently match this view.
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="data-table min-w-[760px]">
                <thead>
                  <tr>
                    <th className="w-10">
                      <button
                        onClick={toggleAll}
                        className="cursor-pointer text-muted-foreground hover:text-foreground"
                        aria-label="Select all rows"
                      >
                        {allChecked ? (
                          <CheckSquare className="size-4 text-foreground" />
                        ) : (
                          <Square className="size-4" />
                        )}
                      </button>
                    </th>
                    <th className="w-[88px]">Level</th>
                    <th>Investigation</th>
                    <th className="w-[86px]">Issuer</th>
                    <th className="w-[100px]">Owner</th>
                    <th className="w-[120px]">Status</th>
                    <th className="w-[116px] text-right">Exposure</th>
                    <th className="w-[180px] text-right">Decision</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((inv, idx) => {
                    const checked = selectedIds.includes(inv.investigation_id);
                    return (
                      <tr key={inv.investigation_id || `q-${idx}`} data-selected={checked}>
                        <td>
                          <button
                            onClick={() => toggleOne(inv.investigation_id)}
                            className="cursor-pointer text-muted-foreground hover:text-foreground"
                            aria-label={`Select ${inv.investigation_id}`}
                          >
                            {checked ? (
                              <CheckSquare className="size-4 text-foreground" />
                            ) : (
                              <Square className="size-4" />
                            )}
                          </button>
                        </td>
                        <td>
                          <SeverityChip code={deriveSeverity(inv)} />
                        </td>
                        <td className="max-w-[300px]">
                          <button
                            onClick={() => onInspect(inv.investigation_id)}
                            className="cursor-pointer text-left hover:underline"
                          >
                            <div className="line-clamp-1 font-medium text-foreground">
                              {inv.headline}
                            </div>
                            <div className="mono mt-0.5 text-[11px] text-muted-foreground">
                              {inv.investigation_id} · {inv.evidence.length} citations
                            </div>
                          </button>
                        </td>
                        <td>
                          {inv.affected_tickers[0] ? (
                            <Badge variant="outline" className="mono">
                              {inv.affected_tickers[0]}
                            </Badge>
                          ) : (
                            <span className="mono text-[11px] text-muted-foreground">—</span>
                          )}
                        </td>
                        <td className="mono text-[12px] text-muted-foreground">
                          {inv.owner_id}
                        </td>
                        <td>
                          <OutcomeBadge outcome={inv.outcome} />
                        </td>
                        <td className="num font-medium text-foreground">
                          ${inv.expected_loss}
                        </td>
                        <td className="text-right">
                          <div className="inline-flex items-center gap-2">
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={!canApprove || inv.outcome !== "REVIEW_REQUIRED"}
                              onClick={() =>
                                setModal({ decision: "approve", ids: [inv.investigation_id] })
                              }
                            >
                              Approve
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              className="text-destructive hover:text-destructive"
                              disabled={!canApprove || inv.outcome !== "REVIEW_REQUIRED"}
                              onClick={() =>
                                setModal({ decision: "reject", ids: [inv.investigation_id] })
                              }
                            >
                              Reject
                            </Button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      <ReasonModal
        open={modal !== null}
        title={
          modal?.decision === "approve"
            ? `Approve ${modal.ids.length} investigation${modal.ids.length === 1 ? "" : "s"}`
            : `Reject ${modal?.ids.length ?? 0} investigation${modal?.ids.length === 1 ? "" : "s"}`
        }
        actionLabel={modal?.decision === "approve" ? "Record approval" : "Record rejection"}
        decisionVariant={modal?.decision === "reject" ? "destructive" : "default"}
        summaryLine={
          modal ? `${modal.decision.toUpperCase()} → ${modal.ids.join(", ")}` : ""
        }
        selectedLines={
          modal
            ? items
                .filter((i) => modal.ids.includes(i.investigation_id))
                .map((i) => ({
                  id: i.investigation_id,
                  headline: i.headline,
                  loss: i.expected_loss,
                }))
            : undefined
        }
        totalExposure={
          modal
            ? items
                .filter((i) => modal.ids.includes(i.investigation_id))
                .reduce((s, i) => s + (Number.parseFloat(i.expected_loss) || 0), 0)
                .toFixed(2)
            : undefined
        }
        onCancel={() => setModal(null)}
        onConfirm={confirmModal}
      />
    </div>
  );
}
