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

const API_BASE = "/api";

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
}

export const api = new ApiClient();
