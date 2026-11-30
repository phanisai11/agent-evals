"""LLM-as-judge seam.

A judge is `judge(rubric, input, actual, expected) -> dict` returning at
least {"score": 0..1, "reason": str}. Production wraps a chat model with a
grading prompt; tests/demos use deterministic stubs.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Optional

JudgeFn = Callable[[str, Any, Any, Any], dict]


def rubric_judge(template: str, call: Callable[[str], dict]) -> JudgeFn:
    """Adapt an LLM chat call into a rubric judge.

    `call(prompt) -> dict` is injected (e.g. wraps bedrock/anthropic/openai
    returning {"score": float, "reason": str} parsed from JSON output).
    Template may reference {rubric}, {input}, {actual}, {expected}.
    """
    def judge(rubric: str, inp: Any, actual: Any, expected: Any) -> dict:
        prompt = template.format(rubric=rubric, input=inp,
                                 actual=actual, expected=expected)
        out = call(prompt)
        score = out.get("score")
        try:
            score = float(score)
        except (TypeError, ValueError):
            score = 0.0
        return {"score": max(0.0, min(1.0, score)),
                "reason": str(out.get("reason", ""))[:500],
                "judge": "llm"}
    return judge


def keyword_judge(rubric: str, inp: Any, actual: Any, expected: Any) -> dict:
    """Deterministic stand-in judge for offline runs.

    Parses rubric lines like `- must mention: <term>` / `- must not: <term>`
    and scores = satisfied / total criteria.
    """
    text = str(actual).lower()
    must = re.findall(r"must mention:\s*([^\n]+)", rubric.lower())
    must_not = re.findall(r"must not:\s*([^\n]+)", rubric.lower())
    checks = []
    for term in must:
        checks.append(term.strip() in text)
    for term in must_not:
        checks.append(term.strip() not in text)
    if not checks:
        return {"score": 0.0, "reason": "rubric had no checkable criteria",
                "judge": "keyword"}
    score = sum(checks) / len(checks)
    return {"score": score,
            "reason": f"{sum(checks)}/{len(checks)} criteria satisfied",
            "judge": "keyword"}
