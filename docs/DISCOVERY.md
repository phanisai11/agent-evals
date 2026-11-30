# Discovery — Agent Evals

## Data flow

```
dataset.json ──► Dataset.load ──► validate_dataset ──► EvalRunner.run
                     │                                    │
                     │                              per case:
                     │                              tracer.begin ─► solve(input, case)
                     │                                    │        (timeout, error capture)
                     │                              metric dispatch ─► score [0,1]
                     │                              judge? ─► JudgeFn(rubric,...)
                     │                              span.finish(score, passed)
                     ▼
              results[] + aggregate ──► report / baseline snapshot
                                                  │
                                            compare(baseline, run)
                                                  ▼
                                    OK | NO_CHANGE | REGRESSION
```

## Extension points

| Want to… | Touch | Contract |
|---|---|---|
| Eval a new system | register `solve` in `cli._BUILTIN` or call `EvalRunner(solve)` directly | `solve(input, case) -> actual` |
| Add a metric | `metrics.METRICS[name] = fn(actual, expected, case) -> float` | return [0,1] |
| Add a builtin dataset | `demo_systems.py` + `_BUILTIN` entry in cli | `Dataset` factory + solve fn |
| Swap the judge | pass `judge=` to `EvalRunner` or use `rubric_judge(template, call)` | `(rubric, input, actual, expected) -> {score, reason}` |
| Add a case field | `cases.EvalCase` + `from_dict` | keep `validate_dataset` in sync |

## Invariants

1. All scores normalize to [0,1]; `passed = score >= pass_threshold`.
2. `solve` receives `(input, case)` — it may inspect `case` for context
   but must not mutate the dataset.
3. `expect_error` inverts pass semantics — only use for genuine failure
   paths.
4. Judge cases bypass deterministic metrics entirely.
5. `compare` only diffs case IDs present in both runs.
6. `pytest tests -q` → 31 tests must stay green.

## Debugging anomalies

- Score 0 with no error → metric mismatch; inspect `actual` vs `expected`
  in the trace (`--trace` JSONL).
- `judge_reason` shows criteria hit/miss for keyword judge.
- `error` field → solve exception or timeout; check `timeout_s`.
- `invalid_dataset` → run `validate_dataset` problems list.
- REGRESSION verdict → `regressions[]` has per-case deltas; `new_failures`
  lists cases that flipped pass→fail.
