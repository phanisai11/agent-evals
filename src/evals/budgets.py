"""Run budgets — hard gates on cost/latency.

Production eval gates don't just check quality: a run that takes too long
or exceeds a latency budget fails regardless of scores. `check_budgets`
evaluates a completed run against limits; violations are reported and can
fail the CLI exit code.
"""
from __future__ import annotations

from typing import Optional


def check_budgets(run: dict,
                  max_wall_ms: Optional[float] = None,
                  max_case_latency_ms: Optional[float] = None,
                  max_mean_latency_ms: Optional[float] = None,
                  min_pass_rate: Optional[float] = None) -> dict:
    """Evaluate budget constraints against a run result.

    Returns {"ok": bool, "violations": [{constraint, actual, limit}]}.
    """
    violations = []
    wall = run.get("wall_ms")
    if max_wall_ms is not None and wall is not None and wall > max_wall_ms:
        violations.append({"constraint": "max_wall_ms",
                           "actual": wall, "limit": max_wall_ms})
    lats = [r.get("latency_ms", 0) for r in run.get("results", [])]
    if lats:
        if max_case_latency_ms is not None and \
                max(lats) > max_case_latency_ms:
            violations.append({"constraint": "max_case_latency_ms",
                               "actual": max(lats),
                               "limit": max_case_latency_ms})
        mean_lat = sum(lats) / len(lats)
        if max_mean_latency_ms is not None and \
                mean_lat > max_mean_latency_ms:
            violations.append({"constraint": "max_mean_latency_ms",
                               "actual": round(mean_lat, 2),
                               "limit": max_mean_latency_ms})
    pr = run.get("summary", {}).get("pass_rate")
    if min_pass_rate is not None and pr is not None and pr < min_pass_rate:
        violations.append({"constraint": "min_pass_rate",
                           "actual": pr, "limit": min_pass_rate})
    return {"ok": not violations, "violations": violations}


def budget_report(check: dict) -> str:
    if check["ok"]:
        return "budgets: OK"
    lines = ["budgets: VIOLATED"]
    for v in check["violations"]:
        lines.append(f"  ✗ {v['constraint']}: {v['actual']} "
                     f"(limit {v['limit']})")
    return "\n".join(lines)
