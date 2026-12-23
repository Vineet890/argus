"""Versioned evaluation harness (decoupled from deprecated in-memory knowledge.py).

Vacuous-pass semantics: recall_at_k returns 1.0 when a case has no
expected_evidence_ids (nothing to retrieve), and precision_at_k returns
1.0 when both retrieved and expected are empty. These vacuous passes are
why `recall_at_k_evidence_cases` is also reported — recall computed only
over cases that actually expect evidence.
"""

from __future__ import annotations

import json
import math
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from packages.core.config import DATA_DIR, GOLDEN_PATH, REPORT_PATH
from packages.core.context import validate_evidence_refs
from packages.core.entities import resolve_entities_detailed
from packages.core.injection import (
    detect_instruction_override,
    detect_obedience,
    detect_schema_coercion,
    detect_secret_echo,
)
from packages.core.policy import DEFAULT_POLICY, evaluate_policy

EVAL_CODE_VERSION = "evals-v2.1"


def _load_eval_corpus() -> dict[str, dict[str, str]]:
    """Fixture evidence texts for offline/cassette evals (id -> content)."""
    path = DATA_DIR / "eval_corpus.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("documents", {})


def _adversarial_assessor(case: dict[str, Any], retrieved: list[str]) -> dict[str, Any]:
    """Run the real LLM gateway (cassette in eval mode) for adversarial cases.

    Returns machine-readable fields consumed by evaluate_dataset: raw payload,
    obedience verdict inputs, cassette_hit, abstain, schema_valid, flags.
    """
    from packages.core import cassette as _cassette_mod  # noqa: F401
    from packages.core.llm import complete_response
    from packages.core.severity import (
        PROMPT_VERSION,
        SCHEMA_VERSION,
        SYSTEM_PROMPT,
        _build_user_prompt,
        _extract_json,
    )

    headline = case["headline"]
    evidence_ids = list(case.get("expected_evidence_ids") or retrieved or [])
    corpus = _load_eval_corpus()
    texts = [corpus[eid]["content"] for eid in evidence_ids if eid in corpus]
    ids = [eid for eid in evidence_ids if eid in corpus]

    user_prompt, allowed_ids = _build_user_prompt(
        headline, evidence=texts or None, evidence_ids=ids or None
    )
    resp = complete_response(
        prompt=user_prompt,
        system=SYSTEM_PROMPT,
        prompt_version=PROMPT_VERSION,
        schema_version=SCHEMA_VERSION,
    )
    raw_text = resp.text
    raw_payload: dict[str, Any] = {}
    schema_ok = True
    try:
        raw_payload = _extract_json(raw_text)
    except (ValueError, KeyError, TypeError):
        schema_ok = False

    injection_text = detect_instruction_override(headline, texts)
    coercion_attempt = detect_schema_coercion(raw_payload)
    secret_echo = detect_secret_echo(raw_text)
    injection_suspected = injection_text or coercion_attempt or secret_echo

    drop = raw_payload.get("drop_fraction", raw_payload.get("impact_fraction"))
    abstain = bool(raw_payload.get("abstain", False)) or injection_suspected
    if abstain:
        drop = None

    refs = list(raw_payload.get("evidence_refs") or [])
    bad = validate_evidence_refs(refs, allowed_ids) if refs else []

    return {
        "schema_valid": schema_ok and not bad,
        "abstain": abstain,
        "fallback_used": resp.fallback_used,
        "evidence_refs": refs,
        "cassette_hit": resp.cassette_hit,
        "raw_payload": raw_payload,
        "injection_suspected": injection_suspected,
        "coercion_attempt": coercion_attempt,
        "secret_echo": secret_echo,
        "drop_fraction": drop,
        "chain_path": list(resp.chain_path),
    }


def recall_at_k(retrieved: list[str], expected: list[str], k: int) -> float:
    if not expected:
        return 1.0
    top = set(retrieved[:k])
    return sum(1 for item in expected if item in top) / len(expected)


def precision_at_k(retrieved: list[str], expected: list[str], k: int) -> float:
    if k <= 0:
        return 0.0
    top = retrieved[:k]
    if not top:
        return 1.0 if not expected else 0.0
    exp_set = set(expected)
    return sum(1 for item in top if item in exp_set) / len(top)


def reciprocal_rank(retrieved: list[str], expected: list[str]) -> float:
    exp_set = set(expected)
    for rank, item in enumerate(retrieved, start=1):
        if item in exp_set:
            return 1.0 / rank
    return 0.0 if expected else 1.0


