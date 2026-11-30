import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from evals.cases import Dataset, EvalCase, validate_dataset
from evals.demo_systems import (judge_demo_dataset, math_dataset,
                                math_solve, triage_dataset, triage_solve)
from evals.judge import keyword_judge, rubric_judge
from evals.metrics import aggregate, score_case
from evals.report import compare, compare_report, load_baseline, report, \
    save_baseline
from evals.runner import EvalRunner
from evals.tracing import Tracer

ROOT = Path(__file__).parent.parent


def case(**kw):
    d = {"id": kw.pop("id", "c1"), "input": kw.pop("input", "x"),
         "expected": kw.pop("expected", "x")}
    d.update(kw)
    return EvalCase.from_dict(d)


def ds(cases):
    return Dataset(name="t", version=1,
                   cases=[c if isinstance(c, EvalCase) else case(**c)
                          for c in cases])


# -- dataset validation ---------------------------------------------------------
def test_validate_ok():
    assert validate_dataset(triage_dataset()) == []


def test_validate_duplicate_ids():
    d = ds([{"id": "a"}, {"id": "a"}])
    assert any("duplicate" in p for p in validate_dataset(d))


def test_validate_bad_metric():
    d = ds([{"id": "a", "metric": "vibes"}])
    assert any("unknown metric" in p for p in validate_dataset(d))


def test_validate_judge_requires_rubric():
    d = ds([{"id": "a", "metric": "judge"}])
    assert any("rubric" in p for p in validate_dataset(d))


def test_validate_empty():
    assert validate_dataset(Dataset("e", 1, []))


# -- metrics ----------------------------------------------------------------------
def test_exact():
    c = case(expected="YES")
    assert score_case(c, "yes") == 1.0
    assert score_case(c, "no") == 0.0


def test_contains():
    c = case(metric="contains", expected="sev-1")
    assert score_case(c, "this is a SEV-1 outage") == 1.0
    assert score_case(c, "minor issue") == 0.0


def test_regex():
    c = case(metric="regex", expected=r"\bP[1-4]\b")
    assert score_case(c, "severity P2 assigned") == 1.0
    assert score_case(c, "no severity") == 0.0


def test_json_subset():
    c = case(metric="json", expected={"severity": "P1"})
    assert score_case(c, '{"severity": "P1", "x": 1}') == 1.0
    assert score_case(c, '{"severity": "P2"}') == 0.0
    assert score_case(c, "not json") == 0.0


def test_numeric_tolerance():
    c = case(metric="numeric", expected=100)
    assert score_case(c, 100.5) == 1.0   # within 1%
    assert score_case(c, 110) == 0.0


def test_set_jaccard():
    c = case(metric="set", expected=["a", "b", "c"])
    assert score_case(c, ["a", "b", "c"]) == 1.0
    assert score_case(c, ["a"]) == pytest.approx(1 / 3)
    assert score_case(c, []) == 0.0


def test_aggregate():
    results = [{"score": 1.0, "passed": True, "tags": ["x"]},
               {"score": 0.0, "passed": False, "tags": ["x", "y"]},
               {"score": 0.5, "passed": True, "tags": ["y"]}]
    agg = aggregate(results)
    assert agg["n"] == 3 and agg["pass_rate"] == 0.6667  # rounded to 4dp
    assert agg["mean_score"] == 0.5
    assert agg["by_tag"]["x"] == 0.5 and agg["by_tag"]["y"] == 0.25


# -- judge ------------------------------------------------------------------------
def test_keyword_judge():
    rubric = "- must mention: sev-1\n- must not: guess"
    good = keyword_judge(rubric, "i", "SEV-1 confirmed outage", None)
    bad = keyword_judge(rubric, "i", "just a guess", None)
    assert good["score"] == 1.0 and bad["score"] == 0.0


def test_rubric_judge_adapter():
    calls = []

    def fake_call(prompt):
        calls.append(prompt)
        return {"score": 0.8, "reason": "mostly correct"}

    j = rubric_judge("Grade: {rubric} out={actual}", fake_call)
    out = j("be strict", "in", "actual", "exp")
    assert out["score"] == 0.8 and "be strict" in calls[0]


# -- runner -------------------------------------------------------------------------
def test_run_exact_pass():
    r = EvalRunner(lambda i, c: "yes")
    res = r.run(ds([{"id": "a", "input": "q", "expected": "YES"}]))
    assert res["status"] == "completed"
    assert res["results"][0]["passed"] is True
    assert res["summary"]["pass_rate"] == 1.0


def test_run_solve_error_captured():
    def boom(i, c):
        raise RuntimeError("kaboom")
    r = EvalRunner(boom)
    res = r.run(ds([{"id": "a", "input": "q", "expected": "x"}]))
    row = res["results"][0]
    assert row["passed"] is False and "kaboom" in row["error"]


