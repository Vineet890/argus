import { useEffect, useState } from "react";
import { ArrowLeft, GitBranch } from "lucide-react";

import { TraceResult, api } from "@/api";
import { Skeleton } from "@/components/Skeleton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

interface Props {
  investigationId: string;
  onBack: () => void;
  embedded?: boolean;
}

function spanDepth(spans: TraceResult["spans"], index: number): number {
  const byId = new Map(spans.map((s) => [s.span_id, s]));
  let depth = 0;
  let cur = spans[index];
  const seen = new Set<string>();
  while (
    cur.parent_span_id &&
    byId.has(cur.parent_span_id) &&
    !seen.has(cur.span_id)
  ) {
    seen.add(cur.span_id);
    cur = byId.get(cur.parent_span_id)!;
    depth += 1;
    if (depth > 16) break;
  }
  return depth;
}

export function TraceView({ investigationId, onBack, embedded = false }: Props) {
  const [data, setData] = useState<TraceResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setError(null);
    api
      .getTrace(investigationId)
      .then(setData)
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load trace"));
  }, [investigationId]);

  const maxLatency = data
    ? Math.max(...data.spans.map((s) => s.latency_ms ?? 0), 1)
    : 1;

  return (
    <div className={embedded ? "space-y-8" : "workspace-main space-y-10"}>
      {!embedded && (
        <div className="space-y-3">
          <button
            onClick={onBack}
            className="inline-flex cursor-pointer items-center gap-1.5 text-[12.5px] font-medium text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="size-3.5" /> Back to case
          </button>
          <h1 className="font-display text-[42px] leading-none text-foreground">
            Execution Trace
          </h1>
        </div>
      )}

      {error && (
        <div className="border-l-2 border-destructive bg-destructive/6 px-4 py-3 text-[13px] text-destructive">
          {error}
        </div>
      )}

      {!data && !error && (
        <div className="space-y-3 py-4">
          <Skeleton className="h-16 w-full" />
          <Skeleton className="h-8 w-full" />
          <Skeleton className="h-8 w-4/5" />
          <Skeleton className="h-8 w-3/5" />
        </div>
      )}

      {data && (
        <>
          <div className="kpi-strip grid-cols-2 lg:grid-cols-4">
            <div className="p-5">
              <div className="metric-label">Trace ID</div>
              <div className="metric-value truncate text-[18px] leading-7">
                {data.trace.trace_id}
              </div>
              <div className="metric-meta capitalize">Status: {data.trace.status}</div>
            </div>
            <div className="border-l border-border p-5">
              <div className="metric-label">Duration</div>
              <div className="metric-value text-[24px] leading-7">
                {(data.trace.total_latency_ms ?? 0).toFixed(0)} ms
              </div>
              <div className="metric-meta">{data.spans.length} steps</div>
            </div>
            <div className="border-t border-border p-5 lg:border-l lg:border-t-0">
              <div className="metric-label">Tokens</div>
              <div className="metric-value text-[24px] leading-7">
                {(data.trace.total_tokens_in + data.trace.total_tokens_out).toLocaleString()}
              </div>
              <div className="metric-meta">
                {data.trace.total_tokens_in} in · {data.trace.total_tokens_out} out
              </div>
            </div>
            <div className="border-l border-t border-border p-5 lg:border-t-0">
              <div className="metric-label">Est. Cost</div>
              <div className="metric-value text-[24px] leading-7">
                ${data.trace.total_cost_usd.toFixed(6)}
              </div>
              <div className="metric-meta">Metered per step</div>
            </div>
          </div>

          <div className="surface-sheet overflow-hidden">
            <div className="overflow-x-auto">
              <table className="data-table min-w-[640px]">
                <thead>
                  <tr>
                    <th className="w-[240px]">Step</th>
                    <th className="w-[96px]">Status</th>
                    <th>Timeline</th>
                    <th className="w-[100px] text-right">Duration</th>
                    <th className="w-[130px] text-right">Est. Cost</th>
                  </tr>
                </thead>
                <tbody>
                  {data.spans.map((span, i) => {
                    const depth = spanDepth(data.spans, i);
                    const width = Math.max(
                      4,
                      Math.round(((span.latency_ms ?? 0) / maxLatency) * 100)
                    );
                    return (
                      <tr key={span.span_id}>
                        <td>
                          <div
                            className="flex items-center gap-2"
                            style={{ paddingLeft: `${depth * 14}px` }}
                          >
                            <GitBranch className="size-3.5 shrink-0 text-muted-foreground" />
                            <span className="mono text-[12px] font-medium text-foreground truncate">
                              {span.name}
                            </span>
                          </div>
                        </td>
                        <td>
                          <Badge
                            variant={
                              span.status === "ok"
                                ? "success"
                                : span.status === "skipped"
                                  ? "outline"
                                  : "destructive"
                            }
                          >
                            {span.status}
                          </Badge>
                        </td>
                        <td>
                          <div className="h-[3px] w-full rounded-full bg-secondary">
                            <div
                              className={`h-full rounded-full ${
                                span.kind === "gateway" ? "bg-signal" : "bg-foreground/65"
                              }`}
                              style={{ width: `${width}%` }}
                            />
                          </div>
                        </td>
                        <td className="num text-[12px] text-foreground">
                          {(span.latency_ms ?? 0).toFixed(0)} ms
                        </td>
                        <td className="num text-[11.5px] text-muted-foreground">
                          {span.estimated_cost_usd > 0
                            ? `$${span.estimated_cost_usd.toFixed(6)}`
                            : "—"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      {!embedded && (
        <div>
          <Button variant="outline" size="sm" onClick={onBack}>
            Return to case
          </Button>
        </div>
      )}
    </div>
  );
}
