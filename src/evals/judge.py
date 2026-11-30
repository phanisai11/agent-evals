"""LLM-as-judge seam — pointwise, pairwise (debias), and ensemble.

A pointwise judge is `judge(rubric, input, actual, expected) -> dict`
returning at least {"score": 0..1, "reason": str}.

A pairwise judge is `judge_pair(rubric, input, a, b) -> dict` returning
{"winner": "a"|"b"|"tie", "reason": str}. `pairwise_judge` runs the
comparison twice with A/B swapped and only trusts consistent verdicts —
this cancels position bias.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Optional

JudgeFn = Callable[[str, Any, Any, Any], dict]
PairFn = Callable[[str, Any, Any, Any], dict]


def rubric_judge(template: str, call: Callable[[str], dict]) -> JudgeFn:
    """Adapt an LLM chat call into a rubric judge.

    `call(prompt) -> dict` injected (bedrock/anthropic/openai wrapper
    returning parsed {"score": float, "reason": str}).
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


def ensemble_judge(judges: list[JudgeFn]) -> JudgeFn:
    """Run multiple judges; score = mean, reason = joined."""
    def judge(rubric, inp, actual, expected):
        outs = [j(rubric, inp, actual, expected) for j in judges]
        score = sum(o.get("score", 0.0) for o in outs) / len(outs)
        return {"score": round(score, 4),
                "reason": " | ".join(str(o.get("reason", ""))[:120]
                                    for o in outs),
                "judge": "ensemble", "votes": outs}
    return judge


def pairwise_template_judge(template: str,
                            call: Callable[[str], dict]) -> PairFn:
    """Adapt an LLM call into a pairwise judge. Template refs
    {rubric} {input} {a} {b}; call returns {"winner": "a"|"b"|"tie"}."""
    def judge(rubric, inp, a, b):
        prompt = template.format(rubric=rubric, input=inp, a=a, b=b)
        out = call(prompt)
        w = str(out.get("winner", "tie")).lower()
        if w not in ("a", "b", "tie"):
            w = "tie"
        return {"winner": w, "reason": str(out.get("reason", ""))[:500],
                "judge": "llm-pairwise"}
    return judge


def pairwise_judge(pair_fn: PairFn) -> PairFn:
    """Debiased pairwise judge: runs A/B then B/A; consistent verdict wins,
    inconsistent → tie. Cancels position bias."""
    def judge(rubric, inp, a, b):
        r1 = pair_fn(rubric, inp, a, b)      # a first
        r2 = pair_fn(rubric, inp, b, a)      # b first (swap)
        w1, w2 = r1.get("winner"), r2.get("winner")
        # normalize r2 back to a/b frame: r2 winner "a" means b won
        w2_norm = {"a": "b", "b": "a", "tie": "tie"}.get(w2, "tie")
        if w1 == w2_norm and w1 != "tie":
            return {"winner": w1,
                    "reason": f"consistent ({r1.get('reason','')[:80]})",
                    "judge": "pairwise-debiased"}
        return {"winner": "tie",
                "reason": f"inconsistent: {w1} vs {w2_norm}",
                "judge": "pairwise-debiased"}
    return judge


def keyword_pairwise(rubric: str, inp: Any, a: Any, b: Any) -> dict:
    """Deterministic pairwise: scores both with keyword_judge, higher wins."""
    sa = keyword_judge(rubric, inp, a, None)["score"]
    sb = keyword_judge(rubric, inp, b, None)["score"]
    if abs(sa - sb) < 1e-9:
        return {"winner": "tie", "reason": f"equal scores {sa}",
                "judge": "keyword-pairwise"}
    return {"winner": "a" if sa > sb else "b",
            "reason": f"scores a={sa} b={sb}", "judge": "keyword-pairwise"}
