# PRD — Agent Evals

## 1. Architecture

```
┌──────────────────────────────────────────────────────────────┐
│  cases.py    EvalCase/Dataset schema, load, validate          │
├──────────────────────────────────────────────────────────────┤
│  metrics.py  exact contains regex json numeric set → [0,1]    │
│             aggregate() → mean_score, pass_rate, by_tag       │
├──────────────────────────────────────────────────────────────┤
│  judge.py    rubric_judge(template, call) — LLM seam          │
│             keyword_judge — deterministic offline default     │
├──────────────────────────────────────────────────────────────┤
│  runner.py   EvalRunner: solve() dispatch, timeouts,          │
│             expect_error, error capture, tracer spans         │
├──────────────────────────────────────────────────────────────┤
│  tracing.py  Tracer → JSONL spans (latency, io, score)        │
├──────────────────────────────────────────────────────────────┤
│  report.py   report(), baseline snapshot, compare(),          │
│             compare_report() — regression verdicts            │
├──────────────────────────────────────────────────────────────┤
│  demo_systems.py  triage_solve, math_solve, builtin datasets   │
│  cli.py      list | run | compare                             │
└──────────────────────────────────────────────────────────────┘
```

## 2. Module spec

### 2.1 `cases.py`
```python
EvalCase(id, input, expected, metric="exact", tags=[], rubric=None,
         timeout_s=30.0, expect_error=False)
Dataset(name, version, cases[])
Dataset.load(path) / .by_tag(tag)
validate_dataset(ds) -> list[str]   # empty = valid
```
Validation rules: non-empty cases, unique IDs, metric ∈ VALID_METRICS,
judge metric requires rubric, input required (unless expect_error).

### 2.2 `metrics.py`
| Metric | Behavior | Score |
|---|---|---|
| `exact` | case-insensitive trimmed string equality | 0/1 |
| `contains` | expected substring in actual | 0/1 |
| `regex` | `re.search(expected, actual)` | 0/1 |
| `json` | dict subset match; scalar → full equality; parses JSON strings | 0/1 |
| `numeric` | float compare, 1% relative tolerance | 0/1 |
| `set` | Jaccard similarity over iterables | [0,1] |
| `judge` | routed to JudgeFn (runner) | [0,1] |
| `custom` | `input._scorer(actual, expected)` callable | [0,1] |

`aggregate(results)` → `{n, mean_score, pass_rate, by_tag}`.

### 2.3 `judge.py`
- `JudgeFn = (rubric, input, actual, expected) -> {score, reason, judge}`
- `rubric_judge(template, call)` — production seam; template refs
  `{rubric} {input} {actual} {expected}`; score clamped [0,1].
- `keyword_judge` — deterministic default: parses `- must mention: X` /
  `- must not: X` rubric lines; score = satisfied/total.

### 2.4 `runner.py`
```python
EvalRunner(solve, judge=keyword_judge, pass_threshold=1.0, tracer=None)
.run(dataset, tag=None) -> {status, run_id, results[], summary}
```
- `solve(input, case) -> actual` is the only system contract.
- Timeout via `signal.setitimer` (sub-second capable).
- Solve errors → `error` field, score 0 (or pass if `expect_error`).
- `expect_error=True` cases: pass iff solve raises/times out.
- Judge cases route through `self.judge`.
- Invalid dataset → `status="invalid_dataset"` with problems list.

### 2.5 `tracing.py`
`Tracer(run_id)` → `begin(case_id, input, expected, tags)` → span;
`finish(actual, score, passed, error)`; `export_jsonl(path)`.
Span fields: trace_id, case_id, span="case", start/end/latency_ms,
input, actual, expected, score, passed, tags, error.

### 2.6 `report.py`
- `report(run)` — text summary: counts, pass_rate, by_tag, failure list.
- `baseline_snapshot(run)` / `save_baseline` / `load_baseline`.
- `compare(baseline, run)` → `{verdict: OK|REGRESSION|NO_CHANGE,
  pass_rate delta, regressions[], improvements[], new_failures[]}`.
- `compare_report(diff)` — text rendering.

### 2.7 `demo_systems.py`
- `triage_solve(log_text)` — regex signature classifier (6 signatures).
- `math_solve(expr)` — AST-safe arithmetic evaluator.
- `triage_dataset()` (6 cases), `math_dataset()` (5), `judge_demo_dataset()`
  (2 rubric cases).

### 2.8 `cli.py`
| Command | Args | Exit |
|---|---|---|
| `list` | `[--json]` | 0 |
| `run` | `<builtin:name\|path> [--tag] [--baseline p] [--trace p] [--json] [--pass-threshold f]` | 0 if pass_rate ≥ threshold |
| `compare` | `<baseline.json> <dataset> [--json]` | 0 unless REGRESSION |

Dataset resolution: `builtin:name` → registered demo; file path →
`Dataset.load`, solve mapped by dataset name alias
(`triage-demo`/`math-demo`/`judge-demo`), default math.

## 3. Data model

JSON only. Dataset file:
```json
{"name": "math-demo", "version": 1,
 "cases": [{"id": "x1", "input": "6*7", "expected": 42,
            "metric": "numeric", "tags": ["regression"],
            "timeout_s": 30, "expect_error": false, "rubric": null}]}
```
Baseline file: `{dataset, dataset_version, run_id, cases{id:{score,passed}},
summary}`.

## 4. Non-functional requirements

- **NFR-1 Determinism**: metrics/judge/keyword paths are pure; runs with the
  same solve+dataset produce identical scores.
- **NFR-2 Offline**: all builtins + tests run without network/keys.
- **NFR-3 Bounded**: per-case timeout; no unbounded solve execution.
- **NFR-4 CI-friendly**: exit codes encode pass/fail/regression.
- **NFR-5 Model-agnostic**: `solve` and `judge` are injected callables.

## 5. API surface

Python: `EvalRunner`, `Dataset`, `EvalCase`, `validate_dataset`,
`score_case`, `aggregate`, `keyword_judge`, `rubric_judge`, `Tracer`,
`report`, `save_baseline`, `load_baseline`, `compare`, `compare_report`.

## 6. Production mapping

| Demo | Production |
|---|---|
| `solve` callable | Agent pipeline / LLM endpoint under eval |
| `keyword_judge` | `rubric_judge` over GPT-4/Claude with structured output, or DeepEval/Ragas scorers |
| JSONL trace | OpenTelemetry spans → Langfuse/Braintrust/Arize |
| baseline JSON | Eval store (e.g., W&B Weave, LangSmith datasets) |
| `compare` CLI | CI gate: `evals compare baseline.json prod-dataset` |
| builtin datasets | Domain golden sets harvested from production traces |
