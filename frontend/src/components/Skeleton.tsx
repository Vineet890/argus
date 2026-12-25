import { cn } from "@/lib/utils";

/**
 * Shimmer-free structural placeholder bar for calm loading states.
 */
export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={cn("h-3.5 rounded-[4px] bg-secondary", className)}
    />
  );
}
