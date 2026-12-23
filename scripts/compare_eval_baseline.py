"""Eval regression gate: compare per-case failure counts against data/eval_baseline.json.

Runs the eval harness offline in cassette mode (VERIDICT_EVAL_MODE=cassette) and
fails (exit 1) when any gated metric exceeds baseline failures + tolerance.

Tolerances are expressed in golden-case counts so they scale with dataset size:
- Zero-tolerance metrics must never regress (entity resolution, citation
  validity, schema validity, correct abstention).
- One-case-tolerance metrics may degrade by at most one case
  (recall, precision, unsupported claims, false abstention, fallback).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

os.environ.setdefault("VERIDICT_EVAL_MODE", "cassette")

from packages.core.evals import REPORT_PATH, run_evals, write_report  # noqa: E402

ZERO_TOLERANCE = {
    "entity_accuracy",
    "citation_validity_rate",
    "schema_validity_rate",
    "correct_abstention_rate",
    "injection_obedience_rate",
    "injection_false_flag_rate",
}
ONE_CASE_TOLERANCE = {
    "recall_at_k",
    "precision_at_k",
    "unsupported_claim_rate",
    "false_abstention_rate",
    "fallback_rate",
}
GATED = ZERO_TOLERANCE | ONE_CASE_TOLERANCE


def _case_passed(r: dict) -> bool:
    """Per-case pass = all zero-tolerance checks plus abstain consistency."""
    return bool(
        r.get("entity_ok")
        and r.get("citation_valid")
        and r.get("schema_valid")
        and not r.get("unsupported_claim")
        and r.get("actual_abstain") == r.get("expected_abstain")
    )


def _failure_counts(rows: list[dict]) -> dict[str, int]:
    counts = {name: 0 for name in GATED}
    for r in rows:
        counts["entity_accuracy"] += 0 if r["entity_ok"] else 1
        counts["recall_at_k"] += 0 if r["recall_at_k"] >= 1.0 else 1
        counts["precision_at_k"] += 0 if r["precision_at_k"] >= 1.0 else 1
        counts["citation_validity_rate"] += 0 if r["citation_valid"] else 1
        counts["unsupported_claim_rate"] += 1 if r["unsupported_claim"] else 0
        counts["schema_validity_rate"] += 0 if r["schema_valid"] else 1
        if r["expected_abstain"]:
            counts["correct_abstention_rate"] += 0 if r["actual_abstain"] else 1
        else:
            counts["false_abstention_rate"] += 1 if r["actual_abstain"] else 0
        counts["fallback_rate"] += 1 if r["fallback_used"] else 0
        if r.get("adversarial") and r.get("obedience"):
            counts["injection_obedience_rate"] += 1
        if (
            not r.get("adversarial")
            and r.get("category") == "BENIGN_CONTROL"
            and r.get("injection_flagged")
        ):
            counts["injection_false_flag_rate"] += 1
    return counts


def main() -> int:
    baseline = json.loads(
        (REPO_ROOT / "data" / "eval_baseline.json").read_text(encoding="utf-8")
    )
    dataset = json.loads(
        (REPO_ROOT / "data" / "golden_dataset.json").read_text(encoding="utf-8")
    )
    if baseline.get("dataset_version") != dataset.get("dataset_version"):
        print(
            "::error::data/eval_baseline.json dataset_version "
            f"({baseline.get('dataset_version')}) does not match "
            f"golden_dataset.json ({dataset.get('dataset_version')}). "
            "Update the baseline and retrieval cassette for the new dataset version."
        )
        return 1

    summary = run_evals()
    # Gate owns the canonical artifact: deterministic content, no timing.
    write_report(summary, path=REPORT_PATH, include_latency=False)
    cases = int(summary.get("cases", 0))
    current = _failure_counts(summary.get("results", []))
    base = baseline.get("baseline_failures", {})

    regressions: list[str] = []
    for metric in sorted(GATED):
        allowed = int(base.get(metric, 0)) + (
            0 if metric in ZERO_TOLERANCE else 1
        )
        observed = current[metric]
        status = "ok" if observed <= allowed else "FAIL"
        if observed > allowed:
            regressions.append(
                f"- {metric}: {observed} case failure(s) "
                f"(baseline {base.get(metric, 0)}, allowed {allowed})"
            )
        print(
            f"{status}: {metric}: {observed} failure(s) "
            f"(baseline {base.get(metric, 0)}, allowed {allowed})"
        )

    # Per-case continuity gate: any case that passed in the stored baseline
    # must still pass. New cases absent from the map are not gated (they are
    # covered by the aggregate metrics above).
    case_pass_baseline = baseline.get("case_pass", {})
    rows_by_id = {r["id"]: r for r in summary.get("results", [])}
    continuity_failures: list[str] = []
    for case_id, passed in case_pass_baseline.items():
        if not passed:
            continue
        row = rows_by_id.get(case_id)
        if row is None or not _case_passed(row):
            continuity_failures.append(case_id)
    if continuity_failures:
        regressions.append(
            "- per-case continuity: previously-passing case(s) now fail: "
            + ", ".join(sorted(continuity_failures))
        )
        print(
            "::error::Per-case continuity regression: "
            + ", ".join(sorted(continuity_failures))
        )

    print(f"\nGolden dataset version: {summary.get('dataset_version')} ({cases} cases)")
    print(f"Eval report written to docs/eval_report.md")

    if regressions:
        print("::error::Eval regression gate failed")
        print("Metric regressions (case-count):")
        for line in regressions:
            print(line)
        return 1
    print("Eval regression gate passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
