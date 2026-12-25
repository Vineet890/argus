import { useEffect, useState } from "react";
import { ArrowRight, Moon, RefreshCw, Sun } from "lucide-react";

import { FlowDiagram } from "@/components/FlowDiagram";
import { OutcomeBadge } from "@/components/OutcomeBadge";
import { SeverityChip, deriveSeverity } from "@/components/SeverityBar";
import { VeridictLockup, VeridictMark } from "@/components/VeridictLogo";
import { Button } from "@/components/ui/button";
import { DEMO_CHAIN_BLOCKS, DEMO_INVESTIGATIONS } from "@/demo_data";
import { Reveal } from "@/lib/motion";

interface Props {
  theme: "light" | "dark";
  onToggleTheme: () => void;
  onEnterDemo: () => void;
  onSignIn: () => void;
}

type WindowTab = "queue" | "case" | "approvals";

const METRICS = [
  { label: "Evidence recall", value: "100%", note: "Top-3 filing retrieval" },
  { label: "Prompt injection", value: "0%", note: "Unauthorized obedience" },
  { label: "False escalations", value: "0%", note: "Routine issuer updates" },
  { label: "Replay fidelity", value: "100%", note: "Identical re-evaluation" },
];

const PILLARS = [
  {
    index: "01",
    title: "Grounded in primary filings.",
    body: "Every risk assessment traces directly to indexed regulatory disclosures, exact section locators, and verifiable fingerprints.",
  },
  {
    index: "02",
    title: "Deterministic by design.",
    body: "Exposure calculations, policy thresholds, and escalations behave identically across every run and every review replay.",
  },
  {
    index: "03",
    title: "Built for human authority.",
    body: "Analysts investigate while designated approvers sign off with written rationale. Nothing is approved automatically.",
  },
];

const SECURITY_POINTS = [
  { label: "Access Control", value: "Role-based across four privilege tiers" },
  { label: "Authentication", value: "Hardened hashing and revocable sessions" },
  { label: "Audit Trail", value: "Append-only ledger with signed checkpoints" },
  { label: "Model Isolation", value: "No portfolio access, no autonomous actions" },
];

