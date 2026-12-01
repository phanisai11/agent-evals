# TDD — Agent Evals (v4)

## 1. Test strategy

- **Framework**: pytest, 72 tests, pure stdlib
- **Layers**: unit (metrics incl. schema/trajectory/f1, judge incl.
  pairwise/ensemble, stats, history, html) + integration (runner
  workers/cache/splits/timeouts, CLI-path datasets)
- **Fixtures**: builtin datasets (triage/math/judge/trajectory), inline
  `ds()` builder, tmp_path for files

## 2. Test cases

### TC-C: Dataset validation (v1, unchanged)
Duplicate IDs, unknown metric, judge-without-rubric, empty, missing input.

### TC-M: Metrics
| ID | Metric | Scenario | Expected |
|---|---|---|---|
| TC-M1-6 | exact/contains/regex/json/numeric/set | as v1 | 0/1 or Jaccard |
| TC-M7 | aggregate | n, pass_rate, mean, by_tag, by_split | aggregates |
| TC-M8 | `schema` | required/types/values spec | pass on conforming dict; fail on missing/wrong-type/disallowed-value |
| TC-M9 | `trajectory` | exact call list | 1.0; subset → F1≈0.667; empty actual → 0.0 |
| TC-M10 | `trajectory`+`ordered` | swapped order | <1.0 |
| TC-M11 | `f1` | identical/partial/unrelated text | 1.0 / (0,1) / 0.0 |

### TC-J: Judge
| ID | Scenario | Expected |
|---|---|---|
| TC-J1-2 | keyword_judge, rubric_judge adapter | as v1 |
| TC-J3 | `pairwise_judge(keyword_pairwise)` debias | consistent winner survives swap; winner="a"/"b" correctly |
| TC-J4 | `ensemble_judge` | mean score, judge="ensemble", votes attached |

### TC-S: Statistics
| ID | Scenario | Expected |
|---|---|---|
| TC-S1 | `wilson_interval(8,10)` | CI bounds bracket ~0.8, excludes 0/1 |
| TC-S2 | `wilson_interval(0,0)` | (0,0) |
| TC-S3 | `mcnemar(10,1)` | significant=True; `(2,3)` not; `(0,0)` p=1.0 |
| TC-S4 | `compare_stats` paired | regressions/improvements counts + CI fields |

### TC-R: Runner (v2 additions)
| ID | Scenario | Expected |
|---|---|---|
| TC-R9 | `workers=4`, 8 cases | all pass, workers=4 in result |
| TC-R10 | shared cache, 2 runs | solve called once; `cached: true` |
| TC-R11 | `split="test"` filter | only test-split cases run |
| TC-R12 | `.jsonl` dataset load | cases parsed, name=stem |
| TC-R13 | `Dataset.stats()` | counts by split/metric/tag |
| (v1) | timeout/error/expect_error/tag/invalid/judge/tracer | unchanged, all pass |

### TC-H: History + HTML
| ID | Scenario | Expected |
|---|---|---|
| TC-H1 | record+load+trend | entry has CI fields; trend text renders |
| TC-H2 | render_html | contains report markup, CI values |
| TC-H3 | render_compare_html | verdict-colored compare page |

## 3. Input → output examples

### Example 1 — trajectory eval (partial credit)
```
$ python -m evals run builtin:trajectory
 eval run 73de23f8b9c2 — trajectory-demo v1
  cases: 4   pass_rate: 0.75   mean_score: 0.9643
  by_tag: edge=0.8571, ordered=1.0, regression=1.0, schema=1.0, text=1.0
  failures (1):
    ✗ tr-extra: score=0.8571        # F1: 3/4 expected calls matched
```

### Example 2 — stats + workers + history
```
$ python -m evals stats builtin:math
math-demo v1: 5 cases
  splits: {'dev': 5, 'test': 0}
  metrics: {'numeric': 4, 'exact': 1}
  tags: {'edge': 1}   expect_error: 1

$ python -m evals run builtin:math --workers 4 --history h.jsonl --html r.html
 eval run ... — math-demo v1   cases: 5   pass_rate: 1.0   mean_score: 1.0
html report → r.html

$ python -m evals history --file h.jsonl
1 runs recorded
pass_rate trend: ▄
  latest=1.0  best=1.0  worst=1.0
```

