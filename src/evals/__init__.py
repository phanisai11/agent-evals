"""agent-evals: evaluation harness for agent/LLM systems.

Layers:
  cases     — dataset schema, loading, validation (cases.py)
  metrics   — deterministic scorers + composite (metrics.py)
  judge     — LLM-as-judge seam with rubric (judge.py)
  tracing   — span recorder → JSONL (tracing.py)
  runner    — execute cases against a system under test (runner.py)
  report    — aggregate + render + baseline regression diff (report.py)
  cli       — `python -m evals run|compare|list` (cli.py)
"""
