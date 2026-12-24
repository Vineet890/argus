import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Bell, CheckCheck, ExternalLink, Pause, Play, Trash2, X } from "lucide-react";

import { api, Filing, NotificationEvent } from "../api";
import { DEMO_NOTIFICATIONS } from "../demo_data";
import { Badge } from "../components/ui/badge";
import { Button } from "../components/ui/button";

const DEMO_MODE = import.meta.env.VITE_DEMO_MODE === "true";
const TYPE_LABEL: Record<string, string> = {
  filing: "Filings", market_move: "Market", approval: "System",
  replay: "System", chain_verify: "System", job_recovery: "System",
};

type Filter = "all" | "unread" | "filing" | "market_move" | "system";

function dayKey(iso: string | null): string {
  if (!iso) return "Unknown";
  const d = new Date(iso);
  const today = new Date();
  const yest = new Date(today); yest.setDate(today.getDate() - 1);
  if (d.toDateString() === today.toDateString()) return "Today";
  if (d.toDateString() === yest.toDateString()) return "Yesterday";
  return d.toLocaleDateString();
}

export function NotificationsBell({ onCount }: { onCount: (n: number) => void }) {
  const [open, setOpen] = useState(false);
  const [unread, setUnread] = useState(0);
  const [paused, setPaused] = useState(false);

  const refresh = useCallback(async () => {
    if (DEMO_MODE) { setUnread(0); onCount(0); return; }
    try {
      const r = await api.unreadCount();
      setUnread(r.unread); onCount(r.unread);
    } catch { /* fail-open */ }
  }, [onCount]);

  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => {
    if (DEMO_MODE || paused) return;
    const t = setInterval(refresh, 15000);
    return () => clearInterval(t);
  }, [refresh, paused]);

  return (
    <div className="relative">
      <Button variant="ghost" size="sm" onClick={() => { setOpen(o => !o); refresh(); }}
        aria-label="Notifications">
        <Bell className="h-4 w-4" />
        {unread > 0 && (
          <span className="absolute -top-1 -right-1 rounded-full bg-red-600 px-1.5 text-[10px] text-white">
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </Button>
      {open && (
        <NotificationsPanel
          onClose={() => setOpen(false)}
          paused={paused}
          onTogglePause={() => setPaused(p => !p)}
          onCount={(n) => { setUnread(n); onCount(n); }}
        />
      )}
    </div>
  );
}

function NotificationsPanel({ onClose, paused, onTogglePause, onCount }: {
  onClose: () => void;
  paused: boolean;
  onTogglePause: () => void;
  onCount: (n: number) => void;
}) {
  const [items, setItems] = useState<NotificationEvent[]>(
    DEMO_MODE ? [...DEMO_NOTIFICATIONS] as NotificationEvent[] : []);
  const [filter, setFilter] = useState<Filter>("all");
  const [filings, setFilings] = useState<Record<string, Filing[]>>({});
  const cursor = useRef<string | null>(null);
  const esRef = useRef<EventSource | null>(null);

  const load = useCallback(async () => {
    if (DEMO_MODE) return;  // demo: seeded events only, zero sockets
    try {
      const r = await api.listEvents(cursor.current);
      if (r.items.length) {
        setItems(prev => {
          const seen = new Set(prev.map(i => i.event_id));
          return [...r.items.filter(i => !seen.has(i.event_id)), ...prev];
        });
        cursor.current = r.next_cursor;
      }
      const c = await api.unreadCount();
      onCount(c.unread);
    } catch { /* fail-open */ }
  }, [onCount]);

  useEffect(() => {
    if (DEMO_MODE || paused) return;  // demo: zero sockets; pause: fully closed
    load();
    // SSE with composite cursor (since= carries created_at|event_id);
    // polling fallback every 30s. Cleanup on pause/unmount closes both.
    const poll = setInterval(load, 30000);
    try {
      const since = cursor.current ? `?since=${encodeURIComponent(cursor.current)}` : "";
      const es = new EventSource(`/api/events/stream${since}`);
      esRef.current = es;
      es.onmessage = (m) => {
        try {
          cursor.current = m.lastEventId || cursor.current;
          const ev = JSON.parse(m.data) as NotificationEvent;
          setItems(prev => prev.some(i => i.event_id === ev.event_id) ? prev : [ev, ...prev]);
          api.unreadCount().then(c => onCount(c.unread)).catch(() => {});
        } catch { /* ignore malformed */ }
      };
      es.onerror = () => { /* browser auto-reconnects with backoff */ };
    } catch { /* SSE unavailable → polling only */ }
    return () => { clearInterval(poll); esRef.current?.close(); esRef.current = null; };
  }, [load, paused, onCount]);

  const filtered = useMemo(() => items.filter(i => {
    if (filter === "all") return true;
    if (filter === "unread") return !i.read;
    if (filter === "system") return ["approval","replay","chain_verify","job_recovery"].includes(i.event_type);
    return i.event_type === filter;
  }), [items, filter]);

  const grouped = useMemo(() => {
    const m = new Map<string, NotificationEvent[]>();
    for (const i of filtered) {
      const k = dayKey(i.created_at);
      m.set(k, [...(m.get(k) ?? []), i]);
    }
    return [...m.entries()];
  }, [filtered]);

  async function markRead(id: string) {
    if (!DEMO_MODE) await api.markEventRead(id).catch(() => {});
    setItems(prev => prev.map(i => i.event_id === id ? { ...i, read: true } : i));
    api.unreadCount().then(c => onCount(c.unread)).catch(() => {});
  }
  async function markAll() {
    if (!DEMO_MODE) await api.markAllEventsRead().catch(() => {});
    setItems(prev => prev.map(i => ({ ...i, read: true })));
    onCount(0);
  }
  async function dismiss() {
    if (!DEMO_MODE) await api.dismissEvents().catch(() => {});
    setItems([]); onCount(0);
  }
  async function openIssuer(ticker: string) {
    try {
      const r = await api.issuerFilings(ticker);
      setFilings(f => ({ ...f, [ticker]: r.filings }));
    } catch { /* empty state shown */ }
  }

  return (
    <div className="absolute right-0 top-10 z-50 w-96 max-h-[32rem] overflow-y-auto rounded-lg border bg-popover shadow-lg">
      <div className="flex items-center justify-between border-b p-3">
        <span className="text-sm font-semibold">Notifications</span>
        <div className="flex gap-1">
          <Button variant="ghost" size="sm" onClick={onTogglePause}
            aria-label={paused ? "Resume" : "Pause"}>
            {paused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
          </Button>
          <Button variant="ghost" size="sm" onClick={markAll} aria-label="Mark all read">
            <CheckCheck className="h-3.5 w-3.5" />
          </Button>
          <Button variant="ghost" size="sm" onClick={dismiss} aria-label="Clear">
            <Trash2 className="h-3.5 w-3.5" />
          </Button>
          <Button variant="ghost" size="sm" onClick={onClose} aria-label="Close">
            <X className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>
      <div className="flex gap-1 border-b p-2">
        {(["all","unread","filing","market_move","system"] as Filter[]).map(f => (
          <button key={f} onClick={() => setFilter(f)}
            className={`rounded px-2 py-0.5 text-xs ${filter === f ? "bg-primary text-primary-foreground" : "hover:bg-muted"}`}>
            {f === "system" ? "System" : TYPE_LABEL[f] ?? f}
          </button>
        ))}
      </div>
      <div className="p-2">
        {grouped.length === 0 && (
          <p className="p-4 text-center text-sm text-muted-foreground">No notifications</p>
        )}
        {grouped.map(([day, evs]) => (
          <div key={day} className="mb-2">
            <p className="px-2 py-1 text-xs font-medium text-muted-foreground">{day}</p>
            {evs.map(ev => (
              <div key={ev.event_id}
                className={`mb-1 rounded border p-2 text-sm ${ev.read ? "opacity-60" : ""}`}>
                <div className="flex items-center justify-between">
                  <button className="text-left font-medium hover:underline"
                    onClick={() => {
                      const t = String(ev.data?.issuer ?? "");
                      if (t) openIssuer(t);
                      else markRead(ev.event_id);
                    }}>
                    {ev.title}
                    {(ev.data as Record<string, unknown>)?.is_demo ? " (demo)" : ""}
                  </button>
                  {!ev.read && (
                    <button onClick={() => markRead(ev.event_id)}
                      className="text-xs text-muted-foreground hover:text-foreground">
                      mark read
                    </button>
                  )}
                </div>
                {ev.body && <p className="mt-0.5 text-xs text-muted-foreground">{ev.body}</p>}
                <div className="mt-1 flex items-center gap-2">
                  <Badge variant="outline" className="text-[10px]">{TYPE_LABEL[ev.event_type] ?? ev.event_type}</Badge>
                  {ev.severity === "warning" && <Badge variant="destructive" className="text-[10px]">!</Badge>}
                  {typeof ev.data?.issuer === "string" && (
                    <button className="text-xs text-primary hover:underline"
                      onClick={() => openIssuer(String(ev.data.issuer))}>
                      issuer dossier
                    </button>
                  )}
                </div>
                {typeof ev.data?.issuer === "string" && filings[String(ev.data.issuer)] && (
                  <div className="mt-2 border-t pt-1">
                    {filings[String(ev.data.issuer)].length === 0 ? (
                      <p className="text-xs text-muted-foreground">
                        No cached filings — run EDGAR ingest to populate the dossier.
                      </p>
                    ) : filings[String(ev.data.issuer)].map(f => (
                      <a key={f.source_id} href={f.url ?? "#"} target="_blank" rel="noreferrer"
                        className="flex items-center gap-1 text-xs text-primary hover:underline">
                        {f.title} <ExternalLink className="h-3 w-3" />
                      </a>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}
