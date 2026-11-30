---
name: agent-evals
description: Run, author, and regression-check eval datasets for agent/LLM systems — trajectory/schema/text metrics, statistical CIs + McNemar, online production scoring with drift alerts, judge calibration, experiments, prompt versioning, and dataset mining. Use for `evals run|compare|stats|history|online|calibrate|mine|exp`, dataset authoring, or eval-gated changes.
argument-hint: "<run|compare|stats|history|list> <dataset> [options]"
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
PYTHONPATH=src python -m evals run builtin:<name>            # triage|math|judge|trajectory
PYTHONPATH=src python -m evals run <path.json|.jsonl>        # file dataset
# v4 additions
PYTHONPATH=src python -m evals run <ds> --judge mock            # canned LLM judge
PYTHONPATH=src python -m evals run <ds> --max-wall-ms 5000 \
    --max-case-latency-ms 2000 --min-pass-rate 0.9   # SLO gates
PYTHONPATH=src python -m evals run <ds> --tag T --split test --workers 8
PYTHONPATH=src python -m evals run <ds> --stats              # adds CIs to JSON
PYTHONPATH=src python -m evals run <ds> --baseline b.json --trace t.jsonl \
    --history h.jsonl --html report.html
PYTHONPATH=src python -m evals compare <baseline> <dataset> [--html c.html]
PYTHONPATH=src python -m evals stats <dataset>               # dataset stats
PYTHONPATH=src python -m evals history --file h.jsonl        # trend sparkline
# v3 — production parity
PYTHONPATH=src python -m evals online traces.jsonl --sample-rate 0.1 \
    --state oe.json --seal-baseline          # score live traces + drift alerts
PYTHONPATH=src python -m evals calibrate labels.jsonl <dataset>   # judge↔human kappa
PYTHONPATH=src python -m evals mine <dataset> --out mined.jsonl   # failures→cases
PYTHONPATH=src python -m evals exp create NAME <dataset> --version N --config '{}'
PYTHONPATH=src python -m evals exp record NAME run.json --label v2
PYTHONPATH=src python -m evals exp compare NAME                  # A/B table
PYTHONPATH=src python -m evals serve --port 8080                 # HTTP API + OpenAPI
PYTHONPATH=src python -m pytest tests -q                     # 72 tests
```

## Dataset format

```json
{"name": "math-demo", "version": 1,
 "cases": [{"id": "x1", "input": {...}, "expected": {...},
   "metric": "numeric", "tags": ["regression"], "split": "test",
   "timeout_s": 30, "expect_error": false,
   "rubric": "- must mention: sev-1\n- must not: guess"}]}
```

- `metric`: `exact|contains|regex|json|numeric|set|schema|trajectory|f1|judge|custom|session`
- `session`: `input={"turns":[...]}`, `expected={"turns":[{metric,expected}...]}` — per-turn scoring with `_history` carry
- `pass_threshold`: optional per-case override (partial-credit metrics)
- `trajectory`: expected/actual = tool-call lists `[{"tool","args"}]`;
  tag `ordered` for positional sensitivity; score = call F1.
- `schema`: expected = `{"required":[], "types":{}, "values":{}}`.
- `f1`: token-overlap for text answers.
- `judge` requires `rubric`; `expect_error` inverts pass semantics.
- File datasets map to builtin solves via `name` alias; JSONL = 1 case/line.

## Interpreting results

- `run` exit 0 iff `pass_rate >= --pass-threshold` (default 1.0).
- `--stats` adds `pass_rate_ci95` + `mean_score_ci95` — wide CIs on small
  datasets mean the delta isn't proven.
- `compare` prints a `mcnemar:` line — `significant` means the pass/fail
  flips are unlikely noise; verdict `REGRESSION` exits 1.
- `trajectory`/`f1`/`set` give partial credit — check `score`, not just
  `passed`.
- `cached: true` in results = served from input-hash cache.

## Rules

- Never delete failing cases or lower `--pass-threshold` to go green.
- Prefer `split: "test"` for gate datasets; iterate on `dev`.
- For agent systems, write `trajectory` cases — output-only metrics miss
  wrong-tool/wrong-order failures.
- Rubric judges need literal `must mention:`/`must not:` criteria.
- After changes: `pytest tests -q` (72 tests) must stay green.
