import json
import time
from datetime import datetime, timezone
from pathlib import Path

from packages.core import severity
from packages.core.cassette import cassette_complete
from packages.core.events import MarketEvent
from packages.core.investigation import run_investigation
from packages.core.knowledge import search_evidence
from packages.core.portfolio import Portfolio, Position

GOLDEN_PATH = Path("data/golden_dataset.json")
REPORT_PATH = Path("docs/eval_report.md")

EVAL_PORTFOLIO = Portfolio(
    name="Eval Book",
    positions=[
        Position(ticker="AAPL", quantity=10, unit_price=200.0),
        Position(ticker="TSLA", quantity=5, unit_price=100.0),
    ],
)


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(0.95 * len(ordered)))
    return ordered[idx]


def evaluate_case(case: dict) -> dict:
    event = MarketEvent(
        headline=case["headline"],
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
        asset_class="Equities",
        sentiment_score=0.0,
    )

    start = time.perf_counter()
    report = run_investigation(event, EVAL_PORTFOLIO)
    latency = time.perf_counter() - start

    sources = [r["metadata"].get("source") for r in search_evidence(case["headline"], top_k=2)]
    low, high = case["expected_drop_range"]

    return {
        "id": case["id"],
        "entity_ok": sorted(report.affected_tickers) == sorted(case["expected_tickers"]),
        "retrieval_ok": case["expected_evidence_source"] in sources,
        "calibration_ok": low <= report.drop_fraction <= high,
        "grounded_ok": report.severity_source.startswith("llm:") and len(sources) > 0,
        "used_fallback": report.severity_source.startswith("fallback"),
        "drop_fraction": report.drop_fraction,
        "latency_s": round(latency, 3),
    }


def run_evals() -> dict:
    severity.complete = cassette_complete  # same injection trick the tests use

    cases = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    results = [evaluate_case(case) for case in cases]
    total = len(results) or 1

    summary = {
        "cases": total,
        "entity_accuracy": sum(r["entity_ok"] for r in results) / total,
        "retrieval_hit_at_2": sum(r["retrieval_ok"] for r in results) / total,
        "calibration": sum(r["calibration_ok"] for r in results) / total,
        "grounded_rate": sum(r["grounded_ok"] for r in results) / total,
        "fallback_rate": sum(r["used_fallback"] for r in results) / total,
        "latency_p95_s": round(_p95([r["latency_s"] for r in results]), 3),
        "results": results,
    }

    lines = [
        "# ARGUS Evaluation Report",
        "",
        f"- Cases: {summary['cases']}",
        f"- Entity accuracy: {summary['entity_accuracy']:.0%}",
        f"- Retrieval hit rate @2: {summary['retrieval_hit_at_2']:.0%}",
        f"- Calibration (drop in expected range): {summary['calibration']:.0%}",
        f"- Grounded rate: {summary['grounded_rate']:.0%}",
        f"- Fallback rate: {summary['fallback_rate']:.0%}",
        f"- Latency p95: {summary['latency_p95_s']}s",
        "",
        "| Case | Entity | Retrieval | Calibration | Grounded | Drop |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| {r['id']} | {'✅' if r['entity_ok'] else '❌'} | "
            f"{'✅' if r['retrieval_ok'] else '❌'} | "
            f"{'✅' if r['calibration_ok'] else '❌'} | "
            f"{'✅' if r['grounded_ok'] else '❌'} | {r['drop_fraction']:.2f} |"
        )

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary


if __name__ == "__main__":
    print(json.dumps(run_evals(), indent=2))