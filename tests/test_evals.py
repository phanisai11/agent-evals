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


# -- v2: new metrics ---------------------------------------------------------------
def test_schema_metric():
    c = case(metric="schema",
             expected={"required": ["a"], "types": {"a": "int"},
                       "values": {"a": [1, 2]}})
    assert score_case(c, {"a": 1, "extra": "ok"}) == 1.0
    assert score_case(c, {"a": 3}) == 0.0      # value not allowed
    assert score_case(c, {"a": "x"}) == 0.0    # wrong type
    assert score_case(c, {"b": 1}) == 0.0      # missing required


def test_trajectory_f1():
    exp = [{"tool": "read_file", "args": {"path": "x"}},
           {"tool": "calc", "args": {"expr": "1"}}]
    c = case(metric="trajectory", expected=exp)
    assert score_case(c, exp) == 1.0
    # one of two calls → F1 = 2*(.5*1)/(.5+1) = 0.667
    partial = [{"tool": "read_file", "args": {"path": "x"}}]
    assert score_case(c, partial) == pytest.approx(2 / 3, abs=0.01)
    assert score_case(c, []) == 0.0


def test_trajectory_ordered_tag():
    exp = [{"tool": "a"}, {"tool": "b"}]
    c = case(metric="trajectory", expected=exp, tags=["ordered"])
    swapped = [{"tool": "b"}, {"tool": "a"}]
    assert score_case(c, swapped) < 1.0


def test_f1_metric():
    c = case(metric="f1", expected="the quick brown fox")
    assert score_case(c, "the quick brown fox") == 1.0
    assert score_case(c, "completely unrelated words here") == 0.0
    partial = score_case(c, "the quick fox")
    assert 0.0 < partial < 1.0


# -- v2: stats ----------------------------------------------------------------------
def test_wilson_interval():
    from evals.stats import wilson_interval
    lo, hi = wilson_interval(8, 10)
    assert 0.4 < lo < 0.55 and 0.85 < hi < 1.0
    assert wilson_interval(0, 0) == (0.0, 0.0)


def test_mcnemar():
    from evals.stats import mcnemar
    sig = mcnemar(10, 1)   # many regressions, few improvements
    assert sig["significant"] is True and sig["b"] == 10
    ns = mcnemar(2, 3)
    assert ns["significant"] is False
    z = mcnemar(0, 0)
    assert z["p_value"] == 1.0


def test_compare_stats_paired():
    from evals.stats import compare_stats
    base = {"results": [{"case_id": "a", "passed": True, "score": 1},
                        {"case_id": "b", "passed": False, "score": 0}]}
    cur = {"results": [{"case_id": "a", "passed": False, "score": 0},
                       {"case_id": "b", "passed": True, "score": 1}]}
    out = compare_stats(base, cur)
    assert out["regressions"] == 1 and out["improvements"] == 1
    assert out["mcnemar"]["b"] == 1 and out["mcnemar"]["c"] == 1
    assert "pass_rate_ci95" in out["baseline"]


# -- v2: runner depth ---------------------------------------------------------------
def test_workers_parallel():
    r = EvalRunner(lambda i, c: "yes", workers=4)
    res = r.run(ds([{"id": f"c{i}", "input": "q", "expected": "yes"}
                    for i in range(8)]))
    assert res["summary"]["pass_rate"] == 1.0 and res["workers"] == 4
    assert all(x["passed"] for x in res["results"])


def test_cache_avoids_resolve():
    calls = []

    def counting(i, c):
        calls.append(i)
        return "yes"
    cache = {}
    d = ds([{"id": "a", "input": "q", "expected": "yes"}])
    EvalRunner(counting, cache=cache).run(d)
    EvalRunner(counting, cache=cache).run(d)
    assert len(calls) == 1  # second run served from cache
    res = EvalRunner(counting, cache=cache).run(d)
    assert res["results"][0]["cached"] is True


def test_split_filter():
    d = ds([{"id": "a", "input": "q", "expected": "yes", "split": "dev"},
            {"id": "b", "input": "q", "expected": "yes", "split": "test"}])
    r = EvalRunner(lambda i, c: "yes")
    res = r.run(d, split="test")
    assert res["summary"]["n"] == 1
    assert res["results"][0]["case_id"] == "b"


