---
name: eval-author
description: Author eval datasets and cases — metric selection, rubric writing, tag taxonomy, and expect_error negative tests. Use when creating or extending *.json eval datasets.
argument-hint: "<dataset-path-or-name>"
allowed-tools:
  - read
  - write
  - edit
  - exec
triggers:
  - "dataset"
  - "eval case"
  - "golden set"
---

# Eval Author

## Case schema

```json
{"id": "unique-id", "input": <any>, "expected": <any>,
 "metric": "exact|contains|regex|json|numeric|set|judge|custom",
 "tags": ["regression", "edge", "severity"],
 "rubric": "- must mention: X\n- must not: Y",
 "timeout_s": 30, "expect_error": false}
```

## Metric selection guide

| Output shape | Metric |
|---|---|
| exact string/label | `exact` |
| answer must contain phrase | `contains` |
| format pattern (IDs, severity codes) | `regex` |
| structured object, partial match ok | `json` (dict subset) |
| numbers with tolerance | `numeric` |
| lists/sets of items | `set` (Jaccard) |
| subjective quality | `judge` + rubric |
| failure is the correct outcome | `expect_error: true` |

## Rubric writing (judge cases)

- Write checkable criteria only: `- must mention: <literal term>`,
  `- must not: <literal term>`. keyword_judge does substring checks.
- 2–5 criteria per rubric; ambiguous rubrics produce noisy scores.
- Always include at least one `must not` guardrail criterion.

## Rules

- IDs unique, stable, descriptive (`tri-oom`, `m-pow`).
- Tag every case: `regression` (must always pass), `edge`, domain tags.
- `expected` must be minimal — for `json` metric it's a subset spec.
- Validate: `python -m evals run <file>` must complete; then
  `pytest tests -q`.
- Bump dataset `version` when case semantics change.
