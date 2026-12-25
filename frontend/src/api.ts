export interface Actor {
  actor_id: string;
  actor_type: string;
  role: "viewer" | "analyst" | "approver" | "admin";
  tenant_id: string;
  username?: string | null;
}

export interface EvidenceProvenance {
  evidence_id: string;
  chunk_id: number | null;
  source_id: string;
  title: string;
  section: string | null;
  locator: string | null;
  content_hash: string | null;
  url: string | null;
  rerank_score: number | null;
}

export interface ApprovalRecord {
  action_id: string;
  actor_id: string;
  actor_role: string;
  decision: string;
  reason: string;
  prior_outcome: string;
  resulting_outcome: string;
  created_at: string;
}

export interface ReplayRecord {
  replay_id: string;
  mode: "exact" | "re_evaluate";
  exact_match: boolean;
  policy_version: string;
  original_outcome: string;
  replay_outcome: string;
  original_expected_loss: string | null;
  replay_expected_loss: string | null;
  diffs: string[];
  created_at: string;
}

export interface InvestigationRecord {
  investigation_id: string;
  event_id: string;
  headline: string;
  owner_id: string;
  status: string;
  outcome: string;
  machine_outcome: string;
  policy_version: string;
  affected_tickers: string[];
  resolution_status: string;
  drop_fraction: number | null;
  expected_loss: string;
  loss_pct_of_portfolio: string;
  severity_source: string;
  model_abstained: boolean;
  fallback_used: boolean;
  used_fixture_data: boolean;
  policy_reasons: string[];
  policy_flags: string[];
  evidence: EvidenceProvenance[];
  approvals: ApprovalRecord[];
  replays: ReplayRecord[];
  disclaimer: string;
  created_at: string;
}

// Backend list serialization can emit sparse records ({}); normalize so
// views never dereference missing fields.
export function normalizeInvestigation(item: InvestigationRecord): InvestigationRecord {
  const i = (item ?? {}) as InvestigationRecord;
  return {
    investigation_id: i.investigation_id ?? "",
    event_id: i.event_id ?? "",
    headline: i.headline ?? "—",
    owner_id: i.owner_id ?? "",
    status: i.status ?? "",
    outcome: i.outcome ?? "—",
    machine_outcome: i.machine_outcome ?? "",
    policy_version: i.policy_version ?? "",
    affected_tickers: i.affected_tickers ?? [],
    resolution_status: i.resolution_status ?? "",
    drop_fraction: i.drop_fraction ?? null,
    expected_loss: i.expected_loss ?? "0.00",
    loss_pct_of_portfolio: i.loss_pct_of_portfolio ?? "0.00",
    severity_source: i.severity_source ?? "",
    model_abstained: i.model_abstained ?? false,
    fallback_used: i.fallback_used ?? false,
    used_fixture_data: i.used_fixture_data ?? false,
    policy_reasons: i.policy_reasons ?? [],
    policy_flags: i.policy_flags ?? [],
    evidence: i.evidence ?? [],
    approvals: i.approvals ?? [],
    replays: i.replays ?? [],
    disclaimer: i.disclaimer ?? "",
    created_at: i.created_at ?? "",
  };
}

export interface AuditVerification {
  valid: boolean;
  record_count: number;
  head_sequence: number | null;
  head_hash: string | null;
  first_failing_sequence: number | null;
  error: string | null;
  checkpoint_verified: boolean | null;
}

export interface TraceSpan {
  span_id: string;
  parent_span_id: string | null;
  trace_id: string;
  name: string;
  kind: "node" | "gateway";
  started_at: string;
  finished_at: string | null;
  latency_ms: number | null;
  status: string;
  error_message: string | null;
  tokens_in: number;
  tokens_out: number;
  estimated_cost_usd: number;
  provider: string | null;
  model: string | null;
  trigger: string | null;
  attributes: Record<string, unknown>;
}

export interface TraceResult {
  trace: {
    trace_id: string;
    investigation_id: string;
    started_at: string;
    finished_at: string | null;
    total_latency_ms: number | null;
    status: string;
    total_tokens_in: number;
    total_tokens_out: number;
    total_cost_usd: number;
    error_message: string | null;
  };
  spans: TraceSpan[];
}

export interface CostSummary {
  investigation_count: number;
  total_tokens_in: number;
  total_tokens_out: number;
  total_cost_usd: number;
}

export interface SystemStatus {
  service: string;
  version: string;
  env: string;
  active_policy_version: string;
  embedding_model_loaded: boolean;
  reranker_model_loaded: boolean;
  audit_note: string;
  disclaimer: string;
}

