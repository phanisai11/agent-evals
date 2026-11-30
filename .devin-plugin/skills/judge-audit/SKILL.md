---
name: judge-audit
description: Audit eval judge quality and metric coverage — verifies rubrics are checkable, metrics match output shapes, and scoring isn't gamed. Use when reviewing eval datasets, judge rubrics, or score anomalies.
argument-hint: "[dataset-path]"
allowed-tools:
  - read
  - grep
  - exec
triggers:
  - "judge"
  - "rubric"
  - "score anomaly"
---

# Judge Audit

## Checklist

### Rubric quality (judge cases)
- [ ] Every criterion is a literal substring check (`must mention:` /
      `must not:`) — no vague instructions keyword_judge can't verify.
- [ ] At least one `must not` criterion per rubric (guardrail).
- [ ] Rubric terms actually appear/disappear in plausible answers — test
      with `keyword_judge` directly.
- [ ] Score distribution isn't degenerate (all 0s or all 1s across the
      dataset signals a broken rubric or canned solve).

### Metric fit
- [ ] `json` expectations are subset specs, not full-object equality
      (unless that's intended).
- [ ] `numeric` cases rely on the 1% tolerance — flag borderline values.
- [ ] `set` cases have non-trivial overlap (all-identical sets = useless).
- [ ] `expect_error` cases genuinely exercise failure paths.

### Coverage
- [ ] `regression`-tagged cases cover every critical behavior.
- [ ] Edge cases exist for each metric type used.
- [ ] Dataset `version` bumped on semantic changes.

### Integrity
- [ ] No case was deleted/lowered to make a run pass — check git history
      if scores mysteriously improved.
- [ ] `pass_threshold` hasn't been silently lowered in CI/scripts.

## Procedure

1. Run the dataset: `PYTHONPATH=src python -m evals run <ds> --json`.
2. Inspect per-case `score`, `judge_reason`, `error`.
3. For anomalies, trace with `--trace` and inspect actual outputs.
4. Report `[blocker|major|minor] case-id — issue + fix`.
