import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

type BadgeVariant =
  | "default"
  | "secondary"
  | "destructive"
  | "outline"
  | "success"
  | "warning";

export function outcomeVariant(outcome: string): BadgeVariant {
  switch (outcome) {
    case "APPROVED":
      return "success";
    case "REJECTED":
    case "FAILED":
      return "destructive";
    case "REVIEW_REQUIRED":
      return "warning";
    case "NO_ESCALATION":
      return "default";
    case "ABSTAIN":
    default:
      return "secondary";
  }
}

export function OutcomeBadge({
  outcome,
  className,
}: {
  outcome: string;
  className?: string;
}) {
  return (
    <Badge variant={outcomeVariant(outcome)} className={cn("mono", className)}>
      {outcome}
    </Badge>
  );
}

export function FlagBadge({ label }: { label: string }) {
  return (
    <Badge variant="outline" className="mono text-[10px]">
      {label}
    </Badge>
  );
}
