# TDD — Agent Evals

## 1. Test strategy

- **Framework**: pytest, 31 tests, pure stdlib (no deps)
- **Layers**: unit (metrics, judge, cases, report) + integration
  (EvalRunner end-to-end, CLI-path datasets, tracing export)
- **Fixtures**: builtin datasets (triage/math/judge), inline `ds()` builder,
  tmp_path for baseline/trace files
- **Determinism**: scripted solve lambdas; keyword_judge as the offline judge

## 2. Test cases

### TC-C: Dataset validation
| ID | Scenario | Expected |
|---|---|---|
| TC-C1 | valid dataset | `[]` problems |
| TC-C2 | duplicate case id | "duplicate" problem |
| TC-C3 | unknown metric | "unknown metric" problem |
| TC-C4 | judge metric w/o rubric | "rubric" problem |
| TC-C5 | empty cases | problem reported |

### TC-M: Metrics
| ID | Input | Expected |
|---|---|---|
| TC-M1 | exact "YES" vs "yes" | 1.0; vs "no" → 0.0 |
| TC-M2 | contains "sev-1" in text | 1.0 / 0.0 |
| TC-M3 | regex `\bP[1-4]\b` | match→1.0, miss→0.0 |
| TC-M4 | json subset {severity:P1} | pass/fail/invalid-json→0.0 |
| TC-M5 | numeric 100 vs 100.5 / 110 | 1.0 / 0.0 (1% tol) |
| TC-M6 | set Jaccard | 1.0 / ≈0.333 / 0.0 |
| TC-M7 | aggregate | n, pass_rate (4dp), mean, by_tag |

### TC-J: Judge
| ID | Scenario | Expected |
|---|---|---|
| TC-J1 | keyword_judge rubric must/must-not | 1.0 vs 0.0 |
| TC-J2 | rubric_judge adapter | prompt templated, score clamped, reason passed through |

### TC-R: Runner
| ID | Scenario | Expected |
|---|---|---|
| TC-R1 | solve returns "yes" vs expected YES | passed, pass_rate 1.0 |
| TC-R2 | solve raises RuntimeError | error captured, score 0, not passed |
| TC-R3 | solve sleeps > timeout_s=0.05 | "timeout" in error |
| TC-R4 | expect_error + solve raises | passed=True |
| TC-R5 | expect_error + solve succeeds | passed=False |
| TC-R6 | judge dataset via keyword_judge | pass_rate 1.0 |
| TC-R7 | tag filter "severity" | n=1, correct case |
| TC-R8 | invalid dataset | status=invalid_dataset |

### TC-T: Tracing
| ID | Scenario | Expected |
|---|---|---|
| TC-T1 | run records span | fields populated, passed/score set |
| TC-T2 | export_jsonl | N lines, valid JSON per line |

### TC-G: Regression
| ID | Scenario | Expected |
|---|---|---|
| TC-G1 | baseline good → current regresses on b | verdict REGRESSION, b in regressions, pass_rate delta −0.5 |
| TC-G2 | identical runs | verdict NO_CHANGE |
| TC-G3 | baseline save/load | snapshot round-trips cases+summary |
| TC-G4 | report/compare_report | renders key fields |

### TC-D: Demo systems
| ID | Scenario | Expected |
|---|---|---|
| TC-D1 | triage_solve oom text | top_signature=out_of_memory |
| TC-D2 | triage_solve clean text | top_signature=none |
| TC-D3 | math_solve arithmetic | 14, 256; "import os" raises |
| TC-D4 | builtin datasets end-to-end | pass_rate 1.0 each |

## 3. Input → output examples

### Example 1 — run builtin dataset
```
$ PYTHONPATH=src python -m evals run builtin:triage
 eval run a234fcfd9290 — triage-demo v1
  cases: 6   pass_rate: 1.0   mean_score: 1.0
  by_tag: clean=1.0, edge=1.0, regression=1.0, severity=1.0
```

### Example 2 — custom dataset file
```
$ python -m evals run examples/datasets/custom-math.json
 eval run 8e4bbfdcdd0f — math-demo v1
  cases: 3   pass_rate: 1.0   mean_score: 1.0
  by_tag: edge=1.0, regression=1.0
```

### Example 3 — baseline + regression compare
```
$ python -m evals run builtin:triage --baseline baselines/triage.json
$ python -m evals compare baselines/triage.json builtin:triage
 compare a234fcfd9290 → c08f61459756: NO_CHANGE
  pass_rate 1.0 → 1.0 (+0.0000)
```
A regressed solve yields `REGRESSION`, per-case `▼ case: was → now`,
exit code 1.

### Example 4 — trace span (JSONL)
```json
{"trace_id":"a234fcfd9290","case_id":"tri-oom","span":"case",
 "latency_ms":0.29,"input":"kernel: oom-killer invoked, MemoryError...",
 "actual":{"top_signature":"out_of_memory","severity":"P1",...},
 "expected":{"top_signature":"out_of_memory"},"score":1.0,"passed":true,
 "tags":["regression"],"error":null}
```

### Example 5 — judge case
```
$ python -m evals run builtin:judge
 eval run ... — judge-demo v1
  cases: 2   pass_rate: 1.0   mean_score: 1.0
  by_tag: llm-judge=1.0
```

## 4. Coverage

`pytest tests/` → **31 passed**. All 6 deterministic metrics, judge seam
(both impls), runner paths (pass/error/timeout/expect_error/tag/invalid),
tracing export, regression diff (REGRESSION/NO_CHANGE/improvements),
baseline round-trip, and all three builtin datasets are covered.
