# PRD — Agent Evals (v4.1)

v3 aligns the harness with production eval platforms (LangSmith, Braintrust,
MLflow, AWS calibrated-agent-evaluation, Arize): offline experiments,
online production scoring, judge calibration, drift detection, and the
dataset flywheel.

## 1. Architecture

```
OFFLINE                              ONLINE / OPS
────────                             ──────────
cases.py ─ datasets/splits/JSONL     online.py ─ OnlineEvaluator
metrics.py ─ 9 deterministic metrics   sample → score recorded traces
judge.py ─ pointwise/pairwise/ensemble  rolling window vs baseline
stats.py ─ Wilson/bootstrap/McNemar     PSI/KS drift → alerts
runner.py ─ workers/timeouts/cache   drift.py ─ psi + ks_2samp
tracing.py ─ JSONL spans             annotations.py ─ human labels,
report.py ─ text/baseline/compare      agreement, kappa, calibration
experiments.py ─ named run groups    mining.py ─ failures → dataset
prompts.py ─ version registry +       candidates (flywheel)
  A/B version compare                history.py ─ run log + trend
html_report.py ─ HTML reports        cli.py ─ run|compare|stats|
                                       history|online|calibrate|
                                       mine|exp
```

## 2. New modules (v3)

### 2.1 `online.py` — OnlineEvaluator
Scores **recorded** production outputs (never re-runs the system):
```python
OnlineEvaluator(judge=keyword_judge, sample_rate=0.1, window=200,
                drift_psi=0.25, seed=42, state_path=None)
ev.ingest({"id","input","actual","expected"?,"metric"?,"rubric"?})
  → score record | None (unsampled)
ev.seal_baseline()   # freeze window as drift reference
ev.status()          # seen/sampled/window/alerts
```
- Deterministic sampling via seeded RNG; state persists to JSON
  (scores, baseline, records, alerts) for restart-safe deployments.
- Drift check on each ingest once windows ≥20: PSI vs baseline →
  alert records `{kind:"drift", psi, ks, reason}`.

### 2.2 `drift.py`
- `psi(expected, actual, k=10, categorical=False)` — Population Stability
  Index with **add-half smoothing** (sparse-bin safe; verified: same-dist
  ≈0.17, shifted ≈7.1).
- `ks_2samp(a, b)` — two-sample KS statistic + asymptotic p.
- `detect_drift(baseline, current, min_n=10, psi_threshold=0.25,
  ks_alpha=0.05)` — combined verdict; insufficient-sample guard.

### 2.3 `annotations.py` — calibration
- `load_labels(jsonl)` / `consensus_labels` (majority vote, ties →
  `AMBIGUOUS`).
- `labels_from_run(run)` — derive pass/fail labels from eval results.
- `percent_agreement`, `cohens_kappa` (po/pe corrected),
  `confusion_matrix`.
- `calibrate(judge_labels, human_labels)` → agreement, kappa,
  disagreements, confusion, verdict `CALIBRATED|MARGINAL|UNCALIBRATED`
  (κ≥0.8 / ≥0.6 / below). Kappa exposes judges that never predict the
  minority class even at high raw agreement — verified live.

### 2.4 `experiments.py` — ExperimentStore
```python
store.create(name, dataset, dataset_version, config)
store.record_run(name, run_result, label="prompt-v2")
store.compare(name) → per-run pass_rate + CI95 + mean + best
```
JSON-persisted; `compare_report` renders the multi-run table. This is the
prompt/model-version A/B surface.

### 2.5 `mining.py` — dataset flywheel
`mine_from_dataset_run(dataset, run, include_low_score, score_floor)`
joins failures back to source cases → candidate dicts tagged `mined`,
`split=dev`, with `mined_from` provenance; `export_candidates` writes
JSONL. Verified: a 0.857 trajectory case auto-promoted.

### 2.6 `prompts.py` — PromptRegistry + compare_versions
- `register(name, version, template, metadata)` — immutable versions,
  latest-by-timestamp resolution.
- `compare_versions(dataset, {label: solve_fn})` — runs all variants,
  returns table + pairwise `compare_stats` (McNemar) vs baseline label +
  `best`.

## 3. CLI additions

| Command | Purpose |
|---|---|
| `online <traces.jsonl>` | score production traces; `--sample-rate --state --seal-baseline` |
| `calibrate <labels.jsonl> [dataset]` | judge↔human kappa/agreement; `--baseline` for saved runs |
| `mine <dataset> --out f.jsonl` | export failures/low-scorers as new cases |
| `exp create|record|list|compare` | experiment registry + version A/B |

