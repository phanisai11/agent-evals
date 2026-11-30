---
name: eval-run
description: Execute eval datasets and interpret results — runs, tag filters, baselines, traces, and regression compares. Use for `evals run|compare|list` commands or eval-gated verification.
argument-hint: "<run|compare|list> <dataset> [options]"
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

1. **Pick the dataset** — `builtin:triage|math|judge` or a JSON path.
   List builtins with `python -m evals list`.

2. **Run**:
   ```bash
   PYTHONPATH=src python -m evals run <dataset> [--tag T] [--json]
   ```

3. **Interpret**:
   - Exit 0 = pass_rate ≥ threshold (default 1.0); exit 1 = failures.
   - `failures` list shows `error` (exception/timeout) or low `score`.
   - `by_tag` breakdown shows which case classes regressed.

4. **Regression check** (before/after a change):
   ```bash
   python -m evals run <ds> --baseline /tmp/base.json   # before change
   # ... make change ...
   python -m evals compare /tmp/base.json <ds>          # after change
   ```
   `REGRESSION` verdict + exit 1 = do not ship.

5. **Trace** when debugging: `--trace run.jsonl` → per-case spans.

## Rules

- Never delete failing cases or lower `--pass-threshold` to go green.
- `expect_error` cases passing means the system correctly failed — that's a
  pass, not a bug.
- After changes: `PYTHONPATH=src python -m pytest tests -q`.
