import { useEffect, useMemo, useState } from "react";
import {
  Activity,
  CheckSquare,
  CornerDownLeft,
  FileText,
  ListChecks,
  Moon,
  Plus,
  Search,
  Sun,
} from "lucide-react";

import type { InvestigationRecord } from "@/api";

interface CommandItem {
  id: string;
  group: string;
  label: string;
  hint?: string;
  icon: React.ReactNode;
  run: () => void;
}

export function CommandPalette({
  open,
  onClose,
  items,
  theme,
  canCreate,
  onNavigate,
  onSelectCase,
  onCreateNew,
  onToggleTheme,
}: {
  open: boolean;
  onClose: () => void;
  items: InvestigationRecord[];
  theme: "light" | "dark";
  canCreate: boolean;
  onNavigate: (view: "list" | "queue" | "system") => void;
  onSelectCase: (id: string) => void;
  onCreateNew: () => void;
  onToggleTheme: () => void;
}) {
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);

  useEffect(() => {
    if (open) {
      setQuery("");
      setActiveIndex(0);
    }
  }, [open]);

  const commands = useMemo<CommandItem[]>(() => {
    const base: CommandItem[] = [
      {
        id: "nav-list",
        group: "Navigation",
        label: "Go to Investigations",
        icon: <ListChecks className="size-4" />,
        run: () => onNavigate("list"),
      },
      {
        id: "nav-queue",
        group: "Navigation",
        label: "Go to Approvals",
        icon: <CheckSquare className="size-4" />,
        run: () => onNavigate("queue"),
      },
      {
        id: "nav-audit",
        group: "Navigation",
        label: "Go to Audit & System",
        icon: <Activity className="size-4" />,
        run: () => onNavigate("system"),
      },
      {
        id: "act-theme",
        group: "Actions",
        label: `Switch to ${theme === "dark" ? "light" : "dark"} mode`,
        icon: theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />,
        run: onToggleTheme,
      },
    ];
    if (canCreate) {
      base.splice(3, 0, {
        id: "act-new",
        group: "Actions",
        label: "New investigation",
        icon: <Plus className="size-4" />,
        run: onCreateNew,
      });
    }
    const cases: CommandItem[] = items.slice(0, 12).map((inv) => ({
      id: `case-${inv.investigation_id}`,
      group: "Investigations",
      label: inv.headline,
      hint: inv.affected_tickers[0] ?? inv.investigation_id,
      icon: <FileText className="size-4" />,
      run: () => onSelectCase(inv.investigation_id),
    }));
    const all = [...base, ...cases];
    const q = query.trim().toLowerCase();
    if (!q) return all;
    return all.filter(
      (c) =>
        c.label.toLowerCase().includes(q) ||
        (c.hint && c.hint.toLowerCase().includes(q)) ||
        c.group.toLowerCase().includes(q)
    );
  }, [items, theme, canCreate, query, onNavigate, onSelectCase, onCreateNew, onToggleTheme]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        setActiveIndex((i) => Math.min(commands.length - 1, i + 1));
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setActiveIndex((i) => Math.max(0, i - 1));
      } else if (e.key === "Enter" && commands[activeIndex]) {
        e.preventDefault();
        commands[activeIndex].run();
        onClose();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, commands, activeIndex, onClose]);

  if (!open) return null;

  const groups = Array.from(new Set(commands.map((c) => c.group)));

  let cursor = -1;

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/45 px-4 pt-[14vh]"
      role="dialog"
      aria-modal="true"
      aria-label="Command menu"
      onClick={onClose}
    >
      <div
        className="surface-sheet w-full max-w-[540px] overflow-hidden rounded-[12px] motion-view"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-3 border-b border-border px-4 py-3">
          <Search className="size-4 shrink-0 text-muted-foreground" />
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Jump to view, ticker, or action…"
            className="h-7 w-full bg-transparent text-[13.5px] text-foreground placeholder:text-muted-foreground outline-none"
          />
          <kbd className="mono hidden rounded-[4px] border border-border bg-secondary px-1.5 py-0.5 text-[10px] text-muted-foreground sm:inline">
            ESC
          </kbd>
        </div>

        <div className="max-h-[340px] overflow-y-auto p-2">
          {commands.length === 0 ? (
            <p className="px-3 py-8 text-center text-[13px] text-muted-foreground">
              No matching commands or investigations.
            </p>
          ) : (
            groups.map((group) => (
              <div key={group} className="mb-2 last:mb-0">
                <div className="micro-label px-3 py-1.5">{group}</div>
                {commands
                  .filter((c) => c.group === group)
                  .map((cmd) => {
                    cursor += 1;
                    const idx = cursor;
                    const active = idx === activeIndex;
                    return (
                      <button
                        key={cmd.id}
                        type="button"
                        onMouseEnter={() => setActiveIndex(idx)}
                        onClick={() => {
                          cmd.run();
                          onClose();
                        }}
                        className={`flex w-full cursor-pointer items-center gap-3 rounded-[6px] px-3 py-2 text-left text-[13px] ${
                          active
                            ? "bg-secondary text-foreground"
                            : "text-muted-foreground hover:text-foreground"
                        }`}
                      >
                        <span className="shrink-0 opacity-75">{cmd.icon}</span>
                        <span className="min-w-0 flex-1 truncate font-medium text-foreground">
                          {cmd.label}
                        </span>
                        {cmd.hint && (
                          <span className="mono shrink-0 text-[11px] text-muted-foreground">
                            {cmd.hint}
                          </span>
                        )}
                        {active && (
                          <CornerDownLeft className="size-3.5 shrink-0 text-muted-foreground" />
                        )}
                      </button>
                    );
                  })}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
