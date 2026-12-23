# VERIDICT — Financial Data Governance

- **Deterministic arithmetic (`packages/core/portfolio.py`)**: All money uses Python `Decimal` (`ROUND_HALF_EVEN`, `0.01` money, `0.0001` %). The LLM never computes monetary values, exposure, or FX conversions.
- **Point-in-time provenance (`packages/core/snapshots.py`, `contracts.py`)**:
  - `PriceSnapshot` & `FxSnapshot` retain `snapshot_id`, `provider`, `currency`, `quote_time`, `observed_at`, `adjustment_status`, `data_quality` (`LIVE` | `DELAYED` | `FIXTURE` | `STALE` | `UNAVAILABLE`), `is_fixture`, `is_delayed`, `raw_response_hash`.
  - Strict `quote_time <= as_of` prevents future-data leakage (verified in `test_decimal_consequence_point_in_time_and_fail_closed` and `backtest.py`).
  - Missing price/FX, stale quotes, short/zero positions, unsupported instruments, or disallowed fixture data fail closed (`data_issues` → `ABSTAIN`; never invents `0` or `1.0`).
- **Licensing & provider boundaries (`packages/data/`)**:
  - `DelayedStooqPrototypeProvider` is **disabled by default** and labeled prototype delayed data; verify provider licensing/redistribution rights before commercial use.
  - Groq free/hosted inference tier is **not** assumed to guarantee enterprise data retention/training opt-out — review vendor DPA, retention, and regional processing before sending sensitive non-public information.
- **Immutability**: `calculation_runs`, `policy_versions`, and `approval_actions` are append-only; later price updates never mutate historical decisions.
