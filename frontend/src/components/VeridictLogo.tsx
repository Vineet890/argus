/**
 * Veridict Mark — two poised, tapered geometric blades meeting at a sharp
 * apex, pairing full-density ink with a translucent architectural counterweight.
 * Zero enclosing box, zero floating dots, zero gradients.
 */
export function VeridictMark({
  size = 24,
  mono = false,
  className = "",
}: {
  size?: number;
  mono?: boolean;
  className?: string;
}) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 32 32"
      width={size}
      height={size}
      fill="none"
      className={className}
      aria-hidden="true"
    >
      <path d="M4.5 6.5H10.2L16 21.8L13.2 26.5L4.5 6.5Z" fill="currentColor" />
      <path
        d="M27.5 6.5H21.8L16 21.8L18.8 26.5L27.5 6.5Z"
        fill="currentColor"
        fillOpacity={mono ? 1 : 0.34}
      />
    </svg>
  );
}

export function VeridictLockup({
  size = 24,
  subtitle,
  mono = false,
  className = "",
}: {
  size?: number;
  subtitle?: string;
  mono?: boolean;
  className?: string;
}) {
  const wordSize =
    size >= 34
      ? "text-[32px]"
      : size >= 28
        ? "text-[26px]"
        : size >= 22
          ? "text-[22px]"
          : "text-[19px]";
  return (
    <span className={`inline-flex items-center gap-2.5 select-none ${className}`}>
      <VeridictMark size={size} mono={mono} className="shrink-0 text-foreground" />
      <span className="min-w-0 leading-none">
        <span
          className={`font-display block -translate-y-[1px] tracking-[-0.015em] text-foreground ${wordSize}`}
        >
          Veridict
        </span>
        {subtitle && (
          <span className="mt-1 block truncate text-[10.5px] font-sans tracking-[0.02em] text-muted-foreground">
            {subtitle}
          </span>
        )}
      </span>
    </span>
  );
}