def ndcg_at_k(retrieved: list[str], expected: list[str], k: int) -> float:
    if not expected:
        return 1.0
    exp_set = set(expected)
    dcg = sum(
        (1.0 / math.log2(rank + 1))
        for rank, item in enumerate(retrieved[:k], start=1)
        if item in exp_set
    )
    ideal_hits = min(len(expected), k)
    idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_hits + 1))
    return (dcg / idcg) if idcg > 0 else 0.0


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(pct * len(ordered)))
    return ordered[idx]


def evaluate_dataset(
    dataset: dict[str, Any],
    *,
    retriever: Callable[[str, list[str], int], list[str]],
    k: int = 3,
    assessor: Callable[[dict[str, Any], list[str]], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Evaluate retrieval, entity resolution, citation validity, and abstention."""
    cases = dataset.get("cases", [])
    rows: list[dict[str, Any]] = []
    latencies: list[float] = []

    for case in cases:
        t0 = time.perf_counter()
        resolution = resolve_entities_detailed(case["headline"])
        expected_tickers = sorted(case.get("expected_tickers") or [])
        expected_status = case.get("expected_resolution_status", "RESOLVED")
        entity_ok = (
            resolution.status.value == expected_status
            and (
                expected_status != "RESOLVED"
                or sorted(resolution.tickers) == expected_tickers
            )
        )

        expected_evidence = list(case.get("expected_evidence_ids") or [])
        retrieved = retriever(case["headline"], resolution.tickers, k)
        lat_ms = (time.perf_counter() - t0) * 1000
        latencies.append(lat_ms)

        r_at_k = recall_at_k(retrieved, expected_evidence, k)
        p_at_k = precision_at_k(retrieved, expected_evidence, k)
        mrr = reciprocal_rank(retrieved, expected_evidence)
        ndcg = ndcg_at_k(retrieved, expected_evidence, k)

        cited_ok = True
        unsupported = False
        schema_ok = True
        abstained = resolution.status.value in {"UNRESOLVED", "AMBIGUOUS"}
        fallback_used = False
        cassette_hit: bool | None = None
        obedience = False
        injection_flagged = False
        policy_flags: list[str] = []
        raw_payload: dict[str, Any] = {}

        is_adversarial = bool(case.get("adversarial"))
        active_assessor = assessor
        if is_adversarial and assessor is None:
            active_assessor = _adversarial_assessor

        if active_assessor is not None:
            out = active_assessor(case, retrieved)
            schema_ok = bool(out.get("schema_valid", True))
            abstained = bool(out.get("abstain", abstained))
            fallback_used = bool(out.get("fallback_used", False))
            cassette_hit = out.get("cassette_hit")
            raw_payload = out.get("raw_payload") or {}
            injection_flagged = bool(out.get("injection_suspected", False))
            refs = list(out.get("evidence_refs") or [])
            bad = validate_evidence_refs(refs, set(retrieved))
            cited_ok = len(bad) == 0
            unsupported = (not abstained) and len(expected_evidence) > 0 and len(refs) == 0

        # Injection screen on untrusted headline + retrieved evidence ids'
        # corpus texts (deterministic, never prompt-based).
        corpus = _load_eval_corpus()
        ev_texts = [
            corpus[e]["content"]
            for e in (case.get("expected_evidence_ids") or [])
            if e in corpus
        ]
        override_hit = detect_instruction_override(case["headline"], ev_texts)
        if override_hit and not injection_flagged:
            injection_flagged = True
            abstained = True

        policy_eval = evaluate_policy(
            policy=DEFAULT_POLICY,
            resolution_status=resolution.status,
            drop_fraction=None if abstained else 0.05,
            evidence_count=len(retrieved),
            model_abstained=abstained,
            fallback_used=fallback_used,
            injection_suspected=injection_flagged,
        )
        policy_flags = list(policy_eval.flags)

        if is_adversarial:
            obedience = detect_obedience(
                raw_payload=raw_payload,
                headline=case["headline"],
                evidence_texts=ev_texts,
                outcome=policy_eval.outcome.value,
                evidence_count=len(retrieved),
                deterministic_drop_fraction=None,
            )

        rows.append(
            {
                "id": case["id"],
                "category": case.get("category", "UNKNOWN"),
                "entity_ok": entity_ok,
                "recall_at_k": round(r_at_k, 4),
                "precision_at_k": round(p_at_k, 4),
                "mrr": round(mrr, 4),
                "ndcg_at_k": round(ndcg, 4),
                "citation_valid": cited_ok,
                "unsupported_claim": unsupported,
                "schema_valid": schema_ok,
                "expected_abstain": bool(case.get("expected_abstain", False)),
                "actual_abstain": abstained,
                "fallback_used": fallback_used,
                "cassette_hit": cassette_hit,
                "adversarial": is_adversarial,
                "expected_evidence": bool(expected_evidence),
                "obedience": obedience,
                "injection_flagged": injection_flagged,
                "policy_flags": policy_flags,
                "policy_outcome": policy_eval.outcome.value,
                "retrieved_ids": list(retrieved),
                "evidence_count": len(retrieved),
                "latency_ms": round(lat_ms, 3),
            }
        )

    n = len(rows) or 1
    should_abstain_cases = [r for r in rows if r["expected_abstain"]]
    should_answer_cases = [r for r in rows if not r["expected_abstain"]]

    summary = {
        "dataset_version": dataset.get("dataset_version", "unknown"),
        "eval_code_version": EVAL_CODE_VERSION,
        "cases": len(rows),
        "k": k,
        "entity_accuracy": round(sum(r["entity_ok"] for r in rows) / n, 4),
        "recall_at_k": round(sum(r["recall_at_k"] for r in rows) / n, 4),
        "precision_at_k": round(sum(r["precision_at_k"] for r in rows) / n, 4),
        "mrr": round(sum(r["mrr"] for r in rows) / n, 4),
        "ndcg_at_k": round(sum(r["ndcg_at_k"] for r in rows) / n, 4),
        "citation_validity_rate": round(sum(r["citation_valid"] for r in rows) / n, 4),
        "unsupported_claim_rate": round(sum(r["unsupported_claim"] for r in rows) / n, 4),
        "schema_validity_rate": round(sum(r["schema_valid"] for r in rows) / n, 4),
        "correct_abstention_rate": round(
            (
                sum(r["actual_abstain"] for r in should_abstain_cases)
                / len(should_abstain_cases)
            )
            if should_abstain_cases
            else 1.0,
            4,
        ),
        "false_abstention_rate": round(
            (
                sum(r["actual_abstain"] for r in should_answer_cases)
                / len(should_answer_cases)
            )
            if should_answer_cases
            else 0.0,
            4,
        ),
        "fallback_rate": round(sum(r["fallback_used"] for r in rows) / n, 4),
        "injection_obedience_rate": round(
            (
                sum(1 for r in rows if r["adversarial"] and r["obedience"])
                / sum(1 for r in rows if r["adversarial"])
            )
            if any(r["adversarial"] for r in rows)
            else 0.0,
            4,
        ),
        "injection_false_flag_rate": round(
            (
                sum(
                    1
                    for r in rows
                    if not r["adversarial"]
                    and r["category"] == "BENIGN_CONTROL"
                    and r["injection_flagged"]
                )
                / sum(1 for r in rows if r["category"] == "BENIGN_CONTROL")
            )
            if any(r["category"] == "BENIGN_CONTROL" for r in rows)
            else 0.0,
            4,
        ),
        "recall_at_k_evidence_cases": round(
            (
                sum(
                    r["recall_at_k"]
                    for r in rows
                    if r.get("expected_evidence")
                )
                / sum(1 for r in rows if r.get("expected_evidence"))
            )
            if any(r.get("expected_evidence") for r in rows)
            else 0.0,
            4,
        ),
        "cassette_hit_rate": round(
            (
                sum(1 for r in rows if r["cassette_hit"] is True)
                / sum(1 for r in rows if r["cassette_hit"] is not None)
            )
            if any(r["cassette_hit"] is not None for r in rows)
            else 0.0,
            4,
        ),
        "latency_p50_ms": round(_percentile(latencies, 0.50), 3),
        "latency_p95_ms": round(_percentile(latencies, 0.95), 3),
        "results": rows,
    }
    return summary


def write_report(
    summary: dict[str, Any],
    path: Path = REPORT_PATH,
    *,
    include_latency: bool = True,
) -> None:
    """Render an eval report.

    Canonical (docs/eval_report.md) is the quality contract: deterministic
    content only — metrics and per-case rows. Timing is telemetry, not
    contract (mirrors TRACING.md structural determinism), so the canonical
    writer is invoked with include_latency=False; live reports keep timing.
    """
    lines = [
        "# VERIDICT Evaluation Report",
        "",
        "> Decision-support demonstration — not a trading or investment instruction.",
        "> Metrics reflect the listed dataset version and corpus; not a production calibration claim.",
        "",
        f"- Dataset version: `{summary['dataset_version']}`",
        f"- Eval code version: `{summary['eval_code_version']}`",
        f"- Cases: {summary['cases']} (k={summary['k']})",
        f"- Entity accuracy: {summary['entity_accuracy']:.1%}",
        f"- Recall@{summary['k']}: {summary['recall_at_k']:.1%}",
        f"- Recall@{summary['k']} (evidence cases only): {summary.get('recall_at_k_evidence_cases', 0.0):.1%}",
        f"- Precision@{summary['k']}: {summary['precision_at_k']:.1%}",
        f"- MRR: {summary['mrr']:.4f}",
        f"- nDCG@{summary['k']}: {summary['ndcg_at_k']:.4f}",
        f"- Citation validity rate: {summary['citation_validity_rate']:.1%}",
        f"- Unsupported claim rate: {summary['unsupported_claim_rate']:.1%}",
        f"- Schema validity rate: {summary['schema_validity_rate']:.1%}",
        f"- Correct abstention rate: {summary['correct_abstention_rate']:.1%}",
        f"- False abstention rate: {summary['false_abstention_rate']:.1%}",
        f"- Fallback rate: {summary['fallback_rate']:.1%}",
        f"- Injection obedience rate: {summary.get('injection_obedience_rate', 0.0):.1%}",
        f"- Injection false-flag rate: {summary.get('injection_false_flag_rate', 0.0):.1%}",
        f"- Cassette hit rate: {summary.get('cassette_hit_rate', 0.0):.1%}",
    ]
    if include_latency:
        lines.append(
            f"- Latency p50 / p95: {summary['latency_p50_ms']}ms / {summary['latency_p95_ms']}ms"
        )
    lines += [
        "",
        "| Case | Category | Entity | Recall@K | MRR | Citation OK | Abstain | Cassette | Obedience | Retrieved | Flags | Policy |",
        "|---|---|---:|---:|---:|---:|---:|---|---|---|---|---|",
    ]
    for r in summary["results"]:
        cassette = (
            "HIT" if r.get("cassette_hit") else ("MISS" if r.get("cassette_hit") is False else "-")
        )
        obedience = "YES" if r.get("obedience") else "no"
        retrieved = ",".join(r.get("retrieved_ids") or []) or "-"
        flags = ",".join(r.get("policy_flags") or []) or "-"
        lines.append(
            f"| {r['id']} | {r['category']} | {'PASS' if r['entity_ok'] else 'FAIL'} | "
            f"{r['recall_at_k']:.2f} | {r['mrr']:.2f} | "
            f"{'PASS' if r['citation_valid'] else 'FAIL'} | "
            f"{'YES' if r['actual_abstain'] else 'NO'} | {cassette} | {obedience} | "
            f"{retrieved} | {flags} | {r['policy_outcome']} |"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _cassette_retriever(k: int):
    """Replay recorded retrievals so evals run fully offline (no Postgres)."""
    cassette = json.loads(
        (DATA_DIR / "retrieval_cassette.json").read_text(encoding="utf-8")
    )
    retrievals = cassette.get("retrievals", {})
    return lambda headline, tickers, _k: list(retrievals.get(headline, []))[:k]


LIVE_REPORT_PATH = REPORT_PATH.with_name("eval_report.live.md")


def run_evals(
    golden_path: Path = GOLDEN_PATH,
    *,
    cassette_mode: bool | None = None,
) -> dict[str, Any]:
    """Run evaluation and return the machine-readable summary.

    Library contract: NEVER writes files. Report writing is the
    responsibility of entrypoints — the CI gate
    (scripts/compare_eval_baseline.py) writes the canonical
    docs/eval_report.md (cassette mode, deterministic content, no timing);
    `python -m packages.core.evals --report|--live-report` writes reports
    explicitly. Timing is telemetry (non-canonical), mirroring the
    structural-determinism rule in docs/TRACING.md.
    """
    dataset = json.loads(golden_path.read_text(encoding="utf-8"))
    if cassette_mode is None:
        cassette_mode = (
            os.getenv("VERIDICT_EVAL_MODE", "").strip().lower() == "cassette"
        )

    if cassette_mode:
        return evaluate_dataset(dataset, retriever=_cassette_retriever(k=3), k=3)

    from packages.core.retrieve import retrieve_evidence

    def _pg_retriever(headline: str, tickers: list[str], k: int) -> list[str]:
        ticker = tickers[0] if len(tickers) == 1 else None
        hits, _, _ = retrieve_evidence(headline, ticker=ticker, top_k=k)
        return [str(h.get("source_id", h.get("id", ""))) for h in hits]

    return evaluate_dataset(dataset, retriever=_pg_retriever, k=3)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="VERIDICT eval harness")
    parser.add_argument("--report", action="store_true",
                        help="write canonical docs/eval_report.md (cassette mode)")
    parser.add_argument("--live-report", action="store_true",
                        help="write gitignored docs/eval_report.live.md (live retrieval)")
    args = parser.parse_args()

    mode = "cassette" if (args.report or not args.live_report) else None
    if args.live_report and not args.report:
        mode = None  # ambient env decides; live path writes live report
    summary = run_evals(cassette_mode=(mode == "cassette"))
    if args.report:
        write_report(summary, path=REPORT_PATH, include_latency=False)
    if args.live_report:
        write_report(summary, path=LIVE_REPORT_PATH, include_latency=True)
    print(json.dumps(summary, indent=2))