## 4. Data model additions

- Online state JSON: `{seen, scores[], baseline[], in_baseline, records[],
  alerts[]}`
- Label JSONL: `{case_id, label, annotator, ts}`
- Mined case: original spec + `mined_from:{run_id, score, error, ts}`
- Experiment JSON: `{experiments:{name:{dataset, dataset_version, config,
  runs:[{run_id,label,ts,summary,snapshot}]}}}`

## 5. Non-functional requirements (additions)

- **NFR-6 Statistical validity**: PSI uses add-half smoothing; drift
  requires min_n samples; kappa guards against constant predictors.
- **NFR-7 Restart safety**: online evaluator state round-trips JSON.
- **NFR-8 Determinism**: sampling seeded; bootstrap seeded; version
  "latest" resolved by timestamp.

## 6. v4 modules

### 6.1 `llm_judges.py` — real judge backends (stdlib HTTP)
- `openai_compatible_judge(base_url, api_key, model, template)` — any
  `/chat/completions` endpoint: OpenAI, Azure, LiteLLM, Ollama, vLLM,
  Bedrock proxies. Returns `(pointwise, pairwise)` judge callables.
- `anthropic_judge(api_key, model, ...)` — Anthropic Messages API.
- `parse_grade(text)` — robust JSON extraction: `{score,reason}` /
  `{winner,reason}`, clamped, unparseable → score 0 with raw capture.
- `mock_llm_judge(responses)` — canned-response judge for offline tests.
- Keys via args/env (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`) — never
  hardcoded; 60s timeout on all calls.

### 6.2 Multi-turn sessions (`runner._run_session`)
- `metric: "session"` + `input: {"turns": [...]}` +
  `expected: {"turns": [{"metric","expected"}, ...]}`.
- solve() called per turn with `{_turn, _history}` enrichment — stateful
  context carried; per-turn specs reuse ALL metrics incl. judge.
- Score = mean of turn scores; mid-session solve error fails the case
  with `turn N:` prefix. Partial credit via `pass_threshold`.

### 6.3 `budgets.py` — run gates
`check_budgets(run, max_wall_ms, max_case_latency_ms,
max_mean_latency_ms, min_pass_rate)` → violations list; CLI flags
`--max-wall-ms --max-case-latency-ms --max-mean-latency-ms
--min-pass-rate` — violations fail the run (exit 1) alongside
pass_threshold. `--judge keyword|mock` selects judge backend.

## 7. HTTP API (`api.py`)

Stdlib `ThreadingHTTPServer` + JSON router — the whole eval surface over
HTTP with a live OpenAPI 3 spec at `/openapi.json`.

| Endpoint | Purpose |
|---|---|
| `GET /healthz` `/openapi.json` | health + spec |
| `GET /v1/datasets` | builtin datasets + stats |
| `POST /v1/run` | run dataset (builtin/path/inline cases), tag/split/workers/threshold |
| `POST /v1/compare` | diff vs baseline snapshot |
| `POST /v1/online/ingest` `GET /v1/online/status` | production trace scoring + status |
| `POST /v1/labels` `GET /v1/calibrate` | human labels + judge↔human kappa |
| `GET/POST /v1/experiments` `POST .../runs` `GET .../compare` | experiment registry |

`EvalAPI` holds shared state (`api-state/`): OnlineEvaluator with
persistent windows, ExperimentStore, append-only labels.jsonl.
CLI: `python -m evals serve --port 8080`.

## 8. Production mapping (updated)

| Component | Production equivalent |
|---|---|
| `OnlineEvaluator` | LangSmith online evaluators / Arize online scoring jobs |
| `drift.py` | Evidently/Arize drift monitors on score+input features |
| `annotations.calibrate` | judge calibration workflow (Airbnb/AWS pattern) |
| `experiments` | LangSmith experiments / Braintrust experiment groups |
| `mining` | "add production trace to dataset" flywheel |
| `prompts` | LangSmith prompt hub / Braintrust versions |
| `compare_versions` | prompt A/B with significance (McNemar) |
| `llm_judges` | real judge calls: Anthropic API, OpenAI-compatible endpoints (LiteLLM/Ollama/vLLM/Bedrock proxy) |
| `session` metric | multi-turn thread evals (LangSmith threads) |
| `budgets` | SLO gates: latency/cost/pass-rate floors on every run |
| `api.py` | FastAPI-style service surface (stdlib); swap handler for FastAPI/Starlette in prod |
