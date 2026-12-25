import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Bell,
  CheckCheck,
  ExternalLink,
  EyeOff,
  Pause,
  Play,
  X,
} from "lucide-react";

import { api, Filing, isSafeHttpUrl, NotificationEvent } from "@/api";
import { DEMO_NOTIFICATIONS } from "@/demo_data";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

const TYPE_LABEL: Record<string, string> = {
  filing: "Filings",
  market_move: "Market",
  approval: "System",
  replay: "System",
  chain_verify: "System",
  job_recovery: "System",
};

type Filter = "all" | "unread" | "filing" | "market_move" | "system";

function dayKey(iso: string | null): string {
  if (!iso) return "Earlier";
  const d = new Date(iso);
  const today = new Date();
  const yest = new Date(today);
  yest.setDate(today.getDate() - 1);
  if (d.toDateString() === today.toDateString()) return "Today";
  if (d.toDateString() === yest.toDateString()) return "Yesterday";
  return d.toISOString().slice(0, 10);
}

export function NotificationsBell({
  onCount,
  onSelectCase,
}: {
  onCount?: (n: number) => void;
  onSelectCase?: (id: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [unread, setUnread] = useState(0);
  const [paused, setPaused] = useState(false);
  const isDemo = api.isDemoActive();

  const refresh = useCallback(async () => {
    try {
      const r = await api.unreadCount();
      setUnread(r.unread);
      onCount?.(r.unread);
    } catch {
      /* ignore transient */
    }
  }, [onCount]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    if (isDemo || paused) return;
    const t = setInterval(refresh, 15000);
    return () => clearInterval(t);
  }, [refresh, paused, isDemo]);

  return (
    <>
      <Button
        variant="ghost"
        size="icon"
        onClick={() => {
          setOpen((o) => !o);
          refresh();
        }}
        aria-label={unread > 0 ? `Notifications (${unread} unread)` : "Notifications"}
        className="relative"
      >
        <Bell />
        {unread > 0 && (
          <span className="mono absolute -right-0.5 -top-0.5 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-signal px-1 text-[9.5px] font-semibold leading-none text-[#09090B]">
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </Button>

      {open && (
        <NotificationsDrawer
          onClose={() => setOpen(false)}
          paused={paused}
          onTogglePause={() => setPaused((p) => !p)}
          onCount={(n) => {
            setUnread(n);
            onCount?.(n);
          }}
          onSelectCase={onSelectCase}
        />
      )}
    </>
  );
}

function NotificationsDrawer({
  onClose,
  paused,
  onTogglePause,
  onCount,
  onSelectCase,
}: {
  onClose: () => void;
  paused: boolean;
  onTogglePause: () => void;
  onCount: (n: number) => void;
  onSelectCase?: (id: string) => void;
}) {
  const isDemo = api.isDemoActive();
  const [items, setItems] = useState<NotificationEvent[]>(
    isDemo ? [...DEMO_NOTIFICATIONS] : []
  );
  const [filter, setFilter] = useState<Filter>("all");
  const [filings, setFilings] = useState<Record<string, Filing[]>>({});
  const [dismissNotice, setDismissNotice] = useState(false);
  const cursor = useRef<string | null>(null);
  const esRef = useRef<EventSource | null>(null);

  const load = useCallback(async () => {
    if (isDemo) return;
    try {
      const r = await api.listEvents(cursor.current);
      if (r.items.length) {
        setItems((prev) => {
          const seen = new Set(prev.map((i) => i.event_id));
          return [...r.items.filter((i) => !seen.has(i.event_id)), ...prev];
        });
        cursor.current = r.next_cursor;
      }
      const c = await api.unreadCount();
      onCount(c.unread);
    } catch {
      /* keep current */
    }
  }, [onCount, isDemo]);

  useEffect(() => {
    if (isDemo || paused) return;
    load();
    const poll = setInterval(load, 30000);
    try {
      const since = cursor.current ? `?since=${encodeURIComponent(cursor.current)}` : "";
      const es = new EventSource(`/api/events/stream${since}`);
      esRef.current = es;
      es.onmessage = (m) => {
        try {
          cursor.current = m.lastEventId || cursor.current;
          const ev = JSON.parse(m.data) as NotificationEvent;
          setItems((prev) =>
            prev.some((i) => i.event_id === ev.event_id) ? prev : [ev, ...prev]
          );
          api
            .unreadCount()
            .then((c) => onCount(c.unread))
            .catch(() => undefined);
        } catch {
          /* ignore */
        }
      };
      es.onerror = () => undefined;
    } catch {
      /* fallback */
    }
    return () => {
      clearInterval(poll);
      esRef.current?.close();
      esRef.current = null;
    };
  }, [load, paused, onCount, isDemo]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const filtered = useMemo(
    () =>
      items.filter((i) => {
        if (filter === "all") return true;
        if (filter === "unread") return !i.read;
        if (filter === "system")
          return ["approval", "replay", "chain_verify", "job_recovery"].includes(
            i.event_type
          );
        return i.event_type === filter;
      }),
    [items, filter]
  );

  const grouped = useMemo(() => {
    const m = new Map<string, NotificationEvent[]>();
    for (const i of filtered) {
      const k = dayKey(i.created_at);
      m.set(k, [...(m.get(k) ?? []), i]);
    }
    return [...m.entries()];
  }, [filtered]);

  async function markRead(id: string) {
    if (!isDemo) await api.markEventRead(id).catch(() => undefined);
    setItems((prev) => {
      const next = prev.map((i) => (i.event_id === id ? { ...i, read: true } : i));
      onCount(next.filter((x) => !x.read).length);
      return next;
    });
  }

  async function markAll() {
    if (!isDemo) await api.markAllEventsRead().catch(() => undefined);
    setItems((prev) => prev.map((i) => ({ ...i, read: true })));
    onCount(0);
  }

  async function dismissAll() {
    if (!isDemo) await api.dismissEvents().catch(() => undefined);
    setItems([]);
    setDismissNotice(true);
    onCount(0);
  }

  async function openIssuer(ticker: string) {
    try {
      const r = await api.issuerFilings(ticker);
      setFilings((f) => ({ ...f, [ticker]: r.filings }));
    } catch {
      setFilings((f) => ({ ...f, [ticker]: [] }));
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/40">
      <button
        type="button"
        className="flex-1 cursor-default"
        aria-label="Close notifications"
        onClick={onClose}
      />
      <aside
        className="drawer-in flex h-full w-full max-w-[420px] flex-col border-l border-border bg-card shadow-[var(--shadow-window)]"
        role="dialog"
        aria-modal="true"
        aria-label="Notifications"
      >
        <div className="flex h-[56px] shrink-0 items-center justify-between border-b border-border px-6">
          <div className="flex items-center gap-2.5">
            <span className="text-[14px] font-semibold text-foreground">
              Notifications
            </span>
            <span className="text-[11px] text-muted-foreground">
              {paused ? "Paused" : isDemo ? "Sample" : "Live"}
            </span>
          </div>
          <div className="flex items-center gap-1">
            <Button variant="ghost" size="icon" onClick={onTogglePause} aria-label={paused ? "Resume" : "Pause"}>
              {paused ? <Play /> : <Pause />}
            </Button>
            <Button variant="ghost" size="icon" onClick={markAll} aria-label="Mark all read">
              <CheckCheck />
            </Button>
            <Button variant="ghost" size="icon" onClick={dismissAll} aria-label="Dismiss view">
              <EyeOff />
            </Button>
            <Button variant="ghost" size="icon" onClick={onClose} aria-label="Close">
              <X />
            </Button>
          </div>
        </div>

        {/* Clean underline filters */}
        <div className="flex shrink-0 items-center gap-5 overflow-x-auto border-b border-border px-6">
          {(
            [
              { id: "all", label: "All" },
              { id: "unread", label: "Unread" },
              { id: "filing", label: "Filings" },
              { id: "market_move", label: "Market" },
              { id: "system", label: "System" },
            ] as const
          ).map((f) => {
            const active = filter === f.id;
            return (
              <button
                key={f.id}
                onClick={() => setFilter(f.id)}
                className={`relative cursor-pointer whitespace-nowrap py-3 text-[12px] font-medium transition-colors duration-[150ms] ${
                  active ? "text-foreground" : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {f.label}
                {active && (
                  <span className="absolute inset-x-0 bottom-[-1px] h-[2px] bg-foreground" />
                )}
              </button>
            );
          })}
        </div>

        {/* Open hairline-divided alert feed (no nested boxes) */}
        <div className="flex-1 overflow-y-auto px-6 py-5">
          {grouped.length === 0 ? (
            <div className="py-12 text-center">
              <p className="text-[13.5px] font-medium text-foreground">
                {dismissNotice ? "Inbox cleared" : "No notifications"}
              </p>
              <p className="mt-1.5 text-[12.5px] text-muted-foreground">
                {dismissNotice
                  ? "Clearing hides alerts from view without removing audit records."
                  : "New events matching this filter will appear here."}
              </p>
            </div>
          ) : (
            <div className="space-y-6">
              {grouped.map(([day, evs]) => (
                <div key={day}>
                  <div className="micro-label mb-2">{day}</div>
                  <div className="divide-y divide-border border-t border-border">
                    {evs.map((ev) => {
                      const issuer =
                        typeof ev.data?.issuer === "string" ? ev.data.issuer : null;
                      return (
                        <div
                          key={ev.event_id}
                          className={`py-4 text-[12.5px] ${ev.read ? "opacity-65" : ""}`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="min-w-0 font-medium text-foreground">
                              {!ev.read && (
                                <span
                                  className="mr-2 inline-block size-1.5 rounded-full bg-signal align-middle"
                                  aria-label="Unread"
                                />
                              )}
                              {ev.title}
                            </div>
                            {!ev.read && (
                              <button
                                onClick={() => markRead(ev.event_id)}
                                className="shrink-0 cursor-pointer text-[11px] text-muted-foreground hover:text-foreground"
                              >
                                Mark read
                              </button>
                            )}
                          </div>
                          {ev.body && (
                            <p className="mt-1 text-[12px] text-muted-foreground">
                              {ev.body}
                            </p>
                          )}
                          <div className="mt-2.5 flex flex-wrap items-center gap-2">
                            <Badge variant="outline" className="text-[10.5px]">
                              {TYPE_LABEL[ev.event_type] ?? ev.event_type}
                            </Badge>
                            {ev.severity === "warning" && (
                              <Badge variant="warning" className="text-[10.5px]">
                                Attention
                              </Badge>
                            )}
                            {typeof ev.data?.investigation_id === "string" && onSelectCase && (
                              <button
                                className="ml-auto cursor-pointer text-[11.5px] font-medium text-foreground hover:underline"
                                onClick={() => {
                                  onSelectCase(String(ev.data.investigation_id));
                                  onClose();
                                }}
                              >
                                Open case →
                              </button>
                            )}
                            {issuer && typeof ev.data?.investigation_id !== "string" && (
                              <button
                                className="ml-auto cursor-pointer text-[11.5px] font-medium text-muted-foreground hover:text-foreground"
                                onClick={() => openIssuer(issuer)}
                              >
                                View filings →
                              </button>
                            )}
                          </div>

                          {issuer && filings[issuer] && (
                            <div className="mt-3 space-y-1.5 border-l-2 border-border pl-3">
                              {filings[issuer].length === 0 ? (
                                <p className="text-[11.5px] text-muted-foreground">
                                  No indexed filings for {issuer}.
                                </p>
                              ) : (
                                filings[issuer].map((f) => (
                                  <div key={f.source_id} className="text-[11.5px]">
                                    {isSafeHttpUrl(f.url) ? (
                                      <a
                                        href={f.url!}
                                        target="_blank"
                                        rel="noopener noreferrer"
                                        className="inline-flex items-center gap-1 text-foreground hover:underline"
                                      >
                                        {f.title} <ExternalLink className="size-3" />
                                      </a>
                                    ) : (
                                      <span className="text-foreground">{f.title}</span>
                                    )}
                                  </div>
                                ))
                              )}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="shrink-0 border-t border-border px-6 py-3.5 text-[11px] text-muted-foreground">
          Dismissing hides alerts without deleting audit records.
        </div>
      </aside>
    </div>
  );
}
