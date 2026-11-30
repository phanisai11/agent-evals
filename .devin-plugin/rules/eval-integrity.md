# Eval integrity rule

When working with eval datasets, scores, or CI gates in this repo:

1. **Never game metrics** — do not delete failing cases, loosen rubrics,
   or lower `--pass-threshold` to make a run green. Fix the system under
   test or mark intended failures `expect_error`.
2. **Respect statistics** — a REGRESSION verdict with `mcnemar
   significant=false` still blocks; note the confidence, don't override.
   Wide CIs mean the dataset is too small — add cases, don't ignore.
3. **Version datasets** — bump `version` on semantic changes; baselines
   are only meaningful against the same version.
4. **Traces over vibes** — pull the JSONL trace and inspect `actual` vs
   `expected` before theorizing about a score.
5. **Trajectory coverage** — agent systems need tool-call cases
   (wrong tool, missing step, extra call), not just output checks.
6. **Tests stay green** — `pytest tests -q` (48 tests) after any
   dataset/metric/runner change.
