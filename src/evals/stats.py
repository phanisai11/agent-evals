"""Statistical rigor for eval comparisons.

- wilson_interval: confidence interval for a pass rate (binomial)
- bootstrap_mean_ci: percentile bootstrap CI for mean score
- mcnemar: paired significance test on per-case pass/fail flips
- compare_stats: full comparison of two runs on shared case IDs
"""
from __future__ import annotations

import math
import random
from typing import Optional


def wilson_interval(passes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion."""
    if n == 0:
        return (0.0, 0.0)
    p = passes / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def bootstrap_mean_ci(scores: list[float], iters: int = 2000,
                      seed: int = 42) -> tuple[float, float]:
    """Percentile bootstrap CI for the mean of scores."""
    if not scores:
        return (0.0, 0.0)
    rng = random.Random(seed)
    n = len(scores)
    means = sorted(
        sum(rng.choice(scores) for _ in range(n)) / n
        for _ in range(iters))
    return (means[int(0.025 * iters)], means[int(0.975 * iters)])


def mcnemar(b: int, c: int) -> dict:
    """McNemar test on paired binary outcomes.

    b = cases that passed in baseline but fail now (regressions)
    c = cases that failed in baseline but pass now (improvements)
    Returns chi-square approx with continuity correction + p-value.
    """
    n = b + c
    if n == 0:
        return {"b": b, "c": c, "chi2": 0.0, "p_value": 1.0,
                "significant": False}
    chi2 = (abs(b - c) - 1) ** 2 / n if n > 0 else 0.0
    chi2 = max(0.0, chi2)
    # p-value for chi2 with 1 dof: p = erfc(sqrt(chi2/2))
    p = math.erfc(math.sqrt(chi2 / 2))
    return {"b": b, "c": c, "chi2": round(chi2, 4),
            "p_value": round(p, 6), "significant": p < 0.05}


def run_stats(run: dict) -> dict:
    """Attach CIs to a run result dict."""
    results = run.get("results", [])
    n = len(results)
    passes = sum(1 for r in results if r["passed"])
    scores = [r["score"] for r in results]
    lo, hi = wilson_interval(passes, n)
    mlo, mhi = bootstrap_mean_ci(scores)
    return {
        "n": n, "passes": passes,
        "pass_rate": round(passes / n, 4) if n else 0.0,
        "pass_rate_ci95": [round(lo, 4), round(hi, 4)],
        "mean_score": round(sum(scores) / n, 4) if n else 0.0,
        "mean_score_ci95": [round(mlo, 4), round(mhi, 4)],
    }


def compare_stats(baseline: dict, current: dict) -> dict:
    """Paired comparison over shared case IDs with significance."""
    old = {r["case_id"]: r for r in baseline.get("results", [])}
    new = {r["case_id"]: r for r in current.get("results", [])}
    shared = sorted(set(old) & set(new))
    b = sum(1 for cid in shared
            if old[cid]["passed"] and not new[cid]["passed"])
    c = sum(1 for cid in shared
            if not old[cid]["passed"] and new[cid]["passed"])
    return {
        "shared_cases": len(shared),
        "regressions": b, "improvements": c,
        "mcnemar": mcnemar(b, c),
        "baseline": run_stats({"results": [old[cid] for cid in shared]}),
        "current": run_stats({"results": [new[cid] for cid in shared]}),
    }
