# PRD — Agent Evals (v2)

## 1. Architecture

```
┌────────────────────────────────────────────────────────────────┐
│  cases.py     EvalCase/Dataset, splits, JSONL load, stats()     │
├────────────────────────────────────────────────────────────────┤
│  metrics.py   exact contains regex json numeric set schema      │
│              trajectory f1  → [0,1] + per-tag/split aggregate  │
├────────────────────────────────────────────────────────────────┤
│  judge.py     rubric_judge · keyword_judge · ensemble_judge     │
│              pairwise_template_judge · pairwise_judge (debias) │
│              keyword_pairwise                                  │
├────────────────────────────────────────────────────────────────┤
│  stats.py     wilson CI · bootstrap mean CI · mcnemar ·         │
│              run_stats · compare_stats (paired)                │
├────────────────────────────────────────────────────────────────┤
│  runner.py    EvalRunner: ThreadPool workers, per-case          │
│              timeouts (future.result), input-hash cache,        │
│              tag/split filters, tracer spans                    │
├────────────────────────────────────────────────────────────────┤
│  tracing.py   JSONL spans per case                              │
│  history.py   append-only run log + ASCII trend sparkline       │
│  html_report  self-contained HTML run/compare reports           │
│  report.py    text report · baseline snapshot · compare diff    │
├────────────────────────────────────────────────────────────────┤
│  demo_systems triage/math/judge/trajectory builtins + solves     │
│  cli.py       list|run|compare|stats|history                    │
└────────────────────────────────────────────────────────────────┘
```

## 2. Module spec

### 2.1 `cases.py`
```python
EvalCase(id, input, expected, metric, tags, rubric, split, timeout_s,
         expect_error)
Dataset(name, version, cases) — .load (JSON or JSONL), .by_tag,
  .by_split, .stats()
validate_dataset(ds) -> problems[]
```
Splits: `dev` (iterate) / `test` (gate). Metrics now include `schema`,
`trajectory`, `f1`.

### 2.2 `metrics.py`
| Metric | Behavior |
|---|---|
| `exact` `contains` `regex` | as before |
| `json` | dict subset match / scalar equality / JSON-string parse |
| `numeric` | float, 1% relative tolerance |
| `set` | Jaccard |
| `schema` | `{"required":[], "types":{}, "values":{}}` spec on dict output |
| `trajectory` | tool-call sequence F1 — multiset overlap of (tool,args); `ordered` tag switches to positional alignment |
| `f1` | token-level SQuAD-style F1 for text |
| `judge`/`custom` | routed to runner |

Trajectory normalization accepts `{tool,args}`, `{action:{tool,args}}`,
`{name,arguments}`, or bare strings.

### 2.3 `judge.py`
- `rubric_judge(template, call)` — pointwise LLM seam.
- `keyword_judge` — deterministic `must mention:`/`must not:` scoring.
- `ensemble_judge(judges)` — mean score + concatenated reasons.
- `pairwise_template_judge(template, call)` — A/B winner via LLM.
- `pairwise_judge(pair_fn)` — **position-bias debias**: runs (a,b) then
  (b,a); consistent verdict wins, inconsistent → tie.
- `keyword_pairwise` — deterministic pairwise via keyword scores.

### 2.4 `stats.py`
- `wilson_interval(passes, n, z=1.96)` — binomial CI for pass_rate.
- `bootstrap_mean_ci(scores, iters=2000, seed=42)` — percentile CI.
- `mcnemar(b, c)` — paired test on pass/fail flips; chi² + p-value +
  `significant` (p<0.05).
- `run_stats(run)` — n, pass_rate + CI95, mean_score + CI95.
- `compare_stats(baseline, current)` — paired comparison over shared case
  IDs with McNemar.

### 2.5 `runner.py`
```python
EvalRunner(solve, judge=keyword_judge, pass_threshold=1.0,
           tracer=None, workers=1, cache=None)
.run(dataset, tag=None, split=None) -> result
```
- `workers>1` → `ThreadPoolExecutor` over cases.
- Every solve runs in a worker thread → `future.result(timeout)` enforces
  per-case `timeout_s` even at workers=1 (timed-out threads are abandoned,
  not killed — documented).
- `cache` dict persists `(actual, error)` by `(case.id, input_hash)` —
  repeat runs skip solve entirely (`cached: true` in results).
- Result rows gain `split`, `cached`, `wall_ms` on the run.

### 2.6 `history.py`
`record(run, path)` appends summary+CI entry to JSONL;
`load(path, dataset, limit)`; `trend(path, dataset)` renders ASCII
sparkline + latest/best/worst.

### 2.7 `html_report.py`
`render_html(run)` — self-contained page: CI cards, by-tag chips, cases
table. `render_compare_html(diff)` — verdict-colored regression report.

### 2.8 `cli.py`
| Command | Notes |
|---|---|
| `list` | builtin datasets + case counts |
| `run <ds>` | `--tag --split --workers --baseline --trace --history --html --json --stats --pass-threshold` |
| `compare <base> <ds>` | `--workers --html --json`; includes McNemar line |
| `stats <ds>` | dataset statistics (splits/metrics/tags/expect_error) |
| `history` | `--file --dataset --json` trend view |

## 3. Data model

Dataset: `{name, version, cases:[{id,input,expected,metric,tags,rubric,
split,timeout_s,expect_error}]}`. JSONL = one case per line.
Baseline: `{dataset, dataset_version, run_id, cases{id:{score,passed}},
summary}`. History line: `{ts, run_id, dataset, n, pass_rate,
pass_rate_ci95, mean_score, mean_score_ci95, workers, wall_ms}`.

## 4. Non-functional requirements

- **NFR-1 Determinism**: metrics/judges pure; bootstrap CI seeded.
- **NFR-2 Offline**: builtins+tests need no network/keys.
- **NFR-3 Bounded**: per-case timeouts enforced via futures; workers capped
  by caller.
- **NFR-4 CI-friendly**: exit codes; `--stats` JSON for gates.
- **NFR-5 Statistical honesty**: CIs on every aggregate; McNemar prevents
  over-reading small diffs.

## 5. Production mapping

| Demo | Production |
|---|---|
| `solve` callable | agent pipeline / model endpoint under eval |
| `keyword_judge` | `rubric_judge`/`pairwise_judge` over GPT-4/Claude; or DeepEval/Ragas/Promptfoo scorers |
| trajectory metric | tool-call logs from agent framework (LangGraph/ CrewAI traces) |
| JSONL trace | OpenTelemetry → Langfuse/Braintrust/Arize |
| history.jsonl | append to run store; W&B Weave / LangSmith |
| `compare` + McNemar | CI gate requiring statistical significance |
| HTML report | static artifact published per run |
