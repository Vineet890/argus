import type { InvestigationRecord } from "@/api";
import { cn } from "@/lib/utils";

export type SeverityCode = "S0" | "S1" | "S2" | "S3";

export const SEVERITY_META: Record<
  SeverityCode,
  { label: string; rank: number; level: number; cssVar: string; cls: string }
> = {
  S0: { label: "Routine", rank: 0, level: 1, cssVar: "var(--s0)", cls: "sev-s0" },
  S1: { label: "Watch", rank: 1, level: 2, cssVar: "var(--s1)", cls: "sev-s1" },
  S2: { label: "Elevated", rank: 2, level: 3, cssVar: "var(--s2)", cls: "sev-s2" },
  S3: { label: "Critical", rank: 3, level: 4, cssVar: "var(--s3)", cls: "sev-s3" },
};

export function deriveSeverity(inv: InvestigationRecord): SeverityCode {
  if (inv.policy_flags.some((f) => /INJECTION|SECURITY|BREACH/i.test(f))) {
    return "S3";
  }
  const pct = Number.parseFloat(inv.loss_pct_of_portfolio);
  if (Number.isFinite(pct)) {
    if (pct >= 8) return "S3";
    if (pct >= 3) return "S2";
    if (pct > 0) return "S1";
  }
  if (inv.outcome === "REJECTED" || inv.outcome === "FAILED") return "S2";
  if (inv.outcome === "REVIEW_REQUIRED" || inv.model_abstained) return "S1";
  return "S0";
}

export function SeverityChip({
  code,
  showLabel = false,
  className,
}: {
  code: SeverityCode;
  showLabel?: boolean;
  className?: string;
}) {
  const meta = SEVERITY_META[code];
  return (
    <span
      className={cn("status-chip", meta.cls, className)}
      title={`${code} — ${meta.label}`}
    >
      <span className="inline-flex items-end gap-[1.5px]" aria-hidden="true">
        {[1, 2, 3, 4].map((bar) => (
          <span
            key={bar}
            style={{
              width: "2px",
              height: `${4 + bar * 1.5}px`,
              background: bar <= meta.level ? meta.cssVar : "var(--border-strong)",
            }}
          />
        ))}
      </span>
      <span>{code}</span>
      {showLabel && <span className="font-normal opacity-80">{meta.label}</span>}
    </span>
  );
}
