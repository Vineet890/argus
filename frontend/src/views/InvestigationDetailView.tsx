import { useState } from "react";
import { ArrowLeft, ExternalLink } from "lucide-react";

import { FlagBadge, OutcomeBadge } from "@/components/OutcomeBadge";
import { Mono } from "@/components/Mono";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Separator } from "@/components/ui/separator";
import { Actor, InvestigationRecord, isSafeHttpUrl } from "@/api";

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

function SectionTitle({ children }: { children: React.ReactNode }) {
  return (
    <h3 className="text-sm font-semibold tracking-tight text-muted-foreground uppercase">
      {children}
    </h3>
  );
}

export function InvestigationDetailView({
  actor,
  investigation: inv,
  onBack,
  onApproval,
  onReplay,
  onShowTrace,
}: Props) {
  const [reason, setReason] = useState("");
  const canApprove = actor.role === "approver" || actor.role === "admin";
  const canAct = actor.role !== "viewer";

  return (
    <div className="flex gap-4">
    <div className="layout-primary space-y-6">
      <div className="flex items-start gap-3">
        <Button variant="ghost" size="icon" onClick={onBack} aria-label="Back">
          <ArrowLeft />
        </Button>
        <div className="min-w-0">
          <h2 className="truncate text-xl font-semibold tracking-tight">
            {inv.headline}
          </h2>
          <Mono className="text-muted-foreground">{inv.investigation_id}</Mono>
        </div>
        <div className="ml-auto flex items-center gap-2">
          {onShowTrace && (
            <Button variant="outline" size="sm" onClick={onShowTrace}>
              Trace
            </Button>
          )}
          <OutcomeBadge outcome={inv.outcome} className="text-xs" />
        </div>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Status</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            <div className="flex justify-between gap-4">
              <span className="text-muted-foreground">Outcome / Machine</span>
              <span className="flex items-center gap-2">
                <OutcomeBadge outcome={inv.outcome} />
                <Mono className="text-muted-foreground">
                  {inv.machine_outcome}
                </Mono>
              </span>
            </div>
            <div className="flex justify-between gap-4">
              <span className="text-muted-foreground">Resolution</span>
              <span>
                <Badge variant="outline" className="mono">
                  {inv.resolution_status}
                </Badge>
                <span className="ml-2 text-muted-foreground">
                  {inv.affected_tickers.join(", ") || "none"}
                </span>
              </span>
            </div>
            <div className="flex justify-between gap-4">
              <span className="text-muted-foreground">Severity source</span>
              <Mono>{inv.severity_source}</Mono>
            </div>
            <div className="flex justify-between gap-4">
              <span className="text-muted-foreground">Policy version</span>
              <Mono>{inv.policy_version}</Mono>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Impact (Decimal)</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            <div className="flex justify-between gap-4">
              <span className="text-muted-foreground">Drop fraction</span>
              <Mono>{inv.drop_fraction ?? "abstained"}</Mono>
            </div>
            <div className="flex justify-between gap-4">
              <span className="text-muted-foreground">Expected loss</span>
              <Mono>${inv.expected_loss}</Mono>
            </div>
            <div className="flex justify-between gap-4">
              <span className="text-muted-foreground">Loss % of portfolio</span>
              <Mono>{inv.loss_pct_of_portfolio}%</Mono>
            </div>
            <div className="flex flex-wrap gap-1 pt-1">
              {inv.used_fixture_data && <FlagBadge label="FIXTURE" />}
              {inv.fallback_used && <FlagBadge label="FALLBACK" />}
              {inv.model_abstained && <FlagBadge label="ABSTAIN" />}
              {inv.policy_flags.map((f) => (
                <FlagBadge key={f} label={f} />
              ))}
            </div>
          </CardContent>
        </Card>
      </div>

      {inv.policy_reasons.length > 0 && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Policy Reasons</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
              {inv.policy_reasons.map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">
            Cited Evidence ({inv.evidence.length})
          </CardTitle>
        </CardHeader>
        <CardContent>
          {inv.evidence.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No primary-source evidence attached.
            </p>
          ) : (
            <ul className="divide-y divide-border">
              {inv.evidence.map((ev) => (
                <li key={ev.evidence_id} className="py-3 first:pt-0 last:pb-0">
                  <div className="flex items-baseline justify-between gap-3">
                    <div className="min-w-0">
                      <Mono className="text-foreground">{ev.evidence_id}</Mono>
                      <span className="ml-2 text-sm font-medium">
                        {ev.title}
                      </span>
                      {ev.section && (
                        <span className="ml-2 text-xs text-muted-foreground">
                          {ev.section}
                          {ev.locator ? ` (${ev.locator})` : ""}
                        </span>
                      )}
                    </div>
                    {isSafeHttpUrl(ev.url) && (
                      <a
                        href={ev.url!}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex shrink-0 items-center gap-1 text-xs text-primary hover:underline"
                      >
                        Source <ExternalLink className="size-3" />
                      </a>
                    )}
                  </div>
                  <div className="mt-1 flex items-center gap-3 text-xs text-muted-foreground">
                    <Mono title={ev.content_hash ?? undefined}>
                      hash:{" "}
                      {ev.content_hash
                        ? `${ev.content_hash.slice(0, 12)}…${ev.content_hash.slice(-6)}`
                        : "n/a"}
                    </Mono>
                    {ev.rerank_score != null && (
                      <Mono>rerank {ev.rerank_score.toFixed(3)}</Mono>
                    )}
                    {ev.chunk_id != null && <Mono>chunk {ev.chunk_id}</Mono>}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
      </div>
      <aside className="layout-context space-y-4">
      {inv.approvals.length > 0 && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">
              Human Approvals ({inv.approvals.length})
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="space-y-3">
              {inv.approvals.map((a) => (
                <li key={a.action_id} className="rounded-md border border-border p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <OutcomeBadge outcome={a.resulting_outcome} />
                    <Badge variant="secondary" className="mono">
                      {a.actor_role}
                    </Badge>
                    <Mono className="text-muted-foreground">{a.actor_id}</Mono>
                    <Mono className="ml-auto text-muted-foreground">
                      {a.created_at}
                    </Mono>
                  </div>
                  <p className="mt-2 text-sm text-muted-foreground">{a.reason}</p>
                  <Mono className="mt-1 block text-muted-foreground">
                    {a.prior_outcome} → {a.resulting_outcome}
                  </Mono>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}

      {inv.replays.length > 0 && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">
              Replay History ({inv.replays.length})
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="space-y-3">
              {inv.replays.map((rp) => (
                <li key={rp.replay_id} className="rounded-md border border-border p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="outline" className="mono">
                      {rp.mode}
                    </Badge>
                    <Badge
                      variant={rp.exact_match ? "success" : "warning"}
                      className="mono"
                    >
                      {rp.exact_match ? "EXACT MATCH" : "DIFFERS"}
                    </Badge>
                    <Mono className="text-muted-foreground">
                      {rp.original_outcome} → {rp.replay_outcome}
                    </Mono>
                    <Mono className="ml-auto text-muted-foreground">
                      {rp.created_at}
                    </Mono>
                  </div>
                  {rp.diffs.length > 0 && (
                    <p className="mt-2 text-xs text-warning">
                      {rp.diffs.join("; ")}
                    </p>
                  )}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Human Review &amp; Replay</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-muted-foreground">
              Approval reason (required for approver actions)
            </label>
            <Input
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Document rationale for approve / reject / request evidence"
            />
          </div>
          <Separator />
          <div className="flex flex-wrap gap-2">
            <Button
              disabled={!canApprove}
              onClick={() => onApproval("approve", reason)}
            >
              Approve
            </Button>
            <Button
              variant="destructive"
              disabled={!canApprove}
              onClick={() => onApproval("reject", reason)}
            >
              Reject
            </Button>
            <Button
              variant="outline"
              disabled={!canApprove}
              onClick={() => onApproval("request_more_evidence", reason)}
            >
              Request Evidence
            </Button>
            <Button
              variant="secondary"
              disabled={!canAct}
              onClick={() => onReplay("exact")}
            >
              Exact Replay
            </Button>
            <Button
              variant="secondary"
              disabled={!canAct}
              onClick={() => onReplay("re_evaluate")}
            >
              Re-evaluate
            </Button>
          </div>
          {!canApprove && (
            <p className="text-xs text-muted-foreground">
              Approver or admin role required for approval actions.
            </p>
          )}
        </CardContent>
      </Card>
      </aside>
    </div>
  );
}
