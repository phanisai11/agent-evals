# Agent Evals

Evaluation harness for agent/LLM systems — versioned datasets, deterministic
metrics, LLM-as-judge seam, per-case tracing, and regression baselines with
diff verdicts. Pure stdlib, fully offline.

## Quickstart

```bash
PYTHONPATH=src python -m evals list
PYTHONPATH=src python -m evals run builtin:triage
PYTHONPATH=src python -m evals run builtin:math
PYTHONPATH=src python -m evals run builtin:judge
PYTHONPATH=src python -m evals run examples/datasets/custom-math.json
PYTHONPATH=src python -m pytest tests -q   # 31 tests
```

## Features

- **Datasets** — JSON cases: `{id, input, expected, metric, tags, rubric,
  timeout_s, expect_error}`; validated before running.
- **Metrics** — `exact`, `contains`, `regex`, `json` (subset), `numeric`
  (1% tol), `set` (Jaccard), `judge`, `custom` — all normalized [0,1].
- **LLM-as-judge** — `rubric_judge(template, call)` adapts any chat model;
  `keyword_judge` gives deterministic offline scoring from
  `must mention:`/`must not:` rubric lines.
- **Runner** — `solve(input, case) -> actual` contract; sub-second timeouts
  (`setitimer`), error capture, `expect_error` negative tests, tag filters.
- **Tracing** — per-case JSONL spans: latency, input/actual/expected,
  score, passed, error.
- **Regression** — `--baseline` snapshots a run; `compare` diffs a re-run:
  `OK | NO_CHANGE | REGRESSION` verdict, per-case deltas, new failures,
  pass-rate delta. Exit 1 on REGRESSION — CI-gate ready.

## Docs

- `docs/BRD.md` — business problem, objectives, scope, risks
- `docs/PRD.md` — architecture, module spec, production mapping
- `docs/TDD.md` — 31 test cases with input→output examples
- `SKILL.md` — Devin skill for running/authoring evals
- `.devin-plugin/` — installable plugin (skills + rule + workflow)
- `examples/` — builtin datasets, custom dataset, baselines, trace JSONL

## Production mapping

| Demo | Production |
|---|---|
| `solve` callable | agent pipeline / model endpoint under eval |
| `keyword_judge` | `rubric_judge` over GPT-4/Claude, or DeepEval/Ragas |
| JSONL trace | OpenTelemetry → Langfuse/Braintrust/Arize |
| baseline JSON | W&B Weave / LangSmith datasets |
| `compare` CLI | CI gate on every prompt/model change |
