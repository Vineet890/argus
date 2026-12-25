import { CheckCircle2, Moon, RefreshCw, Sun } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Mono } from "@/components/Mono";
import { AuditVerification, CostSummary, SystemStatus } from "@/api";

interface Props {
  status: SystemStatus | null;
  audit: AuditVerification | null;
  costs?: CostSummary | null;
  onRefresh: () => void;
  theme: "light" | "dark";
  onToggleTheme: () => void;
}

function StatusRow({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex items-center justify-between gap-4 py-1.5 text-sm">
      <span className="text-muted-foreground">{label}</span>
      <span className="text-right">{children}</span>
    </div>
  );
}

export function SystemStatusView({
  status,
  audit,
  costs,
  onRefresh,
  theme,
  onToggleTheme,
}: Props) {
  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold tracking-tight">System &amp; Audit</h2>
          <p className="text-sm text-muted-foreground">
            Runtime status, policy version, and tamper-evident audit chain.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={onToggleTheme}>
            {theme === "dark" ? <Sun /> : <Moon />}
            {theme === "dark" ? "Light" : "Dark"}
          </Button>
          <Button variant="outline" size="sm" onClick={onRefresh}>
            <RefreshCw /> Refresh
          </Button>
        </div>
      </div>

      <div className="space-y-4">
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">System</CardTitle>
          </CardHeader>
          <CardContent className="divide-y divide-border px-6 pb-4">
            {status ? (
              <>
                <StatusRow label="Service">
                  <Mono>{status.service}</Mono>
                </StatusRow>
                <StatusRow label="Version">
                  <Mono>{status.version}</Mono>
                </StatusRow>
                <StatusRow label="Environment">
                  <Badge variant="outline" className="mono">
                    {status.env}
                  </Badge>
                </StatusRow>
                <StatusRow label="Policy">
                  <Mono>{status.active_policy_version}</Mono>
                </StatusRow>
              </>
            ) : (
              <p className="py-2 text-sm text-muted-foreground">Loading…</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">ML Runtime</CardTitle>
          </CardHeader>
          <CardContent className="divide-y divide-border px-6 pb-4">
            {status ? (
              <>
                <StatusRow label="Embedding model">
                  <span className="inline-flex items-center gap-1.5">
                    <span
                      className={`size-2 rounded-full ${
                        status.embedding_model_loaded
                          ? "bg-emerald-500"
                          : "bg-muted-foreground/40"
                      }`}
                    />
                    <Mono>
                      {status.embedding_model_loaded ? "Loaded" : "Idle"}
                    </Mono>
                  </span>
                </StatusRow>
                <StatusRow label="Reranker model">
                  <span className="inline-flex items-center gap-1.5">
                    <span
                      className={`size-2 rounded-full ${
                        status.reranker_model_loaded
                          ? "bg-emerald-500"
                          : "bg-muted-foreground/40"
                      }`}
                    />
                    <Mono>
                      {status.reranker_model_loaded ? "Loaded" : "Idle"}
                    </Mono>
                  </span>
                </StatusRow>
                <StatusRow label="Note">
                  <span className="text-xs text-muted-foreground">
                    Lazy, CPU-bounded singletons; never loaded on /health.
                  </span>
                </StatusRow>
              </>
            ) : (
              <p className="py-2 text-sm text-muted-foreground">Loading…</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Audit Chain</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 px-6 pb-4">
            {audit ? (
              <>
                <Badge
                  variant={audit.valid ? "success" : "destructive"}
                  className="mono verify-sweep"
                >
                  {audit.valid ? (
                    <CheckCircle2 />
                  ) : null}
                  {audit.valid ? "VERIFIED" : "FAILED"}
                </Badge>
                <StatusRow label="Records">
                  <Mono>{audit.record_count}</Mono>
                </StatusRow>
                <StatusRow label="Head seq">
                  <Mono>{audit.head_sequence ?? "—"}</Mono>
                </StatusRow>
                <StatusRow label="Head hash">
                  <Mono
                    className="max-w-[180px] truncate"
                    title={audit.head_hash ?? undefined}
                  >
                    {audit.head_hash
                      ? `${audit.head_hash.slice(0, 16)}…`
                      : "—"}
                  </Mono>
                </StatusRow>
                {audit.checkpoint_verified != null && (
                  <StatusRow label="Checkpoint">
                    <Badge
                      variant={audit.checkpoint_verified ? "success" : "warning"}
                      className="mono"
                    >
                      {audit.checkpoint_verified ? "SIGNED" : "UNVERIFIED"}
                    </Badge>
                  </StatusRow>
                )}
                {!audit.valid && audit.error && (
                  <p className="pt-1 text-xs text-destructive">
                    Fails at seq {audit.first_failing_sequence ?? "?"}: {audit.error}
                  </p>
                )}
              </>
            ) : (
              <p className="py-2 text-sm text-muted-foreground">Loading…</p>
            )}
          </CardContent>
        </Card>
      </div>

      {costs && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">LLM Cost Ledger (est.)</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="flex divide-x divide-border overflow-x-auto">
              <StatusRow label="Investigations">
                <Mono>{costs.investigation_count}</Mono>
              </StatusRow>
              <StatusRow label="Tokens in">
                <Mono>{costs.total_tokens_in.toLocaleString()}</Mono>
              </StatusRow>
              <StatusRow label="Tokens out">
                <Mono>{costs.total_tokens_out.toLocaleString()}</Mono>
              </StatusRow>
              <StatusRow label="Est. cost">
                <Mono>${costs.total_cost_usd.toFixed(6)}</Mono>
              </StatusRow>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
