# Agent Evals

Evaluation harness for agent/LLM systems — versioned datasets, deterministic
metrics, LLM-as-judge seam, per-case tracing, and regression baselines with
diff verdicts. Pure stdlib, fully offline.

## Quickstart

```bash
PYTHONPATH=src python -m evals list
PYTHONPATH=src python -m evals run triage        # bare name or builtin:name
PYTHONPATH=src python -m evals run builtin:math
PYTHONPATH=src python -m evals run builtin:judge
PYTHONPATH=src python -m evals run examples/datasets/custom-math.json
PYTHONPATH=src python -m pytest tests -q   # 72 tests
```

## Features

- **Datasets** — JSON/JSONL cases with dev/test splits, stats, validation.
- **Metrics** — `exact`, `contains`, `regex`, `json` (subset), `numeric`,
  `set` (Jaccard), **`schema`** (required/types/values), **`trajectory`**
  (tool-call F1, order-sensitive), **`f1`** (token overlap), `judge`,
  `custom` — all normalized [0,1].
- **LLM-as-judge** — `rubric_judge` (pointwise), `pairwise_judge`
  (position-bias debiased A/B), `ensemble_judge`, `keyword_judge`
  (deterministic offline default).
- **Statistics** — Wilson CI on pass rates, bootstrap CI on mean scores,
  **McNemar paired test** on run comparisons — small deltas can't fake
  significance.
- **Runner** — `solve(input, case) -> actual`; parallel workers,
  per-case timeouts, input-hash caching, tag/split filters.
- **Tracing** — per-case JSONL spans: latency, IO, score, error.
- **Online evals** — `OnlineEvaluator` scores sampled production traces
  against rolling baselines with PSI/KS **drift alerts** and restart-safe
  JSON state.
- **Judge calibration** — human label files → consensus, percent
  agreement, **Cohen's kappa**, confusion matrix, CALIBRATED verdict.
- **Experiments** — named run groups pinning dataset+config; multi-run
  compare with CIs and best-label detection (prompt/model A/B).
- **Prompt registry** — immutable prompt versions + `compare_versions`
  with pairwise McNemar significance.
- **Real LLM judges** — `llm_judges.py`: Anthropic Messages API +
  any OpenAI-compatible endpoint (OpenAI/Azure/LiteLLM/Ollama/vLLM/
  Bedrock proxy), stdlib HTTP, env keys, robust grade parsing.
- **Multi-turn sessions** — `session` metric: per-turn specs reuse all
  metrics, `_history` context carry, partial credit.
- **HTTP API** — `evals serve`: full eval surface over JSON REST with a
  live OpenAPI 3 spec; online ingest, labels, calibration, experiments.
- **Budget gates** — `--max-wall-ms`, `--max-case-latency-ms`,
  `--max-mean-latency-ms`, `--min-pass-rate` fail runs on SLO breach.
- **Dataset flywheel** — `mine` promotes failed/low-scoring cases into
  new `mined`-tagged datasets with provenance.
- **History** — append-only run log + ASCII trend sparkline.
- **Reports** — self-contained HTML for runs and regression compares.
- **Regression** — `--baseline` snapshots; `compare` → `OK | NO_CHANGE |
  REGRESSION` + McNemar line. Exit 1 on REGRESSION — CI-gate ready.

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
| `compare` + McNemar | CI gate: regressions must be statistically significant |
| trajectory metric | tool-call logs from LangGraph/CrewAI/agent traces |
| history.jsonl | run store → W&B Weave / LangSmith |
