---
name: judge-audit
description: Audit eval judge quality, metric fit, and statistical validity — rubrics, trajectory/schema coverage, CI widths, and McNemar significance. Use when reviewing eval datasets, judge rubrics, score anomalies, or regression verdicts.
argument-hint: "[dataset-path]"
allowed-tools:
  - read
  - grep
  - exec
triggers:
  - "judge"
  - "rubric"
  - "score anomaly"
  - "regression verdict"
---

# Judge Audit

## Checklist

### Rubric quality (judge cases)
- [ ] Criteria are literal substring checks — no vague instructions.
- [ ] ≥1 `must not` criterion per rubric.
- [ ] Rubric terms verified against plausible answers via keyword_judge.
- [ ] Score distribution not degenerate (all-0/all-1 = broken rubric or
      canned solve).

### Metric fit
- [ ] `trajectory` cases cover wrong-tool, missing-step, and extra-call
      variants — happy-path-only trajectories don't test discrimination.
- [ ] `ordered` tag only where sequence genuinely matters.
- [ ] `schema` specs minimal — over-constrained schemas fail on harmless
      extra fields.
- [ ] `numeric` borderline values checked against 1% tolerance.
- [ ] `expect_error` cases exercise real failure paths.

### Statistical validity
- [ ] Run `--stats`: if `pass_rate_ci95` width > ~0.3, the dataset is too
      small to prove small deltas — add cases or accept noise.
- [ ] `compare` McNemar `significant` flag: `not significant` + REGRESSION
      verdict = investigate before shipping; may be noise on small n.
- [ ] Baseline and current ran the same dataset `version`.

### Coverage & integrity
- [ ] `regression`-tagged cases cover every critical behavior; `test`
      split holds the gate set.
- [ ] No case deleted/loosened to flip a verdict — check git history.
- [ ] `pass_threshold` not silently lowered in scripts/CI.

## Procedure

1. `PYTHONPATH=src python -m evals run <ds> --stats --json`.
2. Check CIs, per-case scores, judge_reason, error fields.
3. `--trace` for anomalies; inspect actual vs expected.
4. Report `[blocker|major|minor] case-id — issue + fix`.
