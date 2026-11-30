---
name: eval-run
description: Execute eval datasets and interpret results — runs, filters, workers, baselines, traces, history, HTML reports, and regression compares with significance. Use for `evals run|compare|stats|history` commands or eval-gated verification.
argument-hint: "<run|compare|stats|history|list> <dataset> [options]"
allowed-tools:
  - exec
  - read
triggers:
  - "evals run"
  - "evals compare"
  - "regression check"
---

# Eval Run

## Procedure

1. **Pick the dataset** — `builtin:triage|math|judge|trajectory` or a
   JSON/JSONL path. `python -m evals list` shows builtins.

2. **Run**:
   ```bash
   PYTHONPATH=src python -m evals run <dataset> [--tag T] [--split test]
       [--workers N] [--stats] [--json]
   ```

3. **Interpret**:
   - Exit 0 = pass_rate ≥ threshold; exit 1 = failures.
   - `failures` show `error` (exception/timeout) or low `score`.
   - Partial-credit metrics (`trajectory`, `f1`, `set`) — read `score`,
     not just pass/fail.
   - `--stats` CIs: wide interval on small n = unproven delta.

4. **Regression check**:
   ```bash
   python -m evals run <ds> --baseline /tmp/base.json   # before
   # ... change ...
   python -m evals compare /tmp/base.json <ds> [--html diff.html]
   ```
   `REGRESSION` + exit 1 = do not ship. Check the `mcnemar:` line —
   `not significant` means the flip count could be noise; still treat
   REGRESSION verdict seriously but note the confidence.

5. **Ops artifacts**: `--trace` (JSONL spans), `--history` (trend log),
   `--html` (shareable report).

## Rules

- Never delete failing cases or lower `--pass-threshold` to go green.
- `expect_error` passes mean the system correctly failed — intended.
- After changes: `PYTHONPATH=src python -m pytest tests -q` (48 tests).
