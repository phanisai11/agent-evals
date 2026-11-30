"""Demo systems under test + builtin datasets for offline runs.

`triage_solve` mimics the bug-triage-engine classification contract;
`math_solve` is a tiny arithmetic evaluator. Both are deterministic so the
whole eval pipeline runs without network/LLM.
"""
from __future__ import annotations

import ast
import operator
import re

from .cases import Dataset, EvalCase

# -- system under test: log triage classifier --------------------------------

_PATTERNS = [
    ("out_of_memory", r"out of memory|oomkilled|memoryerror", "P1"),
    ("database_connectivity", r"connection refused|timeout.*db|deadlock",
     "P1"),
    ("crash", r"panic:|segmentation fault|core dumped", "P1"),
    ("http_5xx", r"\b5\d\d\b|internal server error|bad gateway", "P2"),
    ("auth_failure", r"401 unauthorized|invalid token|forbidden", "P2"),
    ("timeout", r"\btimeouterror\b|deadline exceeded", "P3"),
    ("warning", r"\bwarn(ing)?\b", "P4"),
]


def triage_solve(log_text: str, case=None) -> dict:
    findings = []
    for name, pat, sev in _PATTERNS:
        if re.search(pat, log_text, re.I):
            findings.append({"signature": name, "severity": sev})
    top = findings[0] if findings else {"signature": "none",
                                         "severity": "P4"}
    return {"top_signature": top["signature"], "severity": top["severity"],
            "finding_count": len(findings)}


# -- system under test: arithmetic evaluator -----------------------------------

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}


