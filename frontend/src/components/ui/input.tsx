import * as React from "react";

import { cn } from "@/lib/utils";

function Input({ className, type, ...props }: React.ComponentProps<"input">) {
  return (
    <input
      type={type}
      data-slot="input"
      className={cn(
        "h-9 w-full min-w-0 rounded-[6px] border border-input bg-card px-3 py-1.5 text-[13px] text-foreground transition-colors duration-[150ms] outline-none placeholder:text-muted-foreground/75 disabled:pointer-events-none disabled:cursor-not-allowed disabled:opacity-50",
        "focus-visible:border-foreground focus-visible:ring-1 focus-visible:ring-foreground/25",
        className
      )}
      {...props}
    />
  );
}

export { Input };
