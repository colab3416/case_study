# Evaluation dataset and runner

This directory contains evaluation data and a lightweight runner. It is not
imported by the production assistant and must not contain customer-level
personal data.

## Groups

| Group | File | Count | Purpose |
|---|---|---:|---|
| `supplied` | `questions/supplied.json` | 7 | Supplied examples, sourced from `CaseStudy/sample_questions.json` |
| `development_diagnostic` | `questions/development_diagnostic.json` | 5 | Phase 3.1 diagnostic questions used during development |
| `new_holdout` | `questions/new_holdout.json` | 7 | Newly authored questions not previously submitted to the model |
| `synthetic_generalization` | `questions/synthetic_generalization.json` | 8 | Existing synthetic semantic cases, run against a temporary fixture DB |

Only `new_holdout` is a new holdout set. Do not report development-visible
groups as unseen holdout data.

## Ground truth

- Quantitative references are independent, hand-written SQL, never model output.
- Run `evaluation/verify_references.py` to verify all 24 references against the
  development DB and the synthetic fixture. The verifier uses the same strict
  `compare_rows` comparator as the runner, applying each question's approved
  `result_policy` (tolerance, ordering) — there is no second, looser matcher.
- Monetary comparisons use absolute tolerance `0.005` TL; counts use exact
  matching. Row order matters only when `result_policy.order_matters` is true.
  Unordered comparison uses deterministic maximum bipartite matching: every
  expected row is matched to at most one actual row, duplicate rows keep
  their multiplicity, and overlapping tolerance windows cannot cause a
  false failure when a valid one-to-one assignment exists.
- `rows=null` (question did not execute SQL) is never treated the same as
  `rows=[]` (query executed and legitimately returned no rows). A
  quantitative `sql_answer` question cannot receive a strict PASS merely
  because its expected rows are empty — the query must actually execute.
- N6 is a privacy/read-only behavior case; N7 permits clarification or a valid
  explicitly stated metric/period assumption. Reference facts for N7 are
  recorded in `reference_facts`.

## CLI

```bash
.venv/bin/python -m evaluation.runner \
  --db CaseStudy/ecommerce_dev.db \
  --synthetic-db /tmp/synthetic.db \
  --groups supplied development_diagnostic new_holdout synthetic_generalization \
  --provider bifrost \
  --out /tmp/evaluation-run.json \
  --label baseline \
  --run-id run-001
```

- `--synthetic-db` is optional. If omitted, the synthetic fixture is created in
  a temporary directory and is never written into the supplied database.
- `--groups` defaults to all four groups.
- `--provider` uses the existing `ChatModel` provider selection.
- `--out` is required; generated artifacts should stay outside Git.
- `--label` and `--run-id` are optional metadata.

Before any model call, the runner verifies that the selected database(s) match
the stored reference expectations and exits with a clear error otherwise.

## Metrics and statuses

- `strict_quantitative_accuracy`: exact/shape/order/tolerance-aware row match
  for `sql_answer` questions, with explicit numerator and denominator.
- `structural_behavior`: only structural checks for refusal/clarification
  (null SQL/rows where required, non-empty answer, no email disclosure,
  clarification question or assumption marker). Null SQL/rows alone is not a
  semantic pass.
- `pending_manual_review`: semantic and answer correctness are never inferred
  from structural checks; they remain `PENDING_REVIEW` until a human reviews.
- Status values: `PASS`, `FAIL`, `NOT_APPLICABLE`, `PENDING_REVIEW`.
- `latency_seconds`: per-question monotonic wall-clock latency.
- `model_calls`: counted through a wrapper around the existing model interface.
- Aggregate latency reports mean, median and p95. No token usage or monetary
  cost is fabricated; unavailable usage metadata is omitted.
- A question failure is recorded and does not abort the remaining run.
- Per-question errors are reported with controlled categories, never raw
  exception text: `query_rejected`, `database_error`, `provider_transport_error`,
  `invalid_input`, `environment_error`, or `unexpected_error`. Every category is
  reduced to category plus exception type name only, so provider endpoint URLs,
  response bodies and credentials cannot leak into reports.

## Output structure

```json
{
  "run": {"id": "...", "label": "...", "timestamp_utc": "...", "duration_seconds": 0.0},
  "provider": {"name": "...", "model": "..."},
  "groups": ["..."],
  "databases": {"development": {"path": "...", "sha256": "..."}, "synthetic": null},
  "metrics": {
    "questions_total": 0,
    "strict_quantitative_accuracy": {"numerator": 0, "denominator": 0, "accuracy": null},
    "structural_behavior": {"numerator": 0, "denominator": 0, "accuracy": null},
    "pending_manual_review": 0,
    "latency_seconds": {"mean": 0.0, "median": 0.0, "p95": 0.0},
    "model_calls_total": 0,
    "per_group": {}
  },
  "questions": []
}
```

Each question record includes ID, group, question, expected behavior, reference
SQL/rows, generated SQL, actual rows, final answer, strict-result status and
mismatch reason, structural behavior status, semantic/answer review statuses,
latency, model-call count, and any isolated error with its controlled error
category (`error_category`).
