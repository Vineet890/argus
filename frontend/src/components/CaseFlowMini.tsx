import { Check, CircleDot, Minus } from "lucide-react";

import type { InvestigationRecord } from "@/api";

/**
 * Crisp, native HTML/CSS investigation lifecycle stepper.
 * Replaces the stretched SVG mini-diagram with razor-sharp typography,
 * exact proportions at any viewport width, and zero gratuitous motion.
 */
export function CaseFlowMini({ investigation }: { investigation: InvestigationRecord }) {
  const hasEvidence = investigation.evidence.length > 0;
  const outcome = investigation.outcome;
  const isPending = outcome === "REVIEW_REQUIRED";
  const isApproved = outcome === "APPROVED" || outcome === "NO_ESCALATION";
  const isRejected = outcome === "REJECTED" || outcome === "FAILED";

  const finalLabel =
    outcome === "APPROVED"
      ? "Approved"
      : outcome === "REJECTED"
        ? "Rejected"
        : outcome === "REVIEW_REQUIRED"
          ? "Awaiting review"
          : outcome === "ABSTAIN"
            ? "Held back"
            : "Cleared";

  const finalSub =
    investigation.approvals.length > 0
      ? `by ${investigation.approvals[0].actor_id}`
      : isPending
        ? "Human sign-off required"
        : "Automated outcome";

  const steps = [
    {
      index: "01",
      label: "Signal captured",
      sub: investigation.created_at.replace("T", " ").slice(0, 16) + " UTC",
      state: "done" as const,
    },
    {
      index: "02",
      label: hasEvidence ? "Evidence linked" : "No citations",
      sub: hasEvidence
        ? `${investigation.evidence.length} primary filing${investigation.evidence.length === 1 ? "" : "s"}`
        : investigation.resolution_status === "UNRESOLVED"
          ? "Issuer unresolved"
          : "Threshold not met",
      state: hasEvidence ? ("done" as const) : ("muted" as const),
    },
    {
      index: "03",
      label: "Policy evaluated",
      sub: `Version ${investigation.policy_version}`,
      state: "done" as const,
    },
    {
      index: "04",
      label: finalLabel,
      sub: finalSub,
      state: isApproved
        ? ("success" as const)
        : isRejected
          ? ("danger" as const)
          : isPending
            ? ("pending" as const)
            : ("muted" as const),
    },
  ];

  return (
    <ol
      className="grid grid-cols-1 divide-y divide-border sm:grid-cols-2 sm:divide-y-0 lg:grid-cols-4"
      aria-label={`Case stage: ${finalLabel}`}
    >
      {steps.map((step, i) => {
        const iconWrap =
          step.state === "success"
            ? "border-success/40 bg-success/12 text-success"
            : step.state === "danger"
              ? "border-destructive/40 bg-destructive/12 text-destructive"
              : step.state === "pending"
                ? "border-signal/45 bg-signal/12 text-signal"
                : step.state === "done"
                  ? "border-border-strong bg-secondary text-foreground"
                  : "border-border bg-background text-muted-foreground";

        const labelColor =
          step.state === "success"
            ? "text-success"
            : step.state === "danger"
              ? "text-destructive"
              : step.state === "pending"
                ? "text-signal"
                : step.state === "done"
                  ? "text-foreground"
                  : "text-muted-foreground";

        return (
          <li
            key={step.index}
            className={`flex items-center gap-3.5 px-5 py-4 ${
              i > 0 ? "lg:border-l lg:border-border" : ""
            } ${i % 2 === 1 ? "sm:border-l sm:border-border" : ""} ${
              i >= 2 ? "sm:border-t sm:border-border lg:border-t-0" : ""
            }`}
          >
            <span
              className={`flex size-7 shrink-0 items-center justify-center rounded-full border ${iconWrap}`}
              aria-hidden="true"
            >
              {step.state === "done" || step.state === "success" ? (
                <Check className="size-3.5" strokeWidth={2.25} />
              ) : step.state === "pending" ? (
                <CircleDot className="size-3.5" strokeWidth={2} />
              ) : (
                <Minus className="size-3.5" strokeWidth={2} />
              )}
            </span>

            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <span className="mono text-[10px] text-muted-foreground">
                  {step.index}
                </span>
                <span className={`truncate text-[13px] font-medium ${labelColor}`}>
                  {step.label}
                </span>
              </div>
              <div className="mono mt-0.5 truncate text-[11px] text-muted-foreground">
                {step.sub}
              </div>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