def test_jsonl_dataset_load(tmp_path):
    p = tmp_path / "ds.jsonl"
    p.write_text('{"id":"a","input":"q","expected":"yes"}\n'
                 '{"id":"b","input":"q","expected":"yes","metric":"contains"}\n')
    loaded = Dataset.load(p)
    assert len(loaded.cases) == 2 and loaded.name == "ds"


def test_dataset_stats():
    st = triage_dataset().stats()
    assert st["n_cases"] == 6 and "regression" in st["tags"]
    assert st["splits"]["dev"] == 6


# -- v2: judge depth ---------------------------------------------------------------
def test_pairwise_debiased():
    from evals.judge import pairwise_judge, keyword_pairwise
    deb = pairwise_judge(keyword_pairwise)
    rubric = "- must mention: sev-1"
    out = deb(rubric, "i", "SEV-1 confirmed", "nothing relevant")
    assert out["winner"] == "a"
    # swapped call inside is handled by debias wrapper
    out2 = deb(rubric, "i", "nothing relevant", "SEV-1 confirmed")
    assert out2["winner"] == "b"


def test_ensemble_judge():
    from evals.judge import ensemble_judge
    j1 = lambda r, i, a, e: {"score": 1.0, "reason": "r1"}
    j2 = lambda r, i, a, e: {"score": 0.0, "reason": "r2"}
    out = ensemble_judge([j1, j2])("rubric", "in", "act", "exp")
    assert out["score"] == 0.5 and out["judge"] == "ensemble"


# -- v2: history + html --------------------------------------------------------------
def test_history_record_trend(tmp_path):
    from evals.history import record, load, trend
    r = EvalRunner(lambda i, c: "yes")
    res = r.run(ds([{"id": "a", "input": "q", "expected": "yes"}]))
    p = tmp_path / "h.jsonl"
    record(res, p)
    rows = load(p, "t")
    assert len(rows) == 1 and rows[0]["pass_rate"] == 1.0
    assert "pass_rate_ci95" in rows[0]
    t = trend(p, "t")
    assert "runs recorded" in t


def test_html_report():
    from evals.html_report import render_html, render_compare_html
    r = EvalRunner(lambda i, c: "yes")
    res = r.run(ds([{"id": "a", "input": "q", "expected": "yes"},
                    {"id": "b", "input": "q", "expected": "no"}]))
    html = render_html(res)
    assert "Eval report" in html and "pass_rate" in html and "<td" in html
    diff = compare({"run_id": "x", "cases": {}, "summary": {}}, res)
    ch = render_compare_html(diff)
    assert "Regression compare" in ch


def test_per_case_pass_threshold():
    c = case(metric="trajectory",
             expected=[{"tool": "a"}, {"tool": "b"}],
             pass_threshold=0.6)
    r = EvalRunner(lambda i, c: [{"tool": "a"}])
    res = r.run(ds([{"id": "x", "input": "q",
                     "expected": [{"tool": "a"}, {"tool": "b"}],
                     "metric": "trajectory", "pass_threshold": 0.6}]))
    row = res["results"][0]
    assert 0.0 < row["score"] < 1.0 and row["passed"] is True


# -- v3: annotations / calibration ---------------------------------------------------
def test_labels_and_agreement():
    from evals.annotations import (calibrate, cohens_kappa,
                                   consensus_labels, load_labels,
                                   percent_agreement)
    labels = {
        "c1|a1": {"case_id": "c1", "label": "pass", "annotator": "a1"},
        "c1|a2": {"case_id": "c1", "label": "pass", "annotator": "a2"},
        "c2|a1": {"case_id": "c2", "label": "fail", "annotator": "a1"},
        "c2|a2": {"case_id": "c2", "label": "pass", "annotator": "a2"},
    }
    cons = consensus_labels(labels)
    assert cons["c1"] == "pass" and cons["c2"] == "AMBIGUOUS"
    j = {"c1": "pass", "c2": "pass"}
    h = {"c1": "pass", "c2": "fail"}
    assert percent_agreement(j, h) == 0.5
    kap = cohens_kappa(j, h)
    assert kap["n"] == 2 and "kappa" in kap