def test_run_timeout():
    import time
    def slow(i, c):
        time.sleep(0.2)
        return "x"
    r = EvalRunner(slow)
    res = r.run(ds([{"id": "a", "input": "q", "expected": "x",
                     "timeout_s": 0.05}]))
    assert "timeout" in res["results"][0]["error"]


def test_expect_error_passes_on_failure():
    r = EvalRunner(lambda i, c: 1 / 0)
    res = r.run(ds([{"id": "a", "input": "q", "expect_error": True}]))
    assert res["results"][0]["passed"] is True


def test_expect_error_fails_on_success():
    r = EvalRunner(lambda i, c: "fine")
    res = r.run(ds([{"id": "a", "input": "q", "expect_error": True}]))
    assert res["results"][0]["passed"] is False


def test_judge_case_uses_rubric():
    r = EvalRunner(lambda i, c: "SEV-1 outage, root cause found",
                   judge=keyword_judge)
    res = r.run(judge_demo_dataset())
    assert res["summary"]["pass_rate"] == 1.0


def test_tag_filter():
    r = EvalRunner(triage_solve)
    res = r.run(triage_dataset(), tag="severity")
    assert res["summary"]["n"] == 1
    assert res["results"][0]["case_id"] == "tri-sev"


def test_invalid_dataset_short_circuits():
    r = EvalRunner(lambda i, c: "x")
    res = r.run(ds([{"id": "a", "metric": "bogus"}]))
    assert res["status"] == "invalid_dataset"


def test_tracer_records_spans():
    tr = Tracer(run_id="t1")
    r = EvalRunner(lambda i, c: "yes", tracer=tr)
    r.run(ds([{"id": "a", "input": "q", "expected": "yes"}]))
    assert len(tr.spans) == 1
    assert tr.spans[0].passed is True and tr.spans[0].score == 1.0
    d = tr.spans[0].to_dict()
    assert d["trace_id"] == "t1" and d["latency_ms"] >= 0


def test_trace_export_jsonl(tmp_path):
    tr = Tracer()
    r = EvalRunner(lambda i, c: "yes", tracer=tr)
    r.run(ds([{"id": "a", "input": "q", "expected": "yes"},
              {"id": "b", "input": "q", "expected": "no"}]))
    p = tmp_path / "trace.jsonl"
    n = tr.export_jsonl(p)
    assert n == 2
    lines = p.read_text().strip().split("\n")
    assert json.loads(lines[0])["case_id"] == "a"


# -- regression ---------------------------------------------------------------------
def test_compare_regression():
    from evals.report import baseline_snapshot
    d = ds([{"id": "a", "input": "q1", "expected": "yes"},
            {"id": "b", "input": "q2", "expected": "yes"}])
    base = EvalRunner(lambda i, c: "yes").run(d)
    snap = baseline_snapshot(base)
    # current solve regresses on q2 only
    cur = EvalRunner(lambda i, c: "yes" if i == "q1" else "no").run(d)
    diff = compare(snap, cur)
    assert diff["verdict"] == "REGRESSION"
    assert any(r["case_id"] == "b" for r in diff["regressions"])
    assert diff["pass_rate"]["delta"] == -0.5


def test_compare_no_change():
    from evals.report import baseline_snapshot
    d = ds([{"id": "a", "input": "q", "expected": "yes"}])
    base = EvalRunner(lambda i, c: "yes").run(d)
    snap = baseline_snapshot(base)
    cur = EvalRunner(lambda i, c: "yes").run(d)
    diff = compare(snap, cur)
    assert diff["verdict"] == "NO_CHANGE"


def test_baseline_save_load(tmp_path):
    r = EvalRunner(lambda i, c: "yes")
    res = r.run(ds([{"id": "a", "input": "q", "expected": "yes"}]))
    p = tmp_path / "base.json"
    save_baseline(res, p)
    loaded = load_baseline(p)
    assert loaded["cases"]["a"]["passed"] is True
    assert loaded["summary"]["pass_rate"] == 1.0


def test_report_renders():
    r = EvalRunner(lambda i, c: "yes")
    res = r.run(ds([{"id": "a", "input": "q", "expected": "yes"},
                    {"id": "b", "input": "q", "expected": "no"}]))
    text = report(res)
    assert "pass_rate" in text and "b" in text
    d = compare({"run_id": "x", "cases": {}, "summary": {}}, res)
    assert "compare" in compare_report(d)


# -- demo systems sanity --------------------------------------------------------------
def test_triage_solve():
    out = triage_solve("oom-killer MemoryError")
    assert out["top_signature"] == "out_of_memory"
    out2 = triage_solve("all healthy")
    assert out2["top_signature"] == "none"


def test_math_solve():
    assert math_solve("2+3*4") == 14
    assert math_solve("2**8") == 256
    with pytest.raises(Exception):
        math_solve("import os")


def test_builtin_datasets_pass():
    for ds_fn, solve in [(triage_dataset, triage_solve),
                         (math_dataset, math_solve)]:
        r = EvalRunner(solve)
        res = r.run(ds_fn())
        assert res["summary"]["pass_rate"] == 1.0
