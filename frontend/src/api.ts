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
  DEMO_COSTS,
  DEMO_INVESTIGATIONS,
  DEMO_SYSTEM_STATUS,
  DEMO_TRACE,
} from "./demo_data";

const API_BASE = "/api";
const DEMO_MODE = import.meta.env.VITE_DEMO_MODE === "true";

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

  setTokens(accessToken: string | null, csrfToken: string | null) {
    this.bearerToken = accessToken;
    this.csrfToken = csrfToken;
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    if (DEMO_MODE) {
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
        items: DEMO_INVESTIGATIONS,
        count: DEMO_INVESTIGATIONS.length,
      } as T;
    }
    if (path === "/investigations" && method === "POST") {
      const body = JSON.parse(init.body as string) as { headline: string };
      return { investigation_id: `inv-demo-new-${Date.now()}` } as T;
    }
    const detailMatch = path.match(/^\/investigations\/([^/]+)$/);
    if (detailMatch && method === "GET") {
      const item = DEMO_INVESTIGATIONS.find(
        (i) => i.investigation_id === decodeURIComponent(detailMatch[1])
      );
      if (item) return item as T;
    }
    const approvalMatch = path.match(/^\/investigations\/[^/]+\/approvals$/);
    if (approvalMatch && method === "POST") {
      return {
        action_id: `act-demo-${Date.now()}`,
        actor_id: DEMO_ACTOR.actor_id,
        actor_role: DEMO_ACTOR.role,
        decision: "approve",
        reason: "Demo approval recorded locally.",
        prior_outcome: "REVIEW_REQUIRED",
        resulting_outcome: "APPROVED",
        created_at: new Date().toISOString(),
      } as T;
    }
    const replayMatch = path.match(/^\/investigations\/[^/]+\/replay$/);
    if (replayMatch && method === "POST") {
      return {
        replay_id: `replay-demo-${Date.now()}`,
        mode: "re_evaluate",
        exact_match: true,
        policy_version: DEMO_SYSTEM_STATUS.active_policy_version,
        original_outcome: "REVIEW_REQUIRED",
        replay_outcome: "REVIEW_REQUIRED",
        original_expected_loss: "75.00",
        replay_expected_loss: "75.00",
        diffs: [],
        created_at: new Date().toISOString(),
      } as T;
    }
    if (path === "/audit/verify") {
      return DEMO_AUDIT_VERIFICATION as T;
    }
    const traceMatch = path.match(/^\/investigations\/([^/]+)\/trace$/);
    if (traceMatch && method === "GET") {
      const id = decodeURIComponent(traceMatch[1]);
      const trace = DEMO_TRACE[id];
      if (trace) return trace as T;
      throw new Error(`No demo trace for ${id}`);
    }
    if (path === "/system/costs") {
      return DEMO_COSTS as T;
    }
    if (path === "/system/status") {
      return DEMO_SYSTEM_STATUS as T;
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

export const api = new ApiClient();