def math_solve(expr: str, case=None) -> float:
    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value,
                                                        (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        raise ValueError("unsupported expression")
    return ev(ast.parse(expr, mode="eval"))


# -- builtin datasets ------------------------------------------------------------

def triage_dataset() -> Dataset:
    cases = [
        {"id": "tri-oom", "input": "kernel: oom-killer invoked, "
         "MemoryError in worker", "expected": {"top_signature": "out_of_memory"},
         "metric": "json", "tags": ["regression"]},
        {"id": "tri-deadlock", "input": "db: deadlock detected, "
         "connection refused retrying", "expected": {"top_signature": "database_connectivity"},
         "metric": "json", "tags": ["regression"]},
        {"id": "tri-panic", "input": "panic: runtime error: index out of "
         "range [goroutine 12]", "expected": {"top_signature": "crash"},
         "metric": "json", "tags": ["edge"]},
        {"id": "tri-503", "input": "POST /api 503 upstream timeout",
         "expected": {"top_signature": "http_5xx"}, "metric": "json", "tags": ["edge"]},
        {"id": "tri-clean", "input": "INFO all systems nominal, "
         "health check passed", "expected": {"top_signature": "none"}, "metric": "json",
         "tags": ["clean"]},
        {"id": "tri-sev", "input": "Error: connection refused to db:5432",
         "expected": {"severity": "P1"}, "metric": "json",
         "tags": ["severity"]},
    ]
    return Dataset(name="triage-demo", version=1,
                   cases=[EvalCase.from_dict(c) for c in cases])


def math_dataset() -> Dataset:
    return Dataset(name="math-demo", version=1, cases=[
        EvalCase.from_dict({"id": "m-add", "input": "2+3*4",
                            "expected": 14, "metric": "numeric"}),
        EvalCase.from_dict({"id": "m-pow", "input": "2**8",
                            "expected": 256, "metric": "numeric"}),
        EvalCase.from_dict({"id": "m-neg", "input": "-(3+4)",
                            "expected": -7, "metric": "numeric"}),
        EvalCase.from_dict({"id": "m-bad", "input": "import os",
                            "expected": None, "expect_error": True,
                            "tags": ["edge"]}),
        EvalCase.from_dict({"id": "m-div", "input": "10/4",
                            "expected": 2.5, "metric": "numeric"}),
    ])


def judge_demo_dataset() -> Dataset:
    return Dataset(name="judge-demo", version=1, cases=[
        EvalCase.from_dict({
            "id": "j-summ", "input": "Summarize the incident in one line",
            "expected": "ignored", "metric": "judge",
            "rubric": "- must mention: sev-1\n- must not: speculation",
            "tags": ["llm-judge"]}),
        EvalCase.from_dict({
            "id": "j-fix", "input": "Explain the fix",
            "expected": "ignored", "metric": "judge",
            "rubric": "- must mention: root cause\n- must not: blame",
            "tags": ["llm-judge"]}),
    ])


# -- system under test: agent trajectory emitter -------------------------------

_PLANS = {
    "triage": [{"tool": "read_file", "args": {"path": "incident.txt"}},
               {"tool": "text_stats", "args": {"text": "..."}},
               {"tool": "calculator", "args": {"expr": "1+1"}}],
    "research": [{"tool": "read_file", "args": {"path": "notes.txt"}},
                 {"tool": "get_time", "args": {}}],
}


def agent_solve(task: str, case=None) -> dict:
    """Deterministic 'agent': returns a run record with a tool trajectory
    and a final structured answer."""
    plan = _PLANS.get(task, _PLANS["research"])
    return {"task": task, "trajectory": plan,
            "answer": {"status": "done", "steps": len(plan)}}


def trajectory_dataset() -> Dataset:
    """Cases use input={"task": ..., "projection": "a.b"} — projection
    selects which field of the agent record the metric scores."""
    return Dataset(name="trajectory-demo", version=1, cases=[
        EvalCase.from_dict({
            "id": "tr-ok", "input": {"task": "triage"},
            "expected": _PLANS["triage"], "metric": "trajectory",
            "tags": ["regression", "ordered"]}),
        EvalCase.from_dict({
            "id": "tr-extra", "input": {"task": "triage"},
            "expected": [{"tool": "read_file",
                          "args": {"path": "incident.txt"}},
                         {"tool": "text_stats", "args": {"text": "..."}},
                         {"tool": "calculator", "args": {"expr": "1+1"}},
                         {"tool": "get_time", "args": {}}],
            "metric": "trajectory", "tags": ["edge"],
            "pass_threshold": 0.8}),
        EvalCase.from_dict({
            "id": "tr-schema", "input": {"task": "research",
                                         "projection": "answer"},
            "expected": {"required": ["status", "steps"],
                         "types": {"status": "str", "steps": "int"},
                         "values": {"status": ["done"]}},
            "metric": "schema", "tags": ["schema"]}),
        EvalCase.from_dict({
            "id": "tr-f1", "input": {"task": "research",
                                     "projection": "answer.status"},
            "expected": "done", "metric": "f1", "tags": ["text"]}),
    ])


def projection_solve(inp: Any, case=None):
    """Solves an agent task and projects a dotted field for scoring.

    input = {"task": "triage|research", "projection": "answer.status"?}
    No projection + trajectory metric → returns the trajectory list.
    """
    task = inp.get("task", "research") if isinstance(inp, dict) else inp
    out = agent_solve(task, case)
    proj = inp.get("projection") if isinstance(inp, dict) else None
    if proj:
        cur = out
        for part in proj.split("."):
            cur = cur.get(part) if isinstance(cur, dict) else None
        return cur
    return out["trajectory"] if case and case.metric == "trajectory" \
        else out


# -- system under test: multi-turn session agent -------------------------------

def session_solve(inp: Any, case=None):
    """Stateful-ish demo agent: echoes turn index + history length so
    session evals can verify context carried across turns."""
    if isinstance(inp, dict):
        t = inp.get("_turn", 0)
        hist = inp.get("_history", [])
        user = inp.get("text", inp.get("task", ""))
        return {"reply": f"turn{t}: saw {len(hist)} prior turns, "
                         f"user said '{user}'"}
    return {"reply": "no input"}


def session_dataset() -> Dataset:
    return Dataset(name="session-demo", version=1, cases=[
        EvalCase.from_dict({
            "id": "ses-ok", "metric": "session",
            "input": {"turns": [{"text": "what is sev-1?"},
                                {"text": "and the fix?"},
                                {"text": "thanks"}]},
            "expected": {"turns": [
                {"metric": "contains", "expected": "turn0"},
                {"metric": "contains", "expected": "turn1"},
                {"metric": "contains", "expected": "2 prior"},
            ]},
            "tags": ["regression", "multiturn"]}),
        EvalCase.from_dict({
            "id": "ses-partial", "metric": "session",
            "input": {"turns": [{"text": "a"}, {"text": "b"}]},
            "expected": {"turns": [
                {"metric": "contains", "expected": "turn0"},
                {"metric": "contains", "expected": "WRONG"},
            ]},
            "tags": ["edge", "multiturn"], "pass_threshold": 0.4}),
    ])