def test_calibrate_verdicts():
    from evals.annotations import calibrate
    # perfect agreement → CALIBRATED
    labs = {f"c{i}": ("pass" if i % 2 else "fail") for i in range(20)}
    out = calibrate(labs, dict(labs))
    assert out["verdict"] == "CALIBRATED" and out["kappa"] == 1.0
    # constant judge vs varied human → low kappa
    j = {k: "pass" for k in labs}
    out2 = calibrate(j, labs)
    assert out2["kappa"] < 0.5
    # disagreements listed
    assert any(d["case_id"] for d in out2["disagreements"])


def test_load_labels_jsonl(tmp_path):
    from evals.annotations import load_labels
    p = tmp_path / "l.jsonl"
    p.write_text('{"case_id":"a","label":"pass","annotator":"x"}\n'
                 '{"case_id":"b","label":"fail","annotator":"y"}\n')
    d = load_labels(p)
    assert len(d) == 2 and d["a|x"]["label"] == "pass"


# -- v3: drift ------------------------------------------------------------------------
def test_psi_detects_shift():
    from evals.drift import detect_drift, psi
    import random
    rng = random.Random(1)
    base = [rng.gauss(0.8, 0.05) for _ in range(60)]
    same = [rng.gauss(0.8, 0.05) for _ in range(60)]
    shifted = [rng.gauss(0.3, 0.05) for _ in range(60)]
    assert detect_drift(base, same)["drift"] is False
    d = detect_drift(base, shifted)
    assert d["drift"] is True and d["psi"] > 0.25
    # categorical
    assert psi(["a"] * 8 + ["b"] * 2, ["a"] * 2 + ["b"] * 8,
               categorical=True) > 0.25


def test_ks_2samp():
    from evals.drift import ks_2samp
    same = ks_2samp([1, 2, 3], [1, 2, 3])
    assert same["d"] == 0.0
    diff = ks_2samp(list(range(100)), [x + 100 for x in range(100)])
    assert diff["d"] > 0.9 and diff["p"] < 0.01


# -- v3: online evals ------------------------------------------------------------------
def test_online_evaluator_scores_and_windows():
    from evals.online import OnlineEvaluator
    ev = OnlineEvaluator(sample_rate=1.0, window=50, seed=1)
    traces = [{"id": f"t{i}", "input": "q", "actual": "yes",
               "expected": "yes", "metric": "exact"}
              for i in range(30)]
    recs = [ev.ingest(t) for t in traces]
    assert all(r and r["score"] == 1.0 for r in recs)
    st = ev.status()
    assert st["seen"] == 30 and st["sampled"] == 30


def test_online_sampling_and_state(tmp_path):
    from evals.online import OnlineEvaluator
    p = tmp_path / "state.json"
    ev = OnlineEvaluator(sample_rate=0.5, state_path=p, seed=7)
    for i in range(20):
        ev.ingest({"id": str(i), "input": "q", "actual": "yes",
                   "expected": "yes"})
    assert p.exists()
    ev2 = OnlineEvaluator(sample_rate=0.5, state_path=p, seed=7)
    assert ev2.seen == 20  # state restored


def test_online_drift_alert():
    from evals.online import OnlineEvaluator
    ev = OnlineEvaluator(sample_rate=1.0, window=40, drift_psi=0.2, seed=3)
    # baseline-ish good scores
    for i in range(30):
        ev.ingest({"id": f"g{i}", "input": "q", "actual": "yes",
                   "expected": "yes"})
    ev.seal_baseline()
    # degraded traffic
    for i in range(30):
        ev.ingest({"id": f"b{i}", "input": "q", "actual": "no",
                   "expected": "yes"})
    assert len(ev.alerts) > 0
    assert ev.alerts[-1]["kind"] == "drift"


# -- v3: experiments -------------------------------------------------------------------
def test_experiment_store(tmp_path):
    from evals.experiments import ExperimentStore
    store = ExperimentStore(tmp_path / "exps.json")
    store.create("exp1", "math-demo", 1, {"prompt": "v1"})
    r = EvalRunner(lambda i, c: "yes").run(
        ds([{"id": "a", "input": "q", "expected": "yes"}]))
    store.record_run("exp1", r, label="v1")
    store.record_run("exp1", r, label="v2")
    cmp = store.compare("exp1")
    assert cmp["best"] in ("v1", "v2") and len(cmp["runs"]) == 2
    text = ExperimentStore.compare_report(cmp)
    assert "experiment exp1" in text and "best" in text
    # persistence
    store2 = ExperimentStore(tmp_path / "exps.json")
    assert len(store2.list()) == 1


