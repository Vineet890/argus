import { cn } from "@/lib/utils";

export function Mono({
  children,
  className,
  title,
}: {
  children: React.ReactNode;
  className?: string;
  title?: string;
}) {
  return (
    <span className={cn("mono", className)} title={title}>
      {children}
    </span>
  );
}
