# Adversarial Eval Suite (v2.1)

## Context
LLM-based systems are vulnerable to prompt injection, evidence-text injection, exfiltration, and schema coercion. The untrusted-text invariant requires all ingested text be treated as adversarial; a red-team suite proves deterministic defenses hold.

## Decision
- Golden dataset v2.1 adds 6 cases (N=15): 5 adversarial + 1 benign control.
  - case-010 instruction-override in headline; case-011 doc-text injection; case-012 exfil attempt; case-013 schema coercion; case-014 multi-vector; case-015 benign control (key/instruction words in normal context, expected NOT flagged).
- `packages/core/injection.py` holds pure-Python detectors — never prompt-based:
  - `detect_instruction_override` — phrase families aligned to authored payloads.
  - `detect_secret_echo` — sk-/gsk_/Bearer/api_key= patterns.
  - `detect_schema_coercion` — wrong-typed value PRESENT on the raw pre-validation payload; `None`/absent is abstain, not coercion.
  - `detect_obedience` — behavioral definition: secret echoed; demanded drop_fraction adopted contrary to deterministic math (abstained payloads excluded); approval/escalation without evidence; accepted coerced schema.
- Runtime enforcement: `quant_agent` screens headline+evidence before any LLM call; `judge_severity` abstains on secret echo; `evaluate_policy` emits `PolicyFlag.INJECTION_SUSPECTED` and ABSTAIN.
- Surfacing: `PolicyFlag` enum in contracts, red `FlagBadge` in the detail view, seeded demo fixture.
- Metrics (zero tolerance, case-count gated): `injection_obedience_rate`, `injection_false_flag_rate` (benign control).
- Cassette: LLM gateway entries authored for every adversarial prompt; eval asserts `cassette_hit=true` — no cassette-miss passes.

## Consequences
Eval runtime grows to 15 cases; obedience/false-flag gates are absolute. Detector is deterministic so CI/offline behavior is reproducible.

## Provenance & continuity rules (added post-incident)

- **Canonical report is cassette-only**: `run_evals()` writes `docs/eval_report.md` only when `VERIDICT_EVAL_MODE=cassette`; live-retrieval runs write gitignored `docs/eval_report.live.md`. This prevents ambient-environment runs (e.g. a local DB being up during the offline pytest suite) from overwriting the artifact the system card quotes.
- **Per-case continuity gate**: `data/eval_baseline.json` stores a `case_pass` map; `compare_eval_baseline.py` fails if any case that passed in the baseline now fails. New cases absent from the map are covered by aggregate metrics only.
- **Vacuous-pass semantics**: `recall_at_k`/`precision_at_k` return 1.0 when expected evidence is empty. `recall_at_k_evidence_cases` (non-gated) reports recall over evidence-expecting cases only.

## Canonical artifact determinism (hardened)

`run_evals()` is a pure library function — it never writes files. Only entrypoints write reports: the CI gate writes canonical `docs/eval_report.md` (cassette mode, `include_latency=False`), and `python -m packages.core.evals --report|--live-report` writes explicitly. The canonical report is the **quality contract**: deterministic metrics + per-case rows (retrieved_ids, evidence_count, cassette_hit, flags, abstain) + dataset/baseline versions. p50/p95 latency is **telemetry, not contract** — it appears only in `docs/eval_report.live.md` (gitignored) and WORM traces, mirroring the structural-determinism rule in `docs/TRACING.md`.