# -- v3: mining -------------------------------------------------------------------------
def test_mine_failures(tmp_path):
    from evals.mining import export_candidates, mine_from_dataset_run
    d = ds([{"id": "a", "input": "q1", "expected": "yes"},
            {"id": "b", "input": "q2", "expected": "yes"},
            {"id": "c", "input": "q3", "expected": "yes"}])
    # solve passes a,c fails b
    solve = lambda i, c: "yes" if i != "q2" else "no"
    res = EvalRunner(solve).run(d)
    cands = mine_from_dataset_run(d, res)
    assert len(cands) == 1 and cands[0]["id"] == "mined-b"
    assert "mined" in cands[0]["tags"] and cands[0]["split"] == "dev"
    # low-score inclusion
    cands2 = mine_from_dataset_run(d, res, include_low_score=True,
                                   score_floor=0.5)
    assert len(cands2) >= 1
    n = export_candidates(cands, tmp_path / "m.jsonl")
    assert n == 1


# -- v3: prompt versioning ---------------------------------------------------------------
def test_compare_versions():
    from evals.prompts import PromptRegistry, compare_versions, \
        compare_versions_report
    reg = PromptRegistry()
    reg.register("classifier", "v1", "strict prompt")
    reg.register("classifier", "v2", "loose prompt")
    assert reg.versions("classifier") == ["v1", "v2"]
    assert reg.get("classifier")["version"] == "v2"  # latest by ts
    d = ds([{"id": "a", "input": "q", "expected": "yes"},
            {"id": "b", "input": "q", "expected": "no"}])
    good = lambda i, c: "yes" if c.id == "a" else "no"
    bad = lambda i, c: "no"
    cmp = compare_versions(d, {"v1": good, "v2": bad}, workers=1)
    assert cmp["best"] == "v1"
    assert cmp["pairwise"]["v1→v2"]["regressions"] >= 1
    txt = compare_versions_report(cmp)
    assert "version compare" in txt


# -- v4: sessions / llm judges / budgets ------------------------------------------
def test_session_eval():
    from evals.demo_systems import session_dataset, session_solve
    r = EvalRunner(session_solve)
    res = r.run(session_dataset())
    assert res["summary"]["pass_rate"] == 1.0
    ses = [x for x in res["results"] if x["case_id"] == "ses-ok"][0]
    assert len(ses["actual"]["turns"]) == 3
    assert ses["actual"]["turn_scores"] == [1.0, 1.0, 1.0]
    assert "2 prior" in ses["actual"]["turns"][2]["reply"]


def test_session_partial_credit():
    from evals.demo_systems import session_dataset, session_solve
    r = EvalRunner(session_solve)
    res = r.run(session_dataset(), tag="edge")
    row = res["results"][0]
    assert row["score"] == pytest.approx(0.5) and row["passed"] is True


def test_session_solve_error_fails_case():
    def boom(i, c):
        if i.get("_turn") == 1:
            raise RuntimeError("turn2 exploded")
        return "ok"
    d = ds([{"id": "s", "metric": "session",
             "input": {"turns": [{"text": "a"}, {"text": "b"}]},
             "expected": {"turns": [{"metric": "exact", "expected": "ok"},
                                    {"metric": "exact", "expected": "ok"}]}}])
    res = EvalRunner(boom).run(d)
    row = res["results"][0]
    assert row["passed"] is False and "turn 1" in row["error"]


def test_parse_grade():
    from evals.llm_judges import parse_grade
    assert parse_grade('{"score": 0.8, "reason": "good"}')["score"] == 0.8
    assert parse_grade('{"winner": "a", "reason": "better"}')["winner"] == "a"
    assert parse_grade("no json here")["score"] == 0.0
    assert parse_grade('{"score": 1.7}')["score"] == 1.0
    assert parse_grade('{"winner": "c"}')["winner"] == "tie"


def test_mock_llm_judge():
    from evals.llm_judges import mock_llm_judge
    j = mock_llm_judge([{"score": 0.9, "reason": "canned"}])
    out = j("rubric", "in", "actual", "exp")
    assert out["score"] == 0.9 and "canned" in out["reason"]


