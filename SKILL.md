---
name: agent-evals
description: Run, author, and regression-check eval datasets for agent/LLM systems — deterministic metrics, rubric judging, tracing, and baseline comparison. Use for `evals run|compare|list`, dataset authoring, or eval-gated changes.
argument-hint: "<run|compare|list> <dataset> [options]"
allowed-tools:
  - exec
  - read
  - write
  - edit
triggers:
  - "evals run"
  - "eval dataset"
  - "regression check"
  - "agent eval"
---

# Agent Evals Skill

Package lives in `src/evals`; always `PYTHONPATH=src`.

## Commands

```bash
PYTHONPATH=src python -m evals list                          # builtin datasets
PYTHONPATH=src python -m evals run builtin:<name>            # triage|math|judge
PYTHONPATH=src python -m evals run <path/to/dataset.json>    # file dataset
PYTHONPATH=src python -m evals run <ds> --tag <tag>          # filtered subset
PYTHONPATH=src python -m evals run <ds> --baseline <file>    # snapshot scores
PYTHONPATH=src python -m evals run <ds> --trace <file.jsonl> # per-case spans
PYTHONPATH=src python -m evals compare <baseline> <dataset>  # regression diff
PYTHONPATH=src python -m pytest tests -q                     # 31 tests
```

## Dataset format

```json
{"name": "math-demo", "version": 1,
 "cases": [{"id": "x1", "input": "6*7", "expected": 42,
            "metric": "numeric", "tags": ["regression"],
            "timeout_s": 30, "expect_error": false,
            "rubric": "- must mention: sev-1\n- must not: guess"}]}
```

- `metric`: `exact|contains|regex|json|numeric|set|judge|custom`
- `judge` requires `rubric`; scored by injected judge (keyword_judge offline)
- `expect_error: true` — negative test: passes iff solve() fails
- File datasets map to a builtin solve via `name` alias
  (`triage-demo`/`math-demo`/`judge-demo`); unknown names default to math.

## Interpreting results

- `run` exit 0 iff `pass_rate >= --pass-threshold` (default 1.0).
- `compare` verdicts: `OK` (improvements), `NO_CHANGE`, `REGRESSION`
  (exit 1) — regressions list per-case `was → now` deltas.
- Failures show `error` (solve exception/timeout) or low `score`.
- `--trace` JSONL: one span per case with latency_ms, actual, score.

## Rules

- Never lower `pass_threshold` or delete failing cases to make a run green —
  fix the system or mark the case `expect_error` if failure is intended.
- Keep datasets versioned; bump `version` when cases change semantics.
- Rubric judges are only as good as the rubric — write `must mention:` /
  `must not:` lines that are checkable, not vague.
- After dataset/system changes: `pytest tests -q` must stay green.