export function LandingView({
  theme,
  onToggleTheme,
  onEnterDemo,
  onSignIn,
}: Props) {
  const [tab, setTab] = useState<WindowTab>("queue");
  const [activeNav, setActiveNav] = useState<string>("");
  const [verifiedIdx, setVerifiedIdx] = useState<number>(DEMO_CHAIN_BLOCKS.length - 1);
  const [verifying, setVerifying] = useState(false);

  useEffect(() => {
    const ids = ["principles", "verification", "security"];
    const io = new IntersectionObserver(
      (entries) => {
        const hit = entries.find((e) => e.isIntersecting);
        if (hit) setActiveNav(hit.target.id);
      },
      { rootMargin: "-35% 0px -55% 0px" }
    );
    for (const id of ids) {
      const el = document.getElementById(id);
      if (el) io.observe(el);
    }
    return () => io.disconnect();
  }, []);

  useEffect(() => {
    if (!verifying) return;
    if (verifiedIdx >= DEMO_CHAIN_BLOCKS.length - 1) {
      const done = window.setTimeout(() => setVerifying(false), 450);
      return () => window.clearTimeout(done);
    }
    const timer = window.setTimeout(() => setVerifiedIdx((i) => i + 1), 320);
    return () => window.clearTimeout(timer);
  }, [verifying, verifiedIdx]);

  function runVerify() {
    setVerifiedIdx(-1);
    setVerifying(true);
    window.setTimeout(() => setVerifiedIdx(0), 100);
  }

  return (
    <div className="min-h-screen bg-background text-foreground flex flex-col">
      {/* Opaque, mathematically balanced 3-column header */}
      <header className="sticky top-0 z-40 h-[72px] border-b border-border bg-background">
        <div className="mx-auto grid h-full max-w-[1260px] grid-cols-[1fr_auto] items-center gap-6 px-6 md:grid-cols-[1fr_auto_1fr] lg:px-10">
          <a href="#top" className="w-fit shrink-0">
            <VeridictLockup size={24} />
          </a>

          <nav className="hidden items-center justify-center gap-9 text-[13.5px] text-muted-foreground md:flex">
            {[
              { id: "principles", label: "Principles" },
              { id: "verification", label: "Verification" },
              { id: "security", label: "Security" },
            ].map((link) => (
              <a
                key={link.id}
                href={`#${link.id}`}
                className={`whitespace-nowrap motion-micro hover:text-foreground ${
                  activeNav === link.id ? "font-medium text-foreground" : ""
                }`}
              >
                {link.label}
              </a>
            ))}
          </nav>

          <div className="flex items-center justify-end gap-2.5">
            <Button
              variant="ghost"
              size="icon"
              onClick={onToggleTheme}
              aria-label="Toggle theme"
            >
              {theme === "dark" ? <Sun /> : <Moon />}
            </Button>
            <button
              onClick={onSignIn}
              className="hidden cursor-pointer whitespace-nowrap px-2.5 text-[13.5px] font-medium text-muted-foreground hover:text-foreground motion-micro sm:inline-flex"
            >
              Sign in
            </button>
            <Button size="default" onClick={onEnterDemo} className="whitespace-nowrap">
              Enter Platform
            </Button>
          </div>
        </div>
      </header>

      <main id="top" className="flex-1">
        {/* HERO — Left editorial thesis + Right continuously animated open FlowDiagram */}
        <section className="mx-auto max-w-[1260px] px-6 pb-20 pt-16 sm:pt-24 lg:px-10 lg:pb-28">
          <div className="grid grid-cols-1 items-center gap-12 lg:grid-cols-12 lg:gap-16">
            <div className="lg:col-span-6">
              <div className="hero-rise hero-rise-1 inline-flex items-center gap-2.5 text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
                <span className="pulse-dot size-1.5 rounded-full bg-signal" />
                Institutional Risk Intelligence
              </div>

              <h1 className="hero-rise hero-rise-2 font-display mt-6 text-[52px] leading-[0.98] tracking-[-0.025em] text-foreground sm:text-[68px] lg:text-[78px]">
                Clarity where risk <br className="hidden sm:block" />
                <span className="italic">demands proof.</span>
              </h1>

              <p className="hero-rise hero-rise-3 mt-7 max-w-[46ch] text-[16px] leading-[1.65] text-muted-foreground sm:text-[17.5px]">
                Evidence-backed investigations, consistent exposure math, and
                auditable human approvals for modern financial teams.
              </p>

              <div className="hero-rise hero-rise-4 mt-10 flex flex-wrap items-center gap-3.5">
                <Button size="lg" onClick={onEnterDemo} className="h-11 px-7">
                  Enter Platform
                  <ArrowRight className="size-4" />
                </Button>
                <Button variant="outline" size="lg" onClick={onSignIn} className="h-11 px-7">
                  Sign in
                </Button>
              </div>
            </div>

            {/* Frameless, continuously animated abstract flow diagram */}
            <div className="hero-rise hero-rise-3 lg:col-span-6">
              <FlowDiagram />
            </div>
          </div>

          {/* Single restrained showcase window (zero nested boxes inside) */}
          <div className="hero-window-enter showcase-window mt-24 overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border bg-secondary/50 px-6 py-3.5">
              <VeridictLockup size={18} />

              <div className="flex items-center gap-1 overflow-x-auto">
                {(
                  [
                    { id: "queue", label: "Investigations" },
                    { id: "case", label: "Case Review" },
                    { id: "approvals", label: "Approvals" },
                  ] as const
                ).map((t) => (
                  <button
                    key={t.id}
                    onClick={() => setTab(t.id)}
                    className={`cursor-pointer whitespace-nowrap rounded-[6px] px-3.5 py-1.5 text-[12px] font-medium transition-colors duration-[150ms] ${
                      tab === t.id
                        ? "bg-card text-foreground shadow-[var(--shadow-panel)]"
                        : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>
            </div>

            {tab === "queue" && (
              <div className="overflow-x-auto bg-card">
                <table className="data-table min-w-[680px]">
                  <thead>
                    <tr>
                      <th className="w-[96px]">Level</th>
                      <th>Headline</th>
                      <th className="w-[92px]">Issuer</th>
                      <th className="w-[126px]">Status</th>
                      <th className="w-[124px] text-right">Exposure</th>
                      <th className="w-[126px] text-right">Date</th>
                    </tr>
                  </thead>
                  <tbody>
                    {DEMO_INVESTIGATIONS.slice(0, 4).map((inv) => (
                      <tr
                        key={inv.investigation_id}
                        className="cursor-pointer"
                        onClick={onEnterDemo}
                      >
                        <td>
                          <SeverityChip code={deriveSeverity(inv)} />
                        </td>
                        <td className="font-medium text-foreground">{inv.headline}</td>
                        <td className="mono text-[12px] text-muted-foreground">
                          {inv.affected_tickers[0] ?? "—"}
                        </td>
                        <td>
                          <OutcomeBadge outcome={inv.outcome} />
                        </td>
                        <td className="num text-foreground">${inv.expected_loss}</td>
                        <td className="num text-[12px] text-muted-foreground">
                          {inv.created_at.slice(0, 10)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {tab === "case" && (
              <div className="grid grid-cols-1 bg-card lg:grid-cols-12">
                <div className="p-8 lg:col-span-8 lg:border-r lg:border-border">
                  <div className="flex items-center gap-2.5">
                    <SeverityChip code="S3" showLabel />
                    <OutcomeBadge outcome="REVIEW_REQUIRED" />
                  </div>
                  <h3 className="font-display mt-5 text-[34px] leading-[1.08] text-foreground">
                    {DEMO_INVESTIGATIONS[0].headline}
                  </h3>
                  <div className="mt-8 divide-y divide-border border-t border-border">
                    {DEMO_INVESTIGATIONS[0].evidence.map((ev) => (
                      <div key={ev.evidence_id} className="flex items-baseline justify-between gap-4 py-4 text-[13px]">
                        <div>
                          <span className="font-medium text-foreground">{ev.title}</span>
                          <span className="ml-2 text-muted-foreground">{ev.locator}</span>
                        </div>
                        <span className="mono shrink-0 text-[11.5px] text-muted-foreground">
                          {ev.rerank_score?.toFixed(2)} match
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
                <div className="flex flex-col justify-between p-8 lg:col-span-4">
                  <div>
                    <div className="micro-label">Estimated Impact</div>
                    <div className="mono mt-3 text-[36px] font-medium tracking-[-0.03em] text-foreground">
                      ${DEMO_INVESTIGATIONS[0].expected_loss}
                    </div>
                    <p className="mt-2 text-[13px] text-muted-foreground">
                      {DEMO_INVESTIGATIONS[0].loss_pct_of_portfolio}% of portfolio value
                    </p>
                  </div>
                  <Button size="sm" className="mt-8 w-full" onClick={onEnterDemo}>
                    Open full dossier
                  </Button>
                </div>
              </div>
            )}

            {tab === "approvals" && (
              <div className="bg-card">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-6 py-4">
                  <div>
                    <div className="text-[13.5px] font-medium text-foreground">
                      Escalations awaiting human sign-off
                    </div>
                    <div className="mt-0.5 text-[12px] text-muted-foreground">
                      Written rationale required before recording any decision.
                    </div>
                  </div>
                  <Button size="sm" variant="outline" onClick={onEnterDemo}>
                    Open queue
                  </Button>
                </div>
                <div className="divide-y divide-border">
                  {DEMO_INVESTIGATIONS.filter((i) => i.outcome === "REVIEW_REQUIRED").map((inv) => (
                    <div
                      key={inv.investigation_id}
                      onClick={onEnterDemo}
                      className="flex cursor-pointer flex-wrap items-center justify-between gap-4 px-6 py-4 transition-colors duration-[150ms] hover:bg-secondary"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2.5">
                          <SeverityChip code={deriveSeverity(inv)} />
                          <span className="mono text-[12px] font-medium text-foreground">
                            {inv.affected_tickers[0]}
                          </span>
                          <span className="text-[12px] text-muted-foreground">
                            Owner {inv.owner_id}
                          </span>
                        </div>
                        <div className="mt-1.5 truncate text-[13.5px] font-medium text-foreground">
                          {inv.headline}
                        </div>
                      </div>
                      <div className="flex items-center gap-5">
                        <span className="mono text-[13px] font-medium text-foreground">
                          ${inv.expected_loss}
                        </span>
                        <OutcomeBadge outcome={inv.outcome} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </section>

        {/* PILLARS — Open editorial columns with single top hairlines (no boxes) */}
        <section id="principles" className="border-t border-border bg-card">
          <div className="mx-auto max-w-[1260px] px-6 py-28 lg:px-10 lg:py-36">
            <Reveal>
              <div className="micro-label">Principles</div>
              <h2 className="font-display mt-4 max-w-[18ch] text-[42px] leading-[1.05] text-foreground sm:text-[54px]">
                Engineered for scrutiny, not spectacle.
              </h2>
            </Reveal>

            <div className="surface-sheet mt-14 grid grid-cols-1 divide-y divide-border overflow-hidden md:grid-cols-3 md:divide-x md:divide-y-0">
              {PILLARS.map((p, i) => (
                <Reveal key={p.index} delay={i * 90} className="p-8 lg:p-10">
                  <div className="mono text-[11.5px] text-signal">{p.index}</div>
                  <h3 className="font-display mt-5 text-[30px] leading-[1.1] text-foreground">
                    {p.title}
                  </h3>
                  <p className="mt-4 text-[14.5px] leading-[1.68] text-muted-foreground">
                    {p.body}
                  </p>
                </Reveal>
              ))}
            </div>
          </div>
        </section>

        {/* VERIFICATION — Open monumental figures + horizontal ledger timeline */}
        <section id="verification" className="border-t border-border bg-background">
          <div className="mx-auto max-w-[1260px] px-6 py-28 lg:px-10 lg:py-36">
            <Reveal>
              <div className="flex flex-wrap items-end justify-between gap-6">
                <div>
                  <div className="micro-label">Verification</div>
                  <h2 className="font-display mt-4 text-[42px] leading-[1.05] text-foreground sm:text-[54px]">
                    Results measured, not promised.
                  </h2>
                </div>
                <div className="flex items-center gap-4">
                  <span className="mono text-[12px] text-muted-foreground">
                    {Math.max(0, verifiedIdx + 1)} / {DEMO_CHAIN_BLOCKS.length} verified
                  </span>
                  <Button variant="outline" size="default" onClick={runVerify} disabled={verifying}>
                    <RefreshCw className={`size-3.5 ${verifying ? "animate-spin" : ""}`} />
                    {verifying ? "Verifying…" : "Verify Ledger"}
                  </Button>
                </div>
              </div>
            </Reveal>

            <Reveal delay={80} className="surface-sheet mt-14 overflow-hidden">
              <div className="grid grid-cols-2 divide-y divide-border lg:grid-cols-4 lg:divide-x lg:divide-y-0">
                {METRICS.map((m, i) => (
                  <div
                    key={m.label}
                    className={`p-8 ${i % 2 === 1 ? "border-l border-border lg:border-l-0" : ""}`}
                  >
                    <div className="micro-label">{m.label}</div>
                    <div className="font-display mt-3 text-[52px] leading-none text-foreground sm:text-[62px]">
                      {m.value}
                    </div>
                    <div className="mt-3 text-[13px] text-muted-foreground">
                      {m.note}
                    </div>
                  </div>
                ))}
              </div>

              <div className="border-t border-border bg-secondary/30 p-8">
                <div className="relative grid grid-cols-1 gap-8 sm:grid-cols-5 sm:gap-6">
                  <div className="pointer-events-none absolute left-0 right-0 top-[7px] hidden h-px bg-border sm:block" />
                  {DEMO_CHAIN_BLOCKS.map((b, i) => {
                    const ok = i <= verifiedIdx;
                    return (
                      <div key={b.seq} className="relative">
                        <span
                          key={`${b.seq}-${ok}`}
                          className={`block size-3.5 rounded-full border-2 border-card ${
                            ok ? "chain-dot-flash bg-success" : "bg-border-strong"
                          }`}
                        />
                        <div className="mt-4 flex items-center justify-between gap-2 mono text-[11px]">
                          <span className="text-foreground">#{b.seq}</span>
                          <span className={ok ? "text-success" : "text-muted-foreground"}>
                            {ok ? "Verified" : "Pending"}
                          </span>
                        </div>
                        <div className="mt-1.5 truncate text-[13px] font-medium text-foreground">
                          {b.kind}
                        </div>
                        <div className="mono mt-1 truncate text-[11px] text-muted-foreground">
                          {b.hash}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </Reveal>
          </div>
        </section>

        {/* SECURITY — Open hairline-divided rows (no enclosing box) */}
        <section id="security" className="border-t border-border bg-card">
          <div className="mx-auto grid max-w-[1260px] grid-cols-1 gap-14 px-6 py-28 lg:grid-cols-12 lg:px-10 lg:py-36">
            <Reveal className="lg:col-span-5">
              <div className="micro-label">Governance &amp; Security</div>
              <h2 className="font-display mt-4 text-[42px] leading-[1.06] text-foreground sm:text-[50px]">
                Control lives in the architecture.
              </h2>
              <p className="mt-5 text-[15px] leading-[1.68] text-muted-foreground">
                Built so sensitive financial decisions remain traceable,
                role-restricted, and strictly under human oversight.
              </p>
            </Reveal>

            <Reveal delay={100} className="lg:col-span-7">
              <dl className="surface-sheet divide-y divide-border overflow-hidden">
                {SECURITY_POINTS.map((item) => (
                  <div
                    key={item.label}
                    className="flex flex-col justify-between gap-2 px-7 py-5 sm:flex-row sm:items-baseline"
                  >
                    <dt className="text-[14.5px] font-medium text-foreground">
                      {item.label}
                    </dt>
                    <dd className="text-[14.5px] text-muted-foreground sm:text-right">
                      {item.value}
                    </dd>
                  </div>
                ))}
              </dl>
            </Reveal>
          </div>
        </section>

        {/* CLOSING */}
        <section className="border-t border-border bg-background">
          <Reveal className="mx-auto flex max-w-[720px] flex-col items-center px-6 py-32 text-center">
            <VeridictMark size={46} className="text-foreground" />
            <h2 className="font-display mt-8 text-[46px] leading-[1.03] text-foreground sm:text-[62px]">
              Built for decisions that endure scrutiny.
            </h2>
            <div className="mt-10 flex flex-wrap items-center justify-center gap-3.5">
              <Button size="lg" onClick={onEnterDemo} className="h-11 px-8">
                Enter Platform
                <ArrowRight className="size-4" />
              </Button>
              <Button variant="outline" size="lg" onClick={onSignIn} className="h-11 px-8">
                Sign in
              </Button>
            </div>
          </Reveal>
        </section>
      </main>

      <footer className="border-t border-border bg-card">
        <div className="mx-auto flex max-w-[1260px] flex-col gap-6 px-6 py-10 sm:flex-row sm:items-center sm:justify-between lg:px-10">
          <VeridictLockup size={22} />
          <div className="flex flex-wrap items-center gap-7 text-[13px] text-muted-foreground">
            <a href="#principles" className="hover:text-foreground">Principles</a>
            <a href="#verification" className="hover:text-foreground">Verification</a>
            <a href="#security" className="hover:text-foreground">Security</a>
            <button onClick={onSignIn} className="cursor-pointer hover:text-foreground">
              Sign in
            </button>
          </div>
        </div>
        <div className="border-t border-border px-6 py-4 lg:px-10">
          <div className="mx-auto flex max-w-[1260px] flex-wrap items-center justify-between gap-2 text-[11.5px] text-muted-foreground">
            <span>Decision-support demonstration — not investment or trading advice.</span>
            <span>© {new Date().getFullYear()} Veridict</span>
          </div>
        </div>
      </footer>
    </div>
  );
}