def test_openai_adapter_shape(monkeypatch):
    import evals.llm_judges as lj
    captured = {}

    class FakeResp:
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return json.dumps({"choices": [{"message": {
                "content": '{"score": 0.7, "reason": "ok"}'}}]}).encode()

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["body"] = json.loads(req.data)
        return FakeResp()

    monkeypatch.setattr(lj.urllib.request, "urlopen", fake_urlopen)
    pj, pw = lj.openai_compatible_judge(
        "http://localhost:11434/v1", api_key="k", model="m")
    out = pj("rubric", "i", "a", "e")
    assert out["score"] == 0.7
    assert captured["url"].endswith("/chat/completions")
    assert captured["body"]["model"] == "m"


def test_budgets():
    from evals.budgets import budget_report, check_budgets
    run = {"wall_ms": 5000, "summary": {"pass_rate": 0.9},
           "results": [{"latency_ms": 10}, {"latency_ms": 900}]}
    ok = check_budgets(run)
    assert ok["ok"] is True
    bad = check_budgets(run, max_wall_ms=1000,
                        max_case_latency_ms=500, min_pass_rate=0.95)
    assert bad["ok"] is False and len(bad["violations"]) == 3
    assert "VIOLATED" in budget_report(bad)


# -- v4: HTTP API / OpenAPI ---------------------------------------------------------
import urllib.request


def _api(tmp_path):
    from evals.api import EvalAPI, make_handler
    from http.server import ThreadingHTTPServer
    import threading
    api = EvalAPI(state_dir=tmp_path / "api-state")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(api))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}"


def _req(url, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def test_api_health_and_openapi(tmp_path):
    srv, base = _api(tmp_path)
    try:
        assert _req(base + "/healthz") == {"ok": True}
        spec = _req(base + "/openapi.json")
        assert spec["openapi"].startswith("3.")
        assert "/v1/run" in spec["paths"]
    finally:
        srv.shutdown()


def test_api_run_and_datasets(tmp_path):
    srv, base = _api(tmp_path)
    try:
        ds = _req(base + "/v1/datasets")
        assert any(d["name"] == "math" for d in ds)
        res = _req(base + "/v1/run", "POST",
                   {"dataset": "builtin:math"})
        assert res["status"] == "completed"
        assert res["summary"]["pass_rate"] == 1.0
    finally:
        srv.shutdown()


def test_api_run_inline_cases(tmp_path):
    srv, base = _api(tmp_path)
    try:
        res = _req(base + "/v1/run", "POST", {
            "dataset": [{"id": "i1", "input": "2+2", "expected": 4,
                         "metric": "numeric"}],
            "workers": 2})
        assert res["results"][0]["passed"] is True
    finally:
        srv.shutdown()


def test_api_online_ingest_and_labels(tmp_path):
    srv, base = _api(tmp_path)
    try:
        rec = _req(base + "/v1/online/ingest", "POST", {
            "id": "p1", "input": "q", "actual": "yes",
            "expected": "yes", "metric": "exact"})
        # sample_rate default 0.1 in EvalAPI — may be None; either ok
        assert rec is None or rec["score"] == 1.0
        st = _req(base + "/v1/online/status")
        assert "seen" in st
        lab = _req(base + "/v1/labels", "POST",
                   {"case_id": "c1", "label": "pass", "annotator": "t"})
        assert lab["case_id"] == "c1"
    finally:
        srv.shutdown()


def test_api_experiments(tmp_path):
    srv, base = _api(tmp_path)
    try:
        exps = _req(base + "/v1/experiments")
        assert exps == []
        _req(base + "/v1/experiments", "POST",
             {"name": "e1", "dataset": "math-demo",
              "dataset_version": 1, "config": {"prompt": "v1"}})
        res = _req(base + "/v1/run", "POST", {"dataset": "builtin:math"})
        rec = _req(base + "/v1/experiments/e1/runs", "POST",
                   {"run": res, "label": "v1"})
        assert rec["run_id"] == res["run_id"]
        cmp = _req(base + "/v1/experiments/e1/compare")
        assert cmp["best"] == "v1"
    finally:
        srv.shutdown()


def test_api_compare(tmp_path):
    srv, base = _api(tmp_path)
    try:
        res = _req(base + "/v1/run", "POST", {"dataset": "builtin:math"})
        diff = _req(base + "/v1/compare", "POST", {
            "baseline": {"run_id": "x", "cases": {}, "summary": {}},
            "dataset": "builtin:math"})
        assert diff["verdict"] in ("OK", "NO_CHANGE", "REGRESSION")
    finally:
        srv.shutdown()
