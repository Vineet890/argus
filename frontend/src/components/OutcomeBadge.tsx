import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

const OUTCOME_STYLE: Record<string, { label: string; dot: string; text: string }> = {
  APPROVED: {
    label: "Approved",
    dot: "bg-success",
    text: "text-success",
  },
  REJECTED: {
    label: "Rejected",
    dot: "bg-destructive",
    text: "text-destructive",
  },
  FAILED: {
    label: "Failed",
    dot: "bg-destructive",
    text: "text-destructive",
  },
  REVIEW_REQUIRED: {
    label: "In review",
    dot: "bg-signal",
    text: "text-signal",
  },
  NO_ESCALATION: {
    label: "Cleared",
    dot: "bg-success/70",
    text: "text-foreground",
  },
  ABSTAIN: {
    label: "Abstained",
    dot: "bg-muted-foreground",
    text: "text-muted-foreground",
  },
};

/**
 * Calm borderless dot + label status indicator (Linear/Attio discipline)
 * so SeverityChip carries the bordered chromatic weight in dense tables.
 */
export function OutcomeBadge({
  outcome,
  className,
}: {
  outcome: string;
  className?: string;
}) {
  const style = OUTCOME_STYLE[outcome] ?? {
    label: outcome,
    dot: "bg-muted-foreground",
    text: "text-muted-foreground",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 whitespace-nowrap text-[12px] font-medium",
        style.text,
        className
      )}
    >
      <span className={cn("size-1.5 shrink-0 rounded-full", style.dot)} aria-hidden="true" />
      {style.label}
    </span>
  );
}

const FLAG_LABEL: Record<string, string> = {
  INJECTION_SUSPECTED: "Blocked input",
  EXPORT_CONTROL: "Export risk",
  SUPPLY_CHAIN: "Supply chain",
  LEGAL: "Legal",
  FIXTURE: "Sample",
  FALLBACK: "Fallback",
};

export function FlagBadge({ label }: { label: string }) {
  const isSecurity = /INJECTION|SECURITY|BREACH|TAMPER/i.test(label);
  return (
    <Badge variant={isSecurity ? "security" : "outline"} className="text-[10px]">
      {FLAG_LABEL[label] ?? label}
    </Badge>
  );
}
