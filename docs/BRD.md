# BRD — Agent Evals (v4)

## 1. Business problem

Teams shipping LLM/agent systems cannot answer the question every AI
interview and every production review asks: **"how do you know it still
works?"** A first-pass eval script is not enough — real agent systems
need measurement of *behavior* (tool trajectories, structured outputs,
text quality), *statistics* (is a 2% delta real?), and *operations*
(parallel runs, history, shareable reports).

v1 proved the core loop. v2 addresses the gaps that separate a demo from
a system an FDE would actually deploy:

- **Agent behavior isn't scalar** — "did it call the right tools in the
  right way?" needs trajectory metrics, not string matching.
- **Small deltas lie** — pass-rate moves of ±1 case are noise without
  confidence intervals and paired significance tests.
- **Serial runs don't scale** — 500-case golden sets need parallelism.
- **Results evaporate** — without history and reports, evals can't trend
  or be reviewed.

## 2. Objectives

- **BO-1**: Measure agent *trajectories* — tool-call precision/recall/F1
  with order sensitivity — alongside output metrics (schema, text F1).
- **BO-2**: Statistical honesty — Wilson CIs on pass rates, bootstrap CIs
  on mean scores, McNemar paired test so regressions must be significant.
- **BO-3**: Scale — parallel case execution, per-case timeouts that hold
  under concurrency, result caching for repeat runs.
- **BO-4**: Dataset engineering — dev/test splits, JSONL import, dataset
  statistics.
- **BO-5**: Judge robustness — ensemble judging and position-bias-debiased
  pairwise comparison.
- **BO-6**: Operations — append-only run history with trend sparklines,
  self-contained HTML reports, richer CLI.
- **BO-7** (v3): Production parity — online scoring of live traces,
  judge↔human calibration (Cohen's kappa), distribution drift detection
  (PSI/KS), named experiments for version A/B, prompt registry, and the
  failure→dataset flywheel.

## 3. Scope (delta from v1)

**Added**
- Metrics: `schema` (required/types/values), `trajectory` (tool-call F1,
  `ordered` tag), `f1` (token overlap)
- `stats.py`: Wilson + bootstrap CIs, McNemar, `run_stats`,
  `compare_stats`
- `runner.py`: `workers` parallelism, future-based timeouts, input-hash
  `cache`, `split` filter, `wall_ms`
- `cases.py`: `split` field, `by_split`, `stats()`, JSONL loading
- `judge.py`: `ensemble_judge`, `pairwise_template_judge`,
  `pairwise_judge` (A/B swap debias), `keyword_pairwise`
- `history.py`: JSONL run log + sparkline trend
- `html_report.py`: self-contained HTML run + compare reports
- CLI: `stats`, `history`, `--workers/--split/--history/--html/--stats`
- 4th builtin dataset (`trajectory-demo`) exercising all new metrics

**v3 added**
- `online.py` OnlineEvaluator — sampled production-trace scoring, rolling
  windows, drift alerts, JSON state persistence
- `drift.py` — PSI (add-half smoothed) + two-sample KS + combined verdict
- `annotations.py` — human label files, consensus, percent agreement,
  Cohen's kappa, confusion matrix, calibration verdicts
- `experiments.py` — named experiment store, multi-run compare with CIs
- `prompts.py` — versioned prompt registry + A/B `compare_versions`
- `mining.py` — failed/low-scoring cases → `mined` dataset candidates
- CLI: `online`, `calibrate`, `mine`, `exp` subcommands

**v4 added**
- `llm_judges.py` — real Anthropic + OpenAI-compatible judge adapters
  (stdlib HTTP, env keys, parse_grade normalization, mock judge)
- Multi-turn `session` metric — per-turn specs reuse all metrics,
  `_history` context carry, partial credit
- `budgets.py` + CLI flags — wall/case/mean-latency + min-pass-rate gates
- `--judge keyword|mock` backend selection
- 5th builtin dataset (`session-demo`); 66 tests

**Unchanged**: dataset schema core, metrics, judge seam, tracing,
baseline/compare verdicts, CLI exit-code contract.

## 4. Success criteria

1. `run builtin:trajectory` → 4 cases, schema/trajectory/f1/ordered tags
   all scored; partial trajectory → F1 0.857 (visible partial credit).
2. `run --stats` → JSON includes `pass_rate_ci95`, `mean_score_ci95`.
3. `compare` → includes `mcnemar` line with p-value + significance.
4. `--workers 4` → parallel run, `wall_ms` recorded.
5. Shared cache → second run serves `cached: true`, solve called once.
6. `stats`/`history` commands → dataset stats + sparkline trend.
7. `--html` → self-contained report files for run and compare.
8. `pytest` → 48 tests green.

## 5. Risks

| Risk | Mitigation |
|---|---|
| Thread-unsafe solve functions | Documented; cache keyed per case; workers opt-in |
| Abandoned timed-out threads | Futures timeout doesn't kill threads — bounded by case count; production would use process isolation |
| McNemar on tiny datasets | Reported but verdict still uses score deltas; significance is advisory in text |
| Bootstrap cost | 2000 iters × n cases — sub-second at demo scale; seeded for determinism |