### Example 3 — compare with significance
```
$ python -m evals compare baselines/triage.json builtin:triage --workers 4
 compare a234fcfd9290 → 319881e0b257: NO_CHANGE
  pass_rate 1.0 → 1.0 (+0.0000)
  mcnemar: b=0 c=0 chi2=0.0 p=1.0 (not significant)
```

### Example 4 — trace span (unchanged format, adds split/cached)
```json
{"trace_id":"...","case_id":"tri-oom","span":"case","latency_ms":0.29,
 "input":"...","actual":{...},"expected":{...},"score":1.0,
 "passed":true,"tags":["regression"],"error":null}
```

## 4. Coverage

`pytest tests/` → **48 passed**. New coverage: schema/trajectory/f1
metrics, ordered-trajectory, pairwise debias, ensemble, Wilson/bootstrap/
McNemar stats, workers parallelism, cache hits, split filters, JSONL load,
dataset stats, history trend, HTML reports — on top of all v1 coverage.


## 5. v3 test cases

### TC-A: Annotations/calibration
| ID | Scenario | Expected |
|---|---|---|
| TC-A1 | consensus labels incl. tie | majority wins; tie → AMBIGUOUS |
| TC-A2 | percent_agreement / cohens_kappa | 0.5 agreement; kappa fields present |
| TC-A3 | calibrate identical labels | CALIBRATED, kappa=1.0 |
| TC-A4 | constant judge vs varied human | kappa < 0.5 (exposes no-variance judge) |
| TC-A5 | load_labels JSONL | per-annotator keys parsed |

### TC-D: Drift
| ID | Scenario | Expected |
|---|---|---|
| TC-D1 | PSI same vs shifted gaussians | same <0.25 no drift; shifted drift=True, psi>0.25 |
| TC-D2 | PSI categorical | category flip → psi>0.25 |
| TC-D3 | ks_2samp identical/separated | d=0 / d>0.9 p<0.01 |

### TC-O: Online evaluator
| ID | Scenario | Expected |
|---|---|---|
| TC-O1 | sample_rate=1.0, 30 traces | all scored 1.0, status counts correct |
| TC-O2 | state_path persist | reload restores seen=20 |
| TC-O3 | good→bad traffic after seal_baseline | drift alert emitted |

### TC-E: Experiments
| ID | Scenario | Expected |
| --- | --- | --- |
| TC-E1 | create/record×2/compare | runs listed, best label, report renders |
| TC-E2 | store reload | experiments persist |

### TC-M2: Mining
| ID | Scenario | Expected |
|---|---|---|
| TC-Mi1 | one failing case | exactly mined-b candidate, tags+split+provenance |
| TC-Mi2 | export_candidates | JSONL written, count correct |

### TC-P: Prompt versions
| ID | Scenario | Expected |
|---|---|---|
| TC-P1 | registry register/versions/get | latest-by-ts resolution |
| TC-P2 | compare_versions good vs bad | best=v1, pairwise regressions ≥1, report renders |

**v3 subtotal: 59. v4 adds 7 → 66 total.**


## 6. v4 test cases

### TC-LLM: LLM judge adapters
| ID | Scenario | Expected |
|---|---|---|
| TC-LLM1 | parse_grade JSON score | clamped 0..1, reason captured |
| TC-LLM2 | parse_grade winner/tie/invalid | winner normalized; bad → tie; no-json → 0 |
| TC-LLM3 | mock_llm_judge canned | returns queued response |
| TC-LLM4 | openai_compatible_judge (mocked urlopen) | correct URL/payload/model; parses score |

### TC-SESS: Sessions
| ID | Scenario | Expected |
|---|---|---|
| TC-SESS1 | 3-turn session, all specs pass | pass_rate 1.0, turn_scores=[1,1,1], history carried |
| TC-SESS2 | partial turn failure w/ threshold | score=0.5, passed via pass_threshold |
| TC-SESS3 | solve raises on turn 1 | case fails, error "turn 1: ..." |

### TC-B: Budgets
| ID | Scenario | Expected |
|---|---|---|
| TC-B1 | within limits | ok=True |
| TC-B2 | wall+case-latency+pass-rate violated | 3 violations, report renders |

**Total: 72 tests.**
