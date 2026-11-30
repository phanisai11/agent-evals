"""Deterministic metrics — pure functions (actual, expected, case) -> float.

Score range is always [0.0, 1.0]. New metrics:
  schema      — JSON-schema-lite: expected = {"required": [...],
                "types": {"field": "str|int|float|bool|list|dict"},
                "values": {"field": allowed}}
  trajectory  — agent tool-call sequence match. expected/actual =
                [{"tool": name, "args": {...}}, ...] or action dicts.
                Score = F1 over aligned tool calls (name+args exact).
  f1          — token-level F1 between actual and expected text
                (SQuAD-style: overlap / (|a|+|e|) harmonic mean).
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Optional

from .cases import EvalCase


def _norm(s: Any) -> str:
    return str(s).strip().lower()


def _tokens(s: Any) -> list[str]:
    return re.findall(r"\w+", _norm(s))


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


_TYPEMAP = {"str": str, "string": str, "int": int, "float": (int, float),
            "bool": bool, "list": list, "dict": dict, "none": type(None)}


def m_schema(actual: Any, expected: Any, case: EvalCase) -> float:
    """expected: {"required": [keys], "types": {k: type}, "values": {k: [allowed]}}"""
    try:
        obj = actual if isinstance(actual, dict) else json.loads(str(actual))
    except (json.JSONDecodeError, TypeError):
        return 0.0
    if not isinstance(obj, dict):
        return 0.0
    spec = expected if isinstance(expected, dict) else {}
    for k in spec.get("required", []):
        if k not in obj:
            return 0.0
    for k, tname in spec.get("types", {}).items():
        if k not in obj:
            continue
        t = _TYPEMAP.get(str(tname).lower())
        if t is None:
            continue
        # bool is subclass of int — check bool explicitly first
        if str(tname).lower() == "bool" and not isinstance(obj[k], bool):
            return 0.0
        if str(tname).lower() in ("int", "float") and isinstance(obj[k], bool):
            return 0.0
        if not isinstance(obj[k], t):
            return 0.0
    for k, allowed in spec.get("values", {}).items():
        if k in obj and obj[k] not in allowed:
            return 0.0
    return 1.0


def _calls(seq: Any) -> list[dict]:
    """Normalize a trajectory to [{"tool":..., "args":{...}}]."""
    out = []
    if not isinstance(seq, list):
        return out
    for item in seq:
        if isinstance(item, dict):
            if "tool" in item:
                out.append({"tool": item.get("tool"),
                            "args": item.get("args", {})})
            elif "action" in item and isinstance(item["action"], dict):
                a = item["action"]
                out.append({"tool": a.get("tool"), "args": a.get("args", {})})
            elif "name" in item:
                out.append({"tool": item.get("name"),
                            "args": item.get("arguments", {})})
        elif isinstance(item, str):
            out.append({"tool": item, "args": {}})
    return out


def _call_key(c: dict) -> str:
    return json.dumps(c, sort_keys=True, default=str)


def m_trajectory(actual: Any, expected: Any, case: EvalCase) -> float:
    """Tool-call sequence F1: multiset overlap of (tool,args) pairs.

    Precision = |actual ∩ expected| / |actual|, Recall = / |expected|.
    Order-insensitive (bags) — use `ordered` tag for sequence sensitivity.
    """
    a, e = _calls(actual), _calls(expected)
    if not a and not e:
        return 1.0
    if not a or not e:
        return 0.0
    from collections import Counter
    ca, ce = Counter(_call_key(c) for c in a), Counter(_call_key(c) for c in e)
    overlap = sum((ca & ce).values())
    if "ordered" in case.tags:
        # LCS-style: only count prefix-aligned matches
        n = min(len(a), len(e))
        match = sum(1 for i in range(n) if _call_key(a[i]) == _call_key(e[i]))
        # still F1 over aligned positions
        p = match / len(a) if a else 0.0
        r = match / len(e) if e else 0.0
    else:
        p = overlap / len(a)
        r = overlap / len(e)
    return 2 * p * r / (p + r) if (p + r) else 0.0


def m_f1(actual: Any, expected: Any, case: EvalCase) -> float:
    """Token-level F1 (SQuAD-style) between actual and expected text."""
    from collections import Counter
    a, e = Counter(_tokens(actual)), Counter(_tokens(expected))
    if not a and not e:
        return 1.0
    common = a & e
    num_same = sum(common.values())
    if num_same == 0:
        return 0.0
    precision = num_same / sum(a.values())
    recall = num_same / sum(e.values())
    return 2 * precision * recall / (precision + recall)


METRICS: dict[str, Callable[[Any, Any, EvalCase], float]] = {
    "exact": m_exact, "contains": m_contains, "regex": m_regex,
    "json": m_json, "numeric": m_numeric, "set": m_set,
    "schema": m_schema, "trajectory": m_trajectory, "f1": m_f1,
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


def aggregate(results: list[dict]) -> dict:
    """results: [{case_id, score, passed, latency_ms, ...}]"""
    n = len(results)
    if not n:
        return {"n": 0, "mean_score": 0.0, "pass_rate": 0.0,
                "by_tag": {}, "by_split": {}}
    mean = sum(r["score"] for r in results) / n
    passed = sum(1 for r in results if r["passed"])
    tags: dict[str, list[float]] = {}
    splits: dict[str, list[float]] = {}
    for r in results:
        for t in r.get("tags", []):
            tags.setdefault(t, []).append(r["score"])
        sp = r.get("split", "dev")
        splits.setdefault(sp, []).append(r["score"])
    return {
        "n": n,
        "mean_score": round(mean, 4),
        "pass_rate": round(passed / n, 4),
        "by_tag": {t: round(sum(v) / len(v), 4)
                   for t, v in sorted(tags.items())},
        "by_split": {s: round(sum(v) / len(v), 4)
                     for s, v in sorted(splits.items())},
    }
