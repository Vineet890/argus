"""Fail if data/golden_dataset.json changed without updating eval baseline files.

Usage: python scripts/check_eval_sync.py [BASE_REF]
BASE_REF defaults to $GITHUB_EVENT_BEFORE, then origin/main...HEAD merge-base.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

GOLDEN = "data/golden_dataset.json"
REQUIRED_TOGETHER = {
    "data/eval_baseline.json",
    "data/retrieval_cassette.json",
}


def _changed_files(base: str) -> set[str]:
    out = subprocess.run(
        ["git", "diff", "--name-only", f"{base}...HEAD"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return {line.strip() for line in out.splitlines() if line.strip()}


def main() -> int:
    base = (
        sys.argv[1]
        if len(sys.argv) > 1
        else os.getenv("GITHUB_EVENT_BEFORE")
        or os.getenv("GITHUB_BASE_SHA")
        or "origin/main"
    )
    try:
        changed = _changed_files(base)
    except subprocess.CalledProcessError as exc:
        print(f"::warning::Could not diff against {base!r}: {exc.stderr.strip()}")
        return 0

    if GOLDEN not in changed:
        print(f"{GOLDEN} unchanged; sync check skipped.")
        return 0

    touched = REQUIRED_TOGETHER & changed
    if len(touched) == len(REQUIRED_TOGETHER):
        print(f"{GOLDEN} changed; baseline and cassette updated together.")
        return 0

    missing = sorted(REQUIRED_TOGETHER - touched)
    print("::error::data/golden_dataset.json was modified but "
          f"{', '.join(missing)} were not updated in the same change.")
    print(
        "When changing the golden dataset, you must:\n"
        "1. Record new retrieval results into data/retrieval_cassette.json.\n"
        "2. Update baseline failure counts in data/eval_baseline.json.\n"
        "This ensures eval gates stay in sync with the dataset."
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
