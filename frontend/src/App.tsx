import { FormEvent, useState } from "react";
import {
  Actor,
  AuditVerification,
  InvestigationRecord,
  SystemStatus,
  api,
  isSafeHttpUrl,
} from "./api";

const DISCLAIMER =
  "Decision-support demonstration — not a trading or investment instruction.";

export default function App() {
  const [actor, setActor] = useState<Actor | null>(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);

  const [items, setItems] = useState<InvestigationRecord[]>([]);
  const [selected, setSelected] = useState<InvestigationRecord | null>(null);
  const [audit, setAudit] = useState<AuditVerification | null>(null);
  const [status, setStatus] = useState<SystemStatus | null>(null);

  const [headline, setHeadline] = useState("Apple faces new supply chain sanctions");
  const [approvalReason, setApprovalReason] = useState("");

  async function refreshAll() {
    const [invRes, auditRes, sysRes] = await Promise.all([
      api.listInvestigations(),
      api.verifyAudit(),
      api.systemStatus(),
    ]);
    setItems(invRes.items);
    setAudit(auditRes);
    setStatus(sysRes);
  }

  async function handleLogin(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const res = await api.login(username, password);
      api.setTokens(res.access_token, res.csrf_token);
      setActor(res.actor);
      setPassword("");
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed");
    }
  }

  async function handleLogout() {
    await api.logout().catch(() => undefined);
    api.setTokens(null, null);
    setActor(null);
    setItems([]);
    setSelected(null);
    setAudit(null);
    setStatus(null);
  }

  async function handleCreateInvestigation(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const created = await api.createInvestigation({
        headline,
        portfolio_name: "Demo Book (Fixture)",
        positions: [
          { ticker: "AAPL", quantity: 10, unit_price: 200, currency: "USD" },
          { ticker: "TSLA", quantity: 5, unit_price: 100, currency: "USD" },
        ],
      });
      await refreshAll();
      const detail = await api.getInvestigation(created.investigation_id);
      setSelected(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Investigation failed");
    }
  }

  async function handleApproval(decision: "approve" | "reject" | "request_more_evidence") {
    if (!selected) return;
    setError(null);
    try {
      await api.submitApproval(selected.investigation_id, {
        decision,
        reason: approvalReason,
        idempotency_key: `${selected.investigation_id}-${decision}-${Date.now()}`,
      });
      setApprovalReason("");
      const updated = await api.getInvestigation(selected.investigation_id);
      setSelected(updated);
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval action failed");
    }
  }

  async function handleReplay(mode: "exact" | "re_evaluate") {
    if (!selected) return;
    setError(null);
    try {
      await api.replay(selected.investigation_id, mode);
      const updated = await api.getInvestigation(selected.investigation_id);
      setSelected(updated);
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Replay failed");
    }
  }

  return (
    <div className="shell">
      <div className="banner" role="note">
        {DISCLAIMER}
      </div>

      <header className="header">
        <div>
          <h1>ARGUS</h1>
          <p className="subtitle">Evidence-First Financial Risk Control Plane</p>
        </div>
        {actor && (
          <div className="actor-bar">
            <span>
              {actor.username || actor.actor_id} ({actor.role})
            </span>
            <button onClick={refreshAll}>Refresh</button>
            <button onClick={handleLogout}>Sign Out</button>
          </div>
        )}
      </header>

      {error && <div className="alert error">{error}</div>}

      {!actor ? (
        <section className="card login-card">
          <h2>Sign In</h2>
          <p className="muted">
            Accounts are provisioned server-side. No default admin password is shipped.
          </p>
          <form onSubmit={handleLogin} className="stack">
            <label>
              Username
              <input
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                autoComplete="username"
                required
              />
            </label>
            <label>
              Password
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                required
              />
            </label>
            <button type="submit">Sign In</button>
          </form>
        </section>
      ) : (
        <main className="grid">
          <section className="card">
            <h2>System &amp; Audit Status</h2>
            {status && (
              <dl className="kv">
                <dt>Version</dt>
                <dd>{status.version} ({status.env})</dd>
                <dt>Active Policy</dt>
                <dd>{status.active_policy_version}</dd>
                <dt>ML Models Loaded</dt>
                <dd>
                  Embed: {status.embedding_model_loaded ? "Yes" : "Idle"} | Rerank:{" "}
                  {status.reranker_model_loaded ? "Yes" : "Idle"}
                </dd>
              </dl>
            )}
            {audit && (
              <div className={`badge ${audit.valid ? "ok" : "bad"}`}>
                Tamper-evident audit chain:{" "}
                {audit.valid
                  ? `VERIFIED (${audit.record_count} records)`
                  : `FAILED at seq ${audit.first_failing_sequence ?? "?"}: ${audit.error}`}
              </div>
            )}
          </section>

          <section className="card">
            <h2>Submit Investigation</h2>
            <p className="muted">
              Uses fixture portfolio only when running offline demo mode.
            </p>
            <form onSubmit={handleCreateInvestigation} className="stack">
              <label>
                Event Headline
                <input
                  value={headline}
                  onChange={(e) => setHeadline(e.target.value)}
                  maxLength={500}
                  required
                />
              </label>
              <button
                type="submit"
                disabled={actor.role === "viewer"}
              >
                Run Investigation
              </button>
            </form>
          </section>

          <section className="card wide">
            <h2>Investigations ({items.length})</h2>
            {items.length === 0 ? (
              <p className="muted">No investigations recorded yet.</p>
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>Headline</th>
                    <th>Tickers</th>
                    <th>Outcome</th>
                    <th>Expected Loss</th>
                    <th>Flags</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((item) => (
                    <tr
                      key={item.investigation_id}
                      onClick={() => api.getInvestigation(item.investigation_id).then(setSelected)}
                      className="clickable"
                    >
                      <td>{item.headline}</td>
                      <td>{item.affected_tickers.join(", ") || "—"}</td>
                      <td><span className="pill">{item.outcome}</span></td>
                      <td>${item.expected_loss} ({item.loss_pct_of_portfolio}%)</td>
                      <td>
                        {item.used_fixture_data && <span className="tag">FIXTURE</span>}
                        {item.fallback_used && <span className="tag warn">FALLBACK</span>}
                        {item.model_abstained && <span className="tag warn">ABSTAIN</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>

          {selected && (
            <section className="card wide">
              <h2>Decision Lineage — {selected.headline}</h2>
              <dl className="kv">
                <dt>Outcome / Machine</dt>
                <dd>{selected.outcome} (machine: {selected.machine_outcome})</dd>
                <dt>Entity Resolution</dt>
                <dd>{selected.resolution_status} — {selected.affected_tickers.join(", ") || "none"}</dd>
                <dt>Impact / Loss (Decimal)</dt>
                <dd>
                  drop={selected.drop_fraction ?? "abstained"} | ${selected.expected_loss} (
                  {selected.loss_pct_of_portfolio}%)
                </dd>
                <dt>Model Source</dt>
                <dd>{selected.severity_source}</dd>
                <dt>Policy Reasons</dt>
                <dd>{selected.policy_reasons.join(" | ") || "None"}</dd>
              </dl>

              <h3>Cited Evidence</h3>
              {selected.evidence.length === 0 ? (
                <p className="muted">No primary-source evidence attached.</p>
              ) : (
                <ul className="evidence-list">
                  {selected.evidence.map((ev) => (
                    <li key={ev.evidence_id}>
                      <strong>[{ev.evidence_id}]</strong> {ev.title} — {ev.section || "Section"}
                      {ev.locator ? ` (${ev.locator})` : ""} | hash: {ev.content_hash?.slice(0, 12) || "n/a"}
                      {isSafeHttpUrl(ev.url) && (
                        <>
                          {" "}
                          <a href={ev.url!} target="_blank" rel="noopener noreferrer">
                            Source
                          </a>
                        </>
                      )}
                    </li>
                  ))}
                </ul>
              )}

              <h3>Human Review &amp; Replay</h3>
              <div className="stack">
                <label>
                  Approval Reason (required for Approver actions)
                  <input
                    value={approvalReason}
                    onChange={(e) => setApprovalReason(e.target.value)}
                    placeholder="Document rationale for approve / reject / request evidence"
                  />
                </label>
                <div className="actions">
                  <button
                    disabled={actor.role !== "approver" && actor.role !== "admin"}
                    onClick={() => handleApproval("approve")}
                  >
                    Approve
                  </button>
                  <button
                    disabled={actor.role !== "approver" && actor.role !== "admin"}
                    onClick={() => handleApproval("reject")}
                  >
                    Reject
                  </button>
                  <button
                    disabled={actor.role !== "approver" && actor.role !== "admin"}
                    onClick={() => handleApproval("request_more_evidence")}
                  >
                    Request Evidence
                  </button>
                  <button
                    disabled={actor.role === "viewer"}
                    onClick={() => handleReplay("exact")}
                  >
                    Exact Replay
                  </button>
                  <button
                    disabled={actor.role === "viewer"}
                    onClick={() => handleReplay("re_evaluate")}
                  >
                    Re-evaluate
                  </button>
                </div>
              </div>

              {selected.replays.length > 0 && (
                <>
                  <h3>Replay History</h3>
                  <ul>
                    {selected.replays.map((rp) => (
                      <li key={rp.replay_id}>
                        {rp.mode} — match: {rp.exact_match ? "YES" : "NO"} |{" "}
                        {rp.original_outcome} → {rp.replay_outcome}{" "}
                        {rp.diffs.length > 0 ? `(${rp.diffs.join("; ")})` : ""}
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </section>
          )}
        </main>
      )}
    </div>
  );
}
