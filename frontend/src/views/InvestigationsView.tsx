import { FlagBadge, OutcomeBadge } from "@/components/OutcomeBadge";
import { Mono } from "@/components/Mono";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Actor, InvestigationRecord } from "@/api";

interface Props {
  actor: Actor;
  items: InvestigationRecord[];
  onSelect: (id: string) => void;
  onCreateNew: () => void;
}

export function InvestigationsView({ actor, items, onSelect, onCreateNew }: Props) {
  const open = items.filter((i) => i.status !== "CLOSED" && i.status !== "APPROVED").length;
  const abstain = items.filter((i) => i.model_abstained).length;
  const flagged = items.filter((i) => i.used_fixture_data || i.fallback_used).length;

  return (
    <div className="space-y-4">
      <div className="flex items-end justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold tracking-tight">Investigations</h2>
          <p className="text-xs text-muted-foreground">
            {items.length} recorded investigation{items.length === 1 ? "" : "s"}
          </p>
        </div>
        <Button size="sm" onClick={onCreateNew} disabled={actor.role === "viewer"}>
          New Investigation
        </Button>
      </div>

      {/* KPI hairline band — rules, never equal cards */}
      <div className="kpi-band">
        <div className="kpi-cell">
          <div className="kpi-label">Total</div>
          <div className="kpi-value num">{items.length}</div>
          <div className="kpi-provenance">in tenant scope</div>
        </div>
        <div className="kpi-cell">
          <div className="kpi-label">Open</div>
          <div className="kpi-value num">{open}</div>
          <div className="kpi-provenance">in tenant scope</div>
        </div>
        <div className="kpi-cell">
          <div className="kpi-label">Abstained</div>
          <div className="kpi-value num">{abstain}</div>
          <div className="kpi-provenance">in tenant scope</div>
        </div>
        <div className="kpi-cell">
          <div className="kpi-label">Fixture / Fallback</div>
          <div className="kpi-value num">{flagged}</div>
          <div className="kpi-provenance">in tenant scope</div>
        </div>
      </div>

      <div className="overflow-x-auto rounded-sm border">
        {items.length === 0 ? (
          <p className="px-4 py-6 text-sm text-muted-foreground">
            No investigations recorded yet.
          </p>
        ) : (
          <Table className="dense-table">
            <TableHeader>
              <TableRow>
                <TableHead>Headline</TableHead>
                <TableHead>Tickers</TableHead>
                <TableHead>Outcome</TableHead>
                <TableHead className="text-right">Expected Loss</TableHead>
                <TableHead>Flags</TableHead>
                <TableHead className="text-right">Created</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {items.map((item) => (
                <TableRow
                  key={item.investigation_id}
                  className="cursor-pointer motion-micro"
                  onClick={() => onSelect(item.investigation_id)}
                >
                  <TableCell className="max-w-[280px]">
                    <span className="line-clamp-1 font-medium">
                      {item.headline}
                    </span>
                    <Mono className="text-muted-foreground">
                      {item.investigation_id}
                    </Mono>
                  </TableCell>
                  <TableCell>
                    <div className="flex flex-wrap gap-1">
                      {item.affected_tickers.length === 0 ? (
                        <span className="text-muted-foreground">—</span>
                      ) : (
                        item.affected_tickers.map((t) => (
                          <Badge key={t} variant="outline" className="mono">
                            {t}
                          </Badge>
                        ))
                      )}
                    </div>
                  </TableCell>
                  <TableCell>
                    <OutcomeBadge outcome={item.outcome} />
                  </TableCell>
                  <TableCell className="num">
                    <Mono>
                      ${item.expected_loss}
                      <span className="text-muted-foreground">
                        {" "}
                        ({item.loss_pct_of_portfolio}%)
                      </span>
                    </Mono>
                  </TableCell>
                  <TableCell>
                    <div className="flex flex-wrap gap-1">
                      {item.used_fixture_data && <FlagBadge label="FIXTURE" />}
                      {item.fallback_used && <FlagBadge label="FALLBACK" />}
                      {item.model_abstained && <FlagBadge label="ABSTAIN" />}
                    </div>
                  </TableCell>
                  <TableCell className="num text-muted-foreground">
                    <Mono>{item.created_at.slice(0, 10)}</Mono>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </div>
    </div>
  );
}
