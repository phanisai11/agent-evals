"""Deterministic metrics — pure functions (actual, expected, case) -> float.

Score range is always [0.0, 1.0]. Composite via `all_pass` option.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Optional

from .cases import EvalCase


def _norm(s: Any) -> str:
    return str(s).strip().lower()


def m_exact(actual: Any, expected: Any, case: EvalCase) -> float:
    return 1.0 if _norm(actual) == _norm(expected) else 0.0


def m_contains(actual: Any, expected: Any, case: EvalCase) -> float:
    return 1.0 if _norm(expected) in _norm(actual) else 0.0


def m_regex(actual: Any, expected: Any, case: EvalCase) -> float:
    try:
        return 1.0 if re.search(str(expected), str(actual)) else 0.0
    except re.error:
        return 0.0


def m_json(actual: Any, expected: Any, case: EvalCase) -> float:
    """expected may be a dict of required key->value pairs (subset match)."""
    try:
        obj = actual if isinstance(actual, dict) else json.loads(str(actual))
    except (json.JSONDecodeError, TypeError):
        return 0.0
    if not isinstance(expected, dict):
        return 1.0 if obj == expected else 0.0
    for k, v in expected.items():
        if k not in obj:
            return 0.0
        if isinstance(v, dict) and isinstance(obj[k], dict):
            if any(obj[k].get(kk) != vv for kk, vv in v.items()):
                return 0.0
        elif obj[k] != v:
            return 0.0
    return 1.0


def m_numeric(actual: Any, expected: Any, case: EvalCase) -> float:
    try:
        a, e = float(actual), float(expected)
    except (TypeError, ValueError):
        return 0.0
    tol = abs(e) * 0.01 + 1e-9  # 1% relative tolerance
    return 1.0 if abs(a - e) <= tol else 0.0


def m_set(actual: Any, expected: Any, case: EvalCase) -> float:
    """Jaccard similarity over sets/lists; expected/actual iterable."""
    try:
        a, e = set(actual), set(expected)
    except TypeError:
        return 0.0
    if not a and not e:
        return 1.0
    return len(a & e) / len(a | e) if (a | e) else 0.0


METRICS: dict[str, Callable[[Any, Any, EvalCase], float]] = {
    "exact": m_exact, "contains": m_contains, "regex": m_regex,
    "json": m_json, "numeric": m_numeric, "set": m_set,
}


def score_case(case: EvalCase, actual: Any) -> float:
    if case.metric == "judge":
        raise ValueError("judge cases need JudgeRunner — handled in runner")
    if case.metric == "custom":
        fn = case.input.get("_scorer") if isinstance(case.input, dict) else None
        if fn is None:
            return 0.0
        return float(fn(actual, case.expected))
    return METRICS.get(case.metric, m_exact)(actual, case.expected, case)


def aggregate(results: list[dict], all_pass: bool = True) -> dict:
    """results: [{case_id, score, passed, latency_ms, ...}]"""
    n = len(results)
    if not n:
        return {"n": 0, "mean_score": 0.0, "pass_rate": 0.0,
                "by_tag": {}}
    mean = sum(r["score"] for r in results) / n
    passed = sum(1 for r in results if r["passed"])
    tags: dict[str, list[float]] = {}
    for r in results:
        for t in r.get("tags", []):
            tags.setdefault(t, []).append(r["score"])
    return {
        "n": n,
        "mean_score": round(mean, 4),
        "pass_rate": round(passed / n, 4),
        "by_tag": {t: round(sum(v) / len(v), 4) for t, v in sorted(tags.items())},
    }