import {
  DEMO_ACTOR,
  DEMO_AUDIT_VERIFICATION,
  DEMO_CHAIN_BLOCKS,
  DEMO_COSTS,
  DEMO_FILINGS,
  DEMO_INVESTIGATIONS,
  DEMO_NOTIFICATIONS,
  DEMO_SYSTEM_STATUS,
  DEMO_TRACE,
  DEMO_WATCHLIST,
} from "./demo_data";

const API_BASE = "/api";
const BUILD_DEMO_MODE = import.meta.env.VITE_DEMO_MODE === "true";

export function isSafeHttpUrl(url: string | null | undefined): boolean {
  if (!url) return false;
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" || parsed.protocol === "http:";
  } catch {
    return false;
  }
}

export class ApiClient {
  private csrfToken: string | null = null;
  private bearerToken: string | null = null;
  private previewDemo = BUILD_DEMO_MODE;
  private demoWatchlist = [...DEMO_WATCHLIST];
  private demoInvestigations = [...DEMO_INVESTIGATIONS];

  setDemoPreview(enabled: boolean) {
    this.previewDemo = BUILD_DEMO_MODE || enabled;
  }

  isDemoActive(): boolean {
    return this.previewDemo;
  }

  setTokens(accessToken: string | null, csrfToken: string | null) {
    this.bearerToken = accessToken;
    this.csrfToken = csrfToken;
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    if (this.previewDemo) {
      return this.demoFallback<T>(path, init);
    }
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
      ...((init.headers as Record<string, string>) || {}),
    };
    if (this.bearerToken) {
      headers.Authorization = `Bearer ${this.bearerToken}`;
    }
    if (this.csrfToken && init.method && init.method !== "GET") {
      headers["X-CSRF-Token"] = this.csrfToken;
    }
    const resp = await fetch(`${API_BASE}${path}`, {
      ...init,
      credentials: "include",
      headers,
    });
    const body = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(body.detail || `Request failed (${resp.status})`);
    }
    return body as T;
  }

  private demoFallback<T>(path: string, init: RequestInit): T {
    const method = (init.method || "GET").toUpperCase();
    if (path === "/auth/login" && method === "POST") {
      return {
        access_token: "demo-token",
        csrf_token: "demo-csrf",
        actor: DEMO_ACTOR,
      } as T;
    }
    if (path === "/auth/logout") {
      return { status: "ok" } as T;
    }
    if (path.startsWith("/investigations?")) {
      return {
        items: this.demoInvestigations,
        count: this.demoInvestigations.length,
      } as T;
    }
    if (path === "/investigations" && method === "POST") {
      const body = JSON.parse(init.body as string) as {
        headline: string;
        positions?: Array<{ ticker: string }>;
      };
      const id = `inv-demo-${Date.now().toString().slice(-6)}`;
      const tickers = (body.positions ?? []).map((p) => p.ticker);
      this.demoInvestigations = [
        {
          investigation_id: id,
          event_id: `evt-${Date.now().toString().slice(-4)}`,
          headline: body.headline,
          owner_id: DEMO_ACTOR.username || DEMO_ACTOR.actor_id,
          status: "awaiting_review",
          outcome: "REVIEW_REQUIRED",
          machine_outcome: "REVIEW_REQUIRED",
          policy_version: DEMO_SYSTEM_STATUS.active_policy_version,
          affected_tickers: tickers,
          resolution_status: tickers.length ? "RESOLVED" : "UNRESOLVED",
          drop_fraction: 0.025,
          expected_loss: "62.50",
          loss_pct_of_portfolio: "2.50",
          severity_source: "demo:sandbox",
          model_abstained: false,
          fallback_used: false,
          used_fixture_data: true,
          policy_reasons: ["Created in local client-side demo sandbox."],
          policy_flags: [],
          evidence: [],
          approvals: [],
          replays: [],
          disclaimer: DEMO_SYSTEM_STATUS.disclaimer,
          created_at: new Date().toISOString(),
        },
        ...this.demoInvestigations,
      ];
      return { investigation_id: id } as T;
    }
    const detailMatch = path.match(/^\/investigations\/([^/]+)$/);
    if (detailMatch && method === "GET") {
      const id = decodeURIComponent(detailMatch[1]);
      const item = this.demoInvestigations.find((i) => i.investigation_id === id);
      if (item) return item as T;
    }
    const approvalMatch = path.match(/^\/investigations\/([^/]+)\/approvals$/);
    if (approvalMatch && method === "POST") {
      const id = decodeURIComponent(approvalMatch[1]);
      const body = JSON.parse(init.body as string) as {
        decision: "approve" | "reject" | "request_more_evidence";
        reason: string;
      };
      const resulting =
        body.decision === "approve"
          ? "APPROVED"
          : body.decision === "reject"
            ? "REJECTED"
            : "REVIEW_REQUIRED";
      const rec: ApprovalRecord = {
        action_id: `act-demo-${Date.now().toString().slice(-5)}`,
        actor_id: DEMO_ACTOR.username || DEMO_ACTOR.actor_id,
        actor_role: DEMO_ACTOR.role,
        decision: body.decision,
        reason: body.reason,
        prior_outcome: "REVIEW_REQUIRED",
        resulting_outcome: resulting,
        created_at: new Date().toISOString(),
      };
      this.demoInvestigations = this.demoInvestigations.map((i) =>
        i.investigation_id === id
          ? {
              ...i,
              outcome: resulting,
              status: body.decision === "request_more_evidence" ? "awaiting_review" : "closed",
              approvals: [rec, ...i.approvals],
            }
          : i
      );
      return rec as T;
    }
    const replayMatch = path.match(/^\/investigations\/([^/]+)\/replay$/);
    if (replayMatch && method === "POST") {
      const id = decodeURIComponent(replayMatch[1]);
      const body = JSON.parse(init.body as string) as { mode: "exact" | "re_evaluate" };
      const target = this.demoInvestigations.find((i) => i.investigation_id === id);
      const rec: ReplayRecord = {
        replay_id: `rpl-demo-${Date.now().toString().slice(-5)}`,
        mode: body.mode,
        exact_match: true,
        policy_version: DEMO_SYSTEM_STATUS.active_policy_version,
        original_outcome: target?.outcome ?? "REVIEW_REQUIRED",
        replay_outcome: target?.outcome ?? "REVIEW_REQUIRED",
        original_expected_loss: target?.expected_loss ?? "0.00",
        replay_expected_loss: target?.expected_loss ?? "0.00",
        diffs: [],
        created_at: new Date().toISOString(),
      };
      this.demoInvestigations = this.demoInvestigations.map((i) =>
        i.investigation_id === id ? { ...i, replays: [rec, ...i.replays] } : i
      );
      return rec as T;
    }
    if (path === "/audit/verify") {
      return DEMO_AUDIT_VERIFICATION as T;
    }
    if (path.startsWith("/audit/events")) {
      return {
        items: DEMO_CHAIN_BLOCKS.map((b) => ({
          sequence: b.seq,
          event_type: b.kind,
          actor_id: b.actor,
          prev_hash: b.prev,
          record_hash: b.hash,
          occurred_at: b.ts,
        })),
        count: DEMO_CHAIN_BLOCKS.length,
      } as T;
    }
    const traceMatch = path.match(/^\/investigations\/([^/]+)\/trace$/);
    if (traceMatch && method === "GET") {
      const id = decodeURIComponent(traceMatch[1]);
      const trace = DEMO_TRACE[id] ?? DEMO_TRACE["inv-2026-0411-aapl"];
      if (trace) return trace as T;
      throw new Error(`No demo trace for ${id}`);
    }
    if (path === "/system/costs") {
      return DEMO_COSTS as T;
    }
    if (path === "/system/status") {
      return DEMO_SYSTEM_STATUS as T;
    }
    if (path.startsWith("/events?")) {
      return { items: DEMO_NOTIFICATIONS, next_cursor: null } as T;
    }
    if (path === "/events/unread-count") {
      return { unread: DEMO_NOTIFICATIONS.filter((n) => !n.read).length } as T;
    }
    if (path === "/watchlist" && method === "GET") {
      return { items: this.demoWatchlist } as T;
    }
    if (path === "/watchlist" && method === "POST") {
      const body = JSON.parse(init.body as string) as { issuer_ticker: string };
      const ticker = body.issuer_ticker.toUpperCase().trim();
      const entry: WatchlistEntry = {
        id: `wl-${Date.now().toString().slice(-4)}`,
        issuer_ticker: ticker,
        added_by: DEMO_ACTOR.username || DEMO_ACTOR.actor_id,
        added_at: new Date().toISOString(),
      };
      this.demoWatchlist = [entry, ...this.demoWatchlist.filter((w) => w.issuer_ticker !== ticker)];
      return entry as T;
    }
    const wlDel = path.match(/^\/watchlist\/([^/]+)$/);
    if (wlDel && method === "DELETE") {
      const id = decodeURIComponent(wlDel[1]);
      this.demoWatchlist = this.demoWatchlist.filter((w) => w.id !== id);
      return undefined as T;
    }
    const filMatch = path.match(/^\/filings\/([^/]+)$/);
    if (filMatch && method === "GET") {
      const ticker = decodeURIComponent(filMatch[1]).toUpperCase();
      return { issuer: ticker, filings: DEMO_FILINGS[ticker] ?? [] } as T;
    }
    if (path.endsWith("/read") || path === "/events/read-all" || path === "/events/read-state") {
      return { marked: 0 } as T;
    }
    throw new Error(`Demo mode does not support ${method} ${path}`);
  }

  login(username: string, password: string) {
    return this.request<{ access_token: string; csrf_token: string; actor: Actor }>(
      "/auth/login",
      { method: "POST", body: JSON.stringify({ username, password }) }
    );
  }

  logout() {
    return this.request<{ status: string }>("/auth/logout", { method: "POST" });
  }

  listInvestigations() {
    return this.request<{ items: InvestigationRecord[]; count: number }>(
      "/investigations?limit=50"
    );
  }

  createInvestigation(payload: {
    headline: string;
    portfolio_name: string;
    positions: Array<{ ticker: string; quantity: number; unit_price: number; currency: string }>;
  }) {
    return this.request<{ investigation_id: string }>("/investigations", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  getInvestigation(id: string) {
    return this.request<InvestigationRecord>(`/investigations/${encodeURIComponent(id)}`);
  }

  getTrace(id: string) {
    return this.request<TraceResult>(
      `/investigations/${encodeURIComponent(id)}/trace`
    );
  }

  getCosts() {
    return this.request<CostSummary>("/system/costs");
  }

  submitApproval(
    id: string,
    payload: { decision: "approve" | "reject" | "request_more_evidence"; reason: string; idempotency_key: string }
  ) {
    return this.request<ApprovalRecord>(
      `/investigations/${encodeURIComponent(id)}/approvals`,
      { method: "POST", body: JSON.stringify(payload) }
    );
  }

  replay(id: string, mode: "exact" | "re_evaluate") {
    return this.request<ReplayRecord>(
      `/investigations/${encodeURIComponent(id)}/replay`,
      { method: "POST", body: JSON.stringify({ mode }) }
    );
  }

  verifyAudit() {
    return this.request<AuditVerification>("/audit/verify");
  }

  listAuditEvents(limit = 5) {
    return this.request<{ items: AuditEventRecord[]; count: number }>(
      `/audit/events?limit=${limit}`
    );
  }

  systemStatus() {
    return this.request<SystemStatus>("/system/status");
  }

  // --- Notifications ---
  listEvents(since?: string | null, limit = 100) {
    const q = since ? `?since=${encodeURIComponent(since)}&limit=${limit}` : `?limit=${limit}`;
    return this.request<{ items: NotificationEvent[]; next_cursor: string | null }>(`/events${q}`);
  }
  unreadCount() {
    return this.request<{ unread: number }>("/events/unread-count");
  }
  markEventRead(eventId: string) {
    return this.request<void>(`/events/${encodeURIComponent(eventId)}/read`, { method: "POST" });
  }
  markAllEventsRead() {
    return this.request<{ marked: number }>("/events/read-all", { method: "POST" });
  }
  dismissEvents() {
    return this.request<void>("/events/read-state", { method: "DELETE" });
  }
  listWatchlist() {
    return this.request<{ items: WatchlistEntry[] }>("/watchlist");
  }
  addWatchlist(issuerTicker: string) {
    return this.request<WatchlistEntry>("/watchlist", {
      method: "POST", body: JSON.stringify({ issuer_ticker: issuerTicker }),
    });
  }
  removeWatchlist(id: string) {
    return this.request<void>(`/watchlist/${encodeURIComponent(id)}`, { method: "DELETE" });
  }
  issuerFilings(ticker: string) {
    return this.request<{ issuer: string; filings: Filing[] }>(
      `/filings/${encodeURIComponent(ticker)}`
    );
  }
}

export interface NotificationEvent {
  event_id: string;
  event_type: "filing" | "market_move" | "approval" | "replay" | "chain_verify" | "job_recovery";
  severity: "info" | "warning" | "error" | null;
  title: string;
  body: string | null;
  data: Record<string, unknown>;
  audit_chain_seq: number | null;
  created_at: string | null;
  read: boolean;
}

export interface WatchlistEntry {
  id: string;
  issuer_ticker: string;
  added_by: string;
  added_at: string | null;
}

export interface Filing {
  source_id: string;
  title: string;
  url: string | null;
  published_at: string | null;
  accession: string | null;
  form: string | null;
}

export interface AuditEventRecord {
  sequence: number;
  event_type: string;
  actor_id?: string | null;
  prev_hash?: string | null;
  record_hash: string;
  occurred_at?: string | null;
}

export const api = new ApiClient();
