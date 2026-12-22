import { useEffect, useState } from "react";
import { ArrowLeft, GitBranch } from "lucide-react";

import { TraceResult, api } from "../api";
import { Badge } from "../components/ui/badge";
import { Button } from "../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../components/ui/card";

interface Props {
  investigationId: string;
  onBack: () => void;
}

function spanDepth(spans: TraceResult["spans"], index: number): number {
  const byId = new Map(spans.map((s) => [s.span_id, s]));
  let depth = 0;
  let cur = spans[index];
  const seen = new Set<string>();
  while (cur.parent_span_id && byId.has(cur.parent_span_id) && !seen.has(cur.span_id)) {
    seen.add(cur.span_id);
    cur = byId.get(cur.parent_span_id)!;
    depth += 1;
    if (depth > 16) break;
  }
  return depth;
}

export function TraceView({ investigationId, onBack }: Props) {
  const [data, setData] = useState<TraceResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getTrace(investigationId)
      .then(setData)
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load trace"));
  }, [investigationId]);

  const maxLatency = data
    ? Math.max(...data.spans.map((s) => s.latency_ms ?? 0), 1)
    : 1;

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <Button variant="ghost" size="sm" onClick={onBack}>
          <ArrowLeft className="size-4" /> Back
        </Button>
        <h2 className="text-lg font-semibold">Agent Trace</h2>
      </div>

      {error && <p className="text-sm text-destructive">{error}</p>}

      {data && (
        <>
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">
                Cost ledger (est.) — ${data.trace.total_cost_usd.toFixed(6)} ·{" "}
                {data.trace.total_tokens_in + data.trace.total_tokens_out} tokens
              </CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground mono">
              trace {data.trace.trace_id} · status {data.trace.status} ·{" "}
              {data.trace.total_latency_ms?.toFixed(0)} ms
            </CardContent>
          </Card>

          <Card>
            <CardContent className="pt-4">
              <ol className="space-y-1.5">
                {data.spans.map((span, i) => {
                  const depth = spanDepth(data.spans, i);
                  const width = Math.max(
                    2,
                    Math.round(((span.latency_ms ?? 0) / maxLatency) * 100)
                  );
                  return (
                    <li
                      key={span.span_id}
                      className="flex items-center gap-2 text-xs"
                      style={{ paddingLeft: `${depth * 20}px` }}
                    >
                      <GitBranch className="size-3 shrink-0 text-muted-foreground" />
                      <span className="mono w-44 truncate font-medium">
                        {span.name}
                      </span>
                      <Badge
                        variant={
                          span.status === "ok"
                            ? "secondary"
                            : span.status === "skipped"
                              ? "outline"
                              : "destructive"
                        }
                        className="shrink-0"
                      >
                        {span.status}
                      </Badge>
                      {span.kind === "gateway" && span.provider && (
                        <Badge variant="outline" className="mono shrink-0">
                          {span.provider}
                        </Badge>
                      )}
                      {span.trigger && (
                        <Badge variant="destructive" className="mono shrink-0">
                          {span.trigger}
                        </Badge>
                      )}
                      <div className="h-2 flex-1 overflow-hidden rounded bg-muted">
                        <div
                          className="h-full bg-primary/60"
                          style={{ width: `${width}%` }}
                        />
                      </div>
                      <span className="mono w-20 shrink-0 text-right text-muted-foreground">
                        {(span.latency_ms ?? 0).toFixed(0)} ms
                      </span>
                      {(span.tokens_in + span.tokens_out) > 0 && (
                        <span className="mono w-28 shrink-0 text-right text-muted-foreground">
                          {span.tokens_in}+{span.tokens_out} tok · $
                          {span.estimated_cost_usd.toFixed(6)}
                        </span>
                      )}
                    </li>
                  );
                })}
              </ol>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
