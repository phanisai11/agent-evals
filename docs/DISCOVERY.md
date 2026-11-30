# Discovery — Agent Evals (v3)

## Data flow

```
dataset.json/.jsonl ──► Dataset.load ──► validate_dataset
        │                                        │
        │                              EvalRunner.run(tag, split)
        │                                        │
        │              workers>1 → ThreadPoolExecutor.map(run_case)
        │                                        │
        │   per case: cache? → solve(input, case) in worker thread
        │             → future.result(timeout_s) → error capture
        │             → metric dispatch (or judge / expect_error)
        │             → span.finish(score, passed)
        ▼
   results[] + aggregate(by_tag, by_split)
        │
        ├──► report() / render_html()     — human + HTML output
        ├──► baseline_snapshot → compare() — OK|NO_CHANGE|REGRESSION
        │                              + paired stats (McNemar, CIs)
        ├──► tracer.export_jsonl()        — per-case spans
        └──► history.record()             — JSONL log + sparkline trend
```

## Extension points

| Want to… | Touch | Contract |
|---|---|---|
| Eval a new system | `_BUILTIN` in cli.py or `EvalRunner(solve)` | `solve(input, case) -> actual` |
| Add a metric | `metrics.METRICS[name] = fn(actual, expected, case) -> float` | return [0,1]; add to `VALID_METRICS` |
| Add a builtin dataset | `demo_systems.py` + `_BUILTIN`/`_NAME2KEY` in cli | Dataset factory + solve fn |
| Swap/ensemble judges | `judge=` param or `ensemble_judge([...])` | `(rubric, input, actual, expected) -> {score, reason}` |
| Pairwise A/B evals | `pairwise_judge(pair_fn)` debias wrapper | `(rubric, input, a, b) -> {winner, reason}` |
| Persist runs | `history.record(run, path)` | JSONL append |
| Share results | `render_html(run)` / `render_compare_html(diff)` | self-contained HTML string |

## Invariants

1. Scores normalize to [0,1]; `passed = score >= pass_threshold`
   (expect_error inverts this deliberately).
2. `solve` gets `(input, case)`; may read `case` but must not mutate
   the dataset. Thread-safety required when `workers>1`.
3. Judge cases bypass deterministic metrics entirely.
4. `trajectory` treats call lists as bags unless `ordered` tag present.
5. `compare` only diffs case IDs present in both runs; baselines store
   dataset name+version for drift detection.
6. Cache key = `(case.id, sha256(input))` — safe for deterministic solves
   only; bypass cache for nondeterministic systems.
7. `pytest tests -q` → 48 tests must stay green.

## Debugging anomalies

- Score 0, no error → metric mismatch; inspect `actual` vs `expected`
  via `--trace` JSONL.
- Partial scores on `trajectory`/`f1`/`set` → read `score`, compute the
  overlap yourself; `ordered` tag explains order-sensitive misses.
- `judge_reason` → criteria hit/miss (keyword) or LLM rationale.
- `error` → solve exception or `timeout after Xs`; check `timeout_s`.
- REGRESSION verdict → `regressions[]` deltas + `new_failures`;
  `mcnemar.significant` tells you if flips beat noise.
- Wide `pass_rate_ci95` → dataset too small; add cases before trusting
  small deltas.


## v3 modules

| Module | Role |
|---|---|
| `online.py` | `OnlineEvaluator` — sampled production-trace scoring, rolling windows, PSI/KS drift alerts, JSON state |
| `drift.py` | `psi` (add-half smoothed), `ks_2samp`, `detect_drift` |
| `annotations.py` | human labels → consensus, agreement, Cohen's kappa, `calibrate` verdicts |
| `experiments.py` | `ExperimentStore` — named run groups, multi-run compare with CIs |
| `prompts.py` | `PromptRegistry` (immutable versions) + `compare_versions` A/B |
| `mining.py` | `mine_from_dataset_run` → `mined` candidates + `export_candidates` |

## v3 invariants

8. Online evals score **recorded** outputs — never re-run production.
9. Drift detection requires ≥min_n samples; PSI uses add-half smoothing.
10. Kappa < 0.6 = UNCALIBRATED judge — do not gate on it.
11. Mined cases keep original spec + `mined_from` provenance, split=dev.
12. Experiment runs snapshot the full case map for later diffing.
