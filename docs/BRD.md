# BRD — Agent Evals

## 1. Business problem

Teams shipping LLM/agent systems cannot answer the question every AI
interview and every production review asks: **"how do you know it still
works?"** Prompt changes, model upgrades, and tool modifications silently
regress quality. Existing options are fragmented — ad-hoc scripts, vendor
studios, or nothing. The result:

- **Silent regressions** — a prompt tweak drops answer quality; nobody
  notices until users complain.
- **No shared definition of "good"** — quality lives in people's heads,
  not in versioned, runnable artifacts.
- **No audit trail** — when a run fails, there's no trace of what the
  system actually did.

## 2. Objectives

- **BO-1**: Versioned eval datasets (JSON) decoupled from the system under
  test — cases describe input/expected/metric, systems plug in via a
  `solve(input, case)` callable.
- **BO-2**: Deterministic metrics covering the common shapes — exact,
  contains, regex, JSON subset, numeric tolerance, set overlap — plus an
  LLM-as-judge seam for subjective quality.
- **BO-3**: Regression baselines — snapshot a run, diff a later run,
  surface score deltas, new failures, and improvements with a verdict.
- **BO-4**: Per-case tracing — every run emits JSONL spans with latency,
  inputs, actuals, scores for debugging and audit.
- **BO-5**: CI-friendly CLI — `run` exits non-zero below a pass threshold;
  `compare` exits non-zero on REGRESSION.
- **BO-6**: Package as skill + plugin so eval runs are invocable via
  commands in Devin sessions.

## 3. Stakeholders

| Stakeholder | Interest |
|---|---|
| ML/AI engineers | Regression safety before deploys |
| Engineering managers | Objective quality gates, trend visibility |
| FDE candidates (portfolio) | Evidence of eval-driven development |

## 4. Scope

**In scope**
- Dataset schema + validation (duplicate IDs, metric check, judge rubric
  requirement, `expect_error` negative tests)
- 6 deterministic metrics + composite aggregation with per-tag breakdowns
- LLM-as-judge seam (`rubric_judge` adapter + deterministic
  `keyword_judge` for offline runs)
- `EvalRunner`: timeouts (sub-second via `setitimer`), error capture,
  `expect_error` semantics, tracing, tag filtering
- Baseline snapshot/save/load + `compare` regression diff
- Human-readable + JSON reports
- CLI: `list`, `run`, `compare`
- 3 builtin demo systems (triage classifier, math evaluator, judge demo)
  + example datasets/baselines/traces
- Devin packaging: SKILL.md, plugin, workflow, docs

**Out of scope**
- Real LLM calls (judge seam accepts injected callable; keyword judge is
  the offline default)
- Distributed/parallel execution, result storage services
- Dataset versioning beyond a `version` int
- Statistical significance testing (means/deltas only)

## 5. Success criteria

1. `python -m evals list` → 3 builtin datasets.
2. `run builtin:triage|math|judge` → all pass_rate 1.0.
3. `run examples/datasets/custom-math.json` → file-format datasets work.
4. `run --baseline x.json` then `compare x.json builtin:triage` →
   `NO_CHANGE` verdict, exit 0.
5. A regressed solve produces `REGRESSION` verdict, exit 1 (test-covered).
6. `--trace` emits valid JSONL spans (test-covered).
7. `pytest tests/` → 31 tests green.
8. All artifacts committed to a public GitHub repo.

## 6. Risks

| Risk | Mitigation |
|---|---|
| Judge nondeterminism | Judge is an injected seam; keyword judge gives deterministic offline behavior; rubric is versioned with the case |
| Metric mismatch (score shapes) | All metrics normalize to [0,1]; `pass_threshold` configurable |
| Timeout portability | `setitimer` used (sub-second); gracefully absent on non-Unix |
| Baseline drift | Baseline stores dataset name+version; compare surfaces per-case deltas, not just aggregate |
