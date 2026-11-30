"""agent-evals: evaluation harness for agent/LLM systems.

Layers:
  cases        — dataset schema, splits, JSONL, stats (cases.py)
  metrics      — 9 deterministic scorers (metrics.py)
  judge        — pointwise/pairwise-debiased/ensemble judges (judge.py)
  stats        — Wilson/bootstrap CIs, McNemar (stats.py)
  tracing      — span recorder → JSONL (tracing.py)
  runner       — parallel workers, timeouts, cache (runner.py)
  report       — text + baseline diff (report.py)
  online       — production trace scoring + drift alerts (online.py)
  drift        — PSI + KS distribution tests (drift.py)
  annotations  — human labels, kappa, calibration (annotations.py)
  experiments  — named run groups, version A/B (experiments.py)
  prompts      — prompt registry + compare_versions (prompts.py)
  mining       — failures → dataset candidates (mining.py)
  history      — run log + trend (history.py)
  html_report  — self-contained HTML (html_report.py)
  cli          — run|compare|stats|history|online|calibrate|mine|exp
"""
