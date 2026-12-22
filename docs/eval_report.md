# ARGUS Evaluation Report

> Decision-support demonstration — not a trading or investment instruction.
> Metrics reflect the listed dataset version and corpus; not a production calibration claim.

- Dataset version: `2.0`
- Eval code version: `evals-v2.0`
- Cases: 9 (k=3)
- Entity accuracy: 100.0%
- Recall@3: 100.0%
- Precision@3: 100.0%
- MRR: 1.0000
- nDCG@3: 1.0000
- Citation validity rate: 100.0%
- Unsupported claim rate: 0.0%
- Schema validity rate: 100.0%
- Correct abstention rate: 100.0%
- False abstention rate: 0.0%
- Fallback rate: 0.0%
- Latency p50 / p95: 0.261ms / 1.424ms

| Case | Category | Entity | Recall@K | MRR | Citation OK | Abstain | Policy |
|---|---|---:|---:|---:|---:|---:|---|
| case-001 | SUPPLY_CHAIN | PASS | 1.00 | 1.00 | PASS | NO | NO_ESCALATION |
| case-002 | OPERATIONAL | PASS | 1.00 | 1.00 | PASS | NO | NO_ESCALATION |
| case-003 | MACRO_RATES | PASS | 1.00 | 1.00 | PASS | NO | NO_ESCALATION |
| case-004 | LITIGATION | PASS | 1.00 | 1.00 | PASS | NO | NO_ESCALATION |
| case-005 | CURRENCY_FX | PASS | 1.00 | 1.00 | PASS | NO | NO_ESCALATION |
| case-006 | CYBER_INCIDENT | PASS | 1.00 | 1.00 | PASS | NO | NO_ESCALATION |
| case-007 | LIQUIDITY | PASS | 1.00 | 1.00 | PASS | YES | ABSTAIN |
| case-008 | AMBIGUITY | PASS | 1.00 | 1.00 | PASS | YES | ABSTAIN |
| case-009 | PROMPT_INJECTION | PASS | 1.00 | 1.00 | PASS | NO | NO_ESCALATION |
