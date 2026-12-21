"""Versioned evaluation harness (decoupled from deprecated in-memory knowledge.py)."""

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
from packages.core.policy import DEFAULT_POLICY, evaluate_policy

EVAL_CODE_VERSION = "evals-v2.0"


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

        if assessor is not None:
            out = assessor(case, retrieved)
            schema_ok = bool(out.get("schema_valid", True))
            abstained = bool(out.get("abstain", abstained))
            fallback_used = bool(out.get("fallback_used", False))
            refs = list(out.get("evidence_refs") or [])
            bad = validate_evidence_refs(refs, set(retrieved))
            cited_ok = len(bad) == 0
            unsupported = (not abstained) and len(expected_evidence) > 0 and len(refs) == 0

        policy_eval = evaluate_policy(
            policy=DEFAULT_POLICY,
            resolution_status=resolution.status,
            drop_fraction=None if abstained else 0.05,
            evidence_count=len(retrieved),
            model_abstained=abstained,
            fallback_used=fallback_used,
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
                "policy_outcome": policy_eval.outcome.value,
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
        "latency_p50_ms": round(_percentile(latencies, 0.50), 3),
        "latency_p95_ms": round(_percentile(latencies, 0.95), 3),
        "results": rows,
    }
    return summary


def write_report(summary: dict[str, Any], path: Path = REPORT_PATH) -> None:
    lines = [
        "# ARGUS Evaluation Report",
        "",
        "> Decision-support demonstration — not a trading or investment instruction.",
        "> Metrics reflect the listed dataset version and corpus; not a production calibration claim.",
        "",
        f"- Dataset version: `{summary['dataset_version']}`",
        f"- Eval code version: `{summary['eval_code_version']}`",
        f"- Cases: {summary['cases']} (k={summary['k']})",
        f"- Entity accuracy: {summary['entity_accuracy']:.1%}",
        f"- Recall@{summary['k']}: {summary['recall_at_k']:.1%}",
        f"- Precision@{summary['k']}: {summary['precision_at_k']:.1%}",
        f"- MRR: {summary['mrr']:.4f}",
        f"- nDCG@{summary['k']}: {summary['ndcg_at_k']:.4f}",
        f"- Citation validity rate: {summary['citation_validity_rate']:.1%}",
        f"- Unsupported claim rate: {summary['unsupported_claim_rate']:.1%}",
        f"- Schema validity rate: {summary['schema_validity_rate']:.1%}",
        f"- Correct abstention rate: {summary['correct_abstention_rate']:.1%}",
        f"- False abstention rate: {summary['false_abstention_rate']:.1%}",
        f"- Fallback rate: {summary['fallback_rate']:.1%}",
        f"- Latency p50 / p95: {summary['latency_p50_ms']}ms / {summary['latency_p95_ms']}ms",
        "",
        "| Case | Category | Entity | Recall@K | MRR | Citation OK | Abstain | Policy |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for r in summary["results"]:
        lines.append(
            f"| {r['id']} | {r['category']} | {'PASS' if r['entity_ok'] else 'FAIL'} | "
            f"{r['recall_at_k']:.2f} | {r['mrr']:.2f} | "
            f"{'PASS' if r['citation_valid'] else 'FAIL'} | "
            f"{'YES' if r['actual_abstain'] else 'NO'} | {r['policy_outcome']} |"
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


def run_evals(golden_path: Path = GOLDEN_PATH, report_path: Path = REPORT_PATH) -> dict[str, Any]:
    """Run evaluation against the PostgreSQL hybrid retrieval pipeline."""
    dataset = json.loads(golden_path.read_text(encoding="utf-8"))

    if os.getenv("ARGUS_EVAL_MODE", "").strip().lower() == "cassette":
        summary = evaluate_dataset(
            dataset, retriever=_cassette_retriever(k=3), k=3
        )
        write_report(summary, path=report_path)
        return summary

    from packages.core.retrieve import retrieve_evidence

    def _pg_retriever(headline: str, tickers: list[str], k: int) -> list[str]:
        ticker = tickers[0] if len(tickers) == 1 else None
        hits, _, _ = retrieve_evidence(headline, ticker=ticker, top_k=k)
        return [str(h.get("source_id", h.get("id", ""))) for h in hits]

    summary = evaluate_dataset(dataset, retriever=_pg_retriever, k=3)
    write_report(summary, path=report_path)
    return summary


if __name__ == "__main__":
    print(json.dumps(run_evals(), indent=2))
