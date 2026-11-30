---
name: eval-author
description: Author eval datasets and cases — metric selection for agent outputs (trajectory/schema/f1/judge), split assignment, rubric writing, and expect_error negative tests. Use when creating or extending *.json/*.jsonl eval datasets.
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
{"id": "unique-id", "input": {...}, "expected": {...},
 "metric": "exact|contains|regex|json|numeric|set|schema|trajectory|f1|judge|custom",
 "tags": ["regression", "edge"], "split": "dev|test",
 "rubric": "- must mention: X\n- must not: Y",
 "timeout_s": 30, "expect_error": false}
```

## Metric selection guide

| System output | Metric |
|---|---|
| exact label/string | `exact` |
| must contain phrase | `contains` |
| format pattern | `regex` |
| structured object, partial ok | `json` (subset) |
| object shape/types/enums | `schema` |
| agent tool-call sequence | `trajectory` (+`ordered` tag if order matters) |
| free-text answer quality proxy | `f1` (token overlap vs reference) |
| numbers | `numeric` (1% tol) |
| item sets | `set` (Jaccard) |
| subjective quality | `judge` + rubric |
| failure is correct | `expect_error: true` |

## Authoring rules

- **Trajectory cases**: expected = `[{"tool": "...", "args": {...}}]`.
  Include wrong-tool and missing-step cases, not just happy paths.
- **Schema cases**: expected = `{"required": [...], "types": {...},
  "values": {...}}` — keep specs minimal.
- **Splits**: `dev` for iteration, `test` for the gate. Gate datasets
  should be `test`-only.
- **IDs** stable + descriptive; tags: `regression` (must always pass),
  `edge`, domain tags.
- **Rubrics**: literal `must mention:`/`must not:` lines only; 2–5
  criteria; always ≥1 `must not`.
- **expect_error**: only for genuine failure paths (bad input, unsafe op).

## Verify

```bash
PYTHONPATH=src python -m evals stats <file>     # inspect composition
PYTHONPATH=src python -m evals run <file>      # must complete
PYTHONPATH=src python -m pytest tests -q       # 48 green
```
