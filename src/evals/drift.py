"""Distribution drift detection — PSI and two-sample KS.

Production eval platforms flag when live traffic stops resembling the
calibration set (AWS calibrated-agent-evaluation "notice when traffic
changes", Arize eval drift). Pure-python implementations:

- psi(): Population Stability Index over equal-width bins (numeric) or
  categories. Rule of thumb: <0.1 no shift, 0.1–0.25 moderate, >0.25 shift.
- ks_2samp(): two-sample Kolmogorov–Smirnov statistic + asymptotic p.
- detect_drift(): combined verdict on baseline vs current samples.
"""
from __future__ import annotations

import math
from typing import Sequence


def _bins(values: Sequence[float], k: int = 10) -> list[float]:
    lo, hi = min(values), max(values)
    if hi == lo:
        return [lo, hi + 1e-9]
    width = (hi - lo) / k
    return [lo + i * width for i in range(k + 1)]


def _assign(v: float, edges: list[float]) -> int:
    for i in range(len(edges) - 1):
        if edges[i] <= v < edges[i + 1]:
            return i
    return len(edges) - 2


def psi(expected: Sequence[float], actual: Sequence[float],
        k: int = 10, categorical: bool = False) -> float:
    """Population Stability Index. categorical=True treats values as labels."""
    if not expected or not actual:
        return 0.0
    if categorical:
        cats = sorted(set(expected) | set(actual), key=str)
        ec = {c: 0.0 for c in cats}
        ac = {c: 0.0 for c in cats}
        for v in expected:
            ec[v] = ec.get(v, 0.0) + 1
        for v in actual:
            ac[v] = ac.get(v, 0.0) + 1
        # add-half smoothing — robust for sparse categories
        ne, na = len(expected) + len(cats) / 2, len(actual) + len(cats) / 2
        total = 0.0
        for c in cats:
            pe = (ec.get(c, 0.0) + 0.5) / ne
            pa = (ac.get(c, 0.0) + 0.5) / na
            total += (pa - pe) * math.log(pa / pe)
        return total
    edges = _bins(list(expected) + list(actual), k)
    ne, na = len(expected), len(actual)
    nb = len(edges) - 1
    ec = [0.0] * nb
    ac = [0.0] * nb
    for v in expected:
        ec[_assign(float(v), edges)] += 1
    for v in actual:
        ac[_assign(float(v), edges)] += 1
    # add-half smoothing per bin
    den_e, den_a = ne + nb / 2, na + nb / 2
    total = 0.0
    for i in range(nb):
        pe = (ec[i] + 0.5) / den_e
        pa = (ac[i] + 0.5) / den_a
        total += (pa - pe) * math.log(pa / pe)
    return total


def ks_2samp(a: Sequence[float], b: Sequence[float]) -> dict:
    """Two-sample KS: statistic D + asymptotic p-value."""
    if not a or not b:
        return {"d": 0.0, "p": 1.0}
    xs = sorted(set(a) | set(b))
    n1, n2 = len(a), len(b)
    d = 0.0
    for x in xs:
        c1 = sum(1 for v in a if v <= x) / n1
        c2 = sum(1 for v in b if v <= x) / n2
        d = max(d, abs(c1 - c2))
    # asymptotic p (Kolmogorov distribution approx)
    lam = (math.sqrt(n1 * n2 / (n1 + n2))) * d
    p = 2 * sum((-1) ** (j - 1) * math.exp(-2 * j * j * lam * lam)
                for j in range(1, 100))
    p = max(0.0, min(1.0, p))
    return {"d": round(d, 4), "p": round(p, 6)}


def detect_drift(baseline: Sequence[float], current: Sequence[float],
                 min_n: int = 10, psi_threshold: float = 0.25,
                 ks_alpha: float = 0.05) -> dict:
    """Combined drift verdict on numeric samples (e.g., scores, latencies)."""
    if len(baseline) < min_n or len(current) < min_n:
        return {"drift": False, "reason": "insufficient samples "
                f"(need ≥{min_n}: baseline={len(baseline)}, "
                f"current={len(current)})"}
    p = psi(list(baseline), list(current))
    ks = ks_2samp(list(baseline), list(current))
    drift = p > psi_threshold or ks["p"] < ks_alpha
    return {
        "drift": drift, "psi": round(p, 4),
        "psi_threshold": psi_threshold, "ks": ks,
        "reason": ("distribution shifted" if drift
                   else "within normal variation"),
    }
