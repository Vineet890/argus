import { useEffect, useState } from "react";
import { AlertTriangle, X } from "lucide-react";

import { Button } from "@/components/ui/button";

export interface ReasonModalLine {
  id: string;
  headline: string;
  loss: string;
}

export interface ReasonModalProps {
  open: boolean;
  title: string;
  actionLabel: string;
  decisionVariant?: "default" | "destructive" | "outline";
  summaryLine: string;
  selectedLines?: ReasonModalLine[];
  totalExposure?: string;
  onCancel: () => void;
  onConfirm: (reason: string) => void;
}

export function ReasonModal({
  open,
  title,
  actionLabel,
  decisionVariant = "default",
  summaryLine,
  selectedLines,
  totalExposure,
  onCancel,
  onConfirm,
}: ReasonModalProps) {
  const [reason, setReason] = useState("");

  useEffect(() => {
    if (open) setReason("");
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onCancel();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onCancel]);

  if (!open) return null;
  const trimmed = reason.trim();

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-6"
      role="dialog"
      aria-modal="true"
      aria-labelledby="reason-modal-title"
    >
      <div className="panel w-full max-w-[460px] rounded-[12px] overflow-hidden motion-view">
        <div className="flex items-center justify-between border-b border-border px-6 py-4">
          <h3 id="reason-modal-title" className="text-[15px] font-semibold">
            {title}
          </h3>
          <Button variant="ghost" size="icon" onClick={onCancel} aria-label="Close">
            <X className="size-4" />
          </Button>
        </div>

        <div className="space-y-4 px-6 py-5">
          {selectedLines && selectedLines.length > 0 ? (
            <div className="rounded-[8px] border border-border bg-background">
              <div className="max-h-36 divide-y divide-border overflow-y-auto">
                {selectedLines.map((line) => (
                  <div
                    key={line.id}
                    className="flex items-center justify-between gap-3 px-3.5 py-2.5 text-[12px]"
                  >
                    <div className="min-w-0">
                      <div className="truncate font-medium text-foreground">
                        {line.headline}
                      </div>
                      <div className="mono text-[10.5px] text-muted-foreground">
                        {line.id}
                      </div>
                    </div>
                    <span className="mono shrink-0 font-medium text-foreground">
                      ${line.loss}
                    </span>
                  </div>
                ))}
              </div>
              {totalExposure && (
                <div className="flex items-center justify-between border-t border-border bg-secondary/50 px-3.5 py-2 text-[12px]">
                  <span className="text-muted-foreground">Combined exposure</span>
                  <span className="mono font-semibold text-foreground">
                    ${totalExposure}
                  </span>
                </div>
              )}
            </div>
          ) : (
            <div className="mono rounded-[6px] border border-border bg-secondary px-3.5 py-2.5 text-[12px] text-foreground">
              {summaryLine}
            </div>
          )}

          <div className="flex items-start gap-2.5 rounded-[6px] border border-warning/30 bg-warning/8 px-3.5 py-3 text-[12px] text-warning">
            <AlertTriangle className="mt-0.5 size-4 shrink-0" />
            <span>
              <strong>Permanent audit record.</strong> Your identity, timestamp,
              and written rationale cannot be altered or undone once recorded.
            </span>
          </div>

          <div className="space-y-2">
            <label htmlFor="reason-modal-input" className="micro-label block">
              Written rationale
            </label>
            <textarea
              id="reason-modal-input"
              rows={3}
              autoFocus
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Summarize the supporting evidence or policy basis for this decision."
              className="w-full rounded-[6px] border border-input bg-card px-3.5 py-2.5 text-[13px] text-foreground placeholder:text-muted-foreground/75 focus-visible:border-foreground focus-visible:ring-1 focus-visible:ring-foreground/25 outline-none"
            />
            <div className="flex justify-between text-[11px] text-muted-foreground mono">
              <span>
                {trimmed.length < 8
                  ? `${8 - trimmed.length} more characters required`
                  : "Ready to record"}
              </span>
              <span>{trimmed.length}/500</span>
            </div>
          </div>
        </div>

        <div className="flex items-center justify-end gap-2.5 border-t border-border bg-secondary/50 px-6 py-4">
          <Button variant="outline" size="sm" onClick={onCancel}>
            Cancel
          </Button>
          <Button
            variant={decisionVariant}
            size="sm"
            disabled={trimmed.length < 8 || trimmed.length > 500}
            onClick={() => onConfirm(trimmed)}
          >
            {actionLabel}
          </Button>
        </div>
      </div>
    </div>
  );
}
