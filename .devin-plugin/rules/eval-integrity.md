# Eval integrity rule

When working with eval datasets, scores, or CI gates in this repo:

1. **Never game metrics** — do not delete failing cases, loosen rubrics,
   or lower `--pass-threshold` to make a run green. Fix the system under
   test or mark intended failures `expect_error`.
2. **Version datasets** — bump `version` when case semantics change;
   baselines are only meaningful against the same dataset version.
3. **Baselines are evidence** — `compare` verdicts of REGRESSION block
   merges; NO_CHANGE/OK may proceed.
4. **Traces over vibes** — when a score looks wrong, pull the JSONL trace
   and inspect `actual` vs `expected` before theorizing.
5. **Rubrics must be checkable** — judge criteria are literal substring
   checks; vague rubrics produce noise, not signal.
6. **Tests stay green** — `pytest tests -q` after any dataset/metric/
   runner change.
