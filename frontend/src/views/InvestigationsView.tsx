import { FlagBadge, OutcomeBadge } from "@/components/OutcomeBadge";
import { Mono } from "@/components/Mono";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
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
  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold tracking-tight">Investigations</h2>
          <p className="text-sm text-muted-foreground">
            {items.length} recorded investigation{items.length === 1 ? "" : "s"}
          </p>
        </div>
        <button
          onClick={onCreateNew}
          disabled={actor.role === "viewer"}
          className="inline-flex h-9 items-center justify-center rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground shadow-xs transition-colors hover:bg-primary/90 disabled:pointer-events-none disabled:opacity-50 cursor-pointer"
        >
          New Investigation
        </button>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Decision Records</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {items.length === 0 ? (
            <p className="px-6 pb-6 text-sm text-muted-foreground">
              No investigations recorded yet.
            </p>
          ) : (
            <Table>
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
                    className="cursor-pointer"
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
                    <TableCell className="text-right">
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
                    <TableCell className="text-right">
                      <Mono className="text-muted-foreground">
                        {item.created_at.slice(0, 10)}
                      </Mono>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
