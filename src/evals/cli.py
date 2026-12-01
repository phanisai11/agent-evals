"""CLI: python -m evals list|run|compare|stats|history|report"""
from __future__ import annotations

import argparse
import json
import sys
import threading
from pathlib import Path

from .annotations import calibrate, consensus_labels, labels_from_run, \
    load_labels
from .cases import Dataset
from .demo_systems import (judge_demo_dataset, math_dataset, math_solve,
                           projection_solve, session_dataset, session_solve,
                           trajectory_dataset, triage_dataset,
                           triage_solve)
from .experiments import ExperimentStore
from .html_report import render_compare_html, render_html
from .history import record as hist_record, trend as hist_trend
from .judge import keyword_judge
from .mining import export_candidates, mine_from_dataset_run
from .online import OnlineEvaluator
from .report import (compare, compare_report, load_baseline, report,
                     save_baseline)
from .runner import EvalRunner
from .stats import run_stats
from .tracing import Tracer

_BUILTIN = {
    "triage": (triage_dataset, lambda i, c: triage_solve(i)),
    "math": (math_dataset, math_solve),
    "judge": (judge_demo_dataset,
              lambda i, c: {"answer": "Incident summary: SEV-1 outage "
                            "resolved; root cause was a bad deploy, fix "
                            "verified."}),
    "trajectory": (trajectory_dataset, projection_solve),
    "session": (session_dataset, session_solve),
}

_NAME2KEY = {"triage-demo": "triage", "math-demo": "math",
             "judge-demo": "judge", "trajectory-demo": "trajectory",
             "session-demo": "session"}


def _load_dataset(spec: str) -> tuple[Dataset, object]:
    """'name', 'builtin:name', or a path to dataset JSON/JSONL."""
    name = spec.split(":", 1)[1] if spec.startswith("builtin:") else spec
    if name in _BUILTIN:
        ds_fn, solve = _BUILTIN[name]
        return ds_fn(), solve
    if spec.startswith("builtin:"):
        raise KeyError(f"unknown builtin dataset: {name}")
    path = Path(spec)
    ds = Dataset.load(path)
    key = ds.name if ds.name in _BUILTIN else _NAME2KEY.get(ds.name)
    solve = _BUILTIN[key][1] if key else _BUILTIN["math"][1]
    return ds, solve


def _emit(result: dict, args, html_path: Path | None = None) -> None:
    if args.json:
        print(json.dumps(result, indent=2, default=str))
    elif html_path:
        html_path.write_text(render_html(result))
        print(f"html report → {html_path}")
        print(report(result))
    else:
        print(report(result))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="evals",
                                description="Agent eval harness")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run a dataset")
    r.add_argument("dataset", help="builtin:name or path to dataset JSON/JSONL")
    r.add_argument("--tag", help="only run cases with this tag")
    r.add_argument("--split", choices=["dev", "test"],
                   help="only run cases in this split")
    r.add_argument("--workers", type=int, default=1,
                   help="parallel case workers")
    r.add_argument("--baseline", type=Path,
                   help="save run snapshot as regression baseline")
    r.add_argument("--trace", type=Path,
                   help="export per-case spans as JSONL")
    r.add_argument("--history", type=Path,
                   help="append run summary to history JSONL")
    r.add_argument("--html", type=Path, help="write HTML report")
    r.add_argument("--json", action="store_true")
    r.add_argument("--pass-threshold", type=float, default=1.0)
    r.add_argument("--stats", action="store_true",
                   help="include CIs in JSON output")
    r.add_argument("--max-wall-ms", type=float,
                   help="budget: fail if run wall time exceeds")
    r.add_argument("--max-case-latency-ms", type=float,
                   help="budget: fail if any case exceeds")
    r.add_argument("--max-mean-latency-ms", type=float,
                   help="budget: fail if mean case latency exceeds")
    r.add_argument("--min-pass-rate", type=float,
                   help="budget: fail if pass_rate below")
    r.add_argument("--judge", choices=["keyword", "mock"],
                   default="keyword",
                   help="judge backend for judge-metric cases")

    c = sub.add_parser("compare", help="diff a run vs a saved baseline")
    c.add_argument("baseline", type=Path)
    c.add_argument("dataset", help="builtin:name or dataset JSON to re-run")
    c.add_argument("--workers", type=int, default=1)
    c.add_argument("--html", type=Path, help="write HTML compare report")
    c.add_argument("--json", action="store_true")

    l = sub.add_parser("list", help="list builtin datasets")
    l.add_argument("--json", action="store_true")

    s = sub.add_parser("stats", help="dataset statistics")
    s.add_argument("dataset", help="builtin:name or dataset path")
    s.add_argument("--json", action="store_true")

    h = sub.add_parser("history", help="run history + trend")
    h.add_argument("--file", type=Path, default=Path("eval-history.jsonl"))
    h.add_argument("--dataset", help="filter to one dataset")
    h.add_argument("--json", action="store_true")

    o = sub.add_parser("online", help="score production trace JSONL")
    o.add_argument("traces", type=Path,
                   help="JSONL of {id,input,actual,metric?,expected?}")
    o.add_argument("--sample-rate", type=float, default=0.1)
    o.add_argument("--state", type=Path,
                   help="persist evaluator state (rolling windows)")
    o.add_argument("--seal-baseline", action="store_true",
                   help="freeze current window as drift baseline")
    o.add_argument("--json", action="store_true")

    cal = sub.add_parser("calibrate", help="judge-vs-human agreement")
    cal.add_argument("labels", type=Path,
                     help="human labels JSONL {case_id,label,annotator}")
    cal.add_argument("dataset", nargs="?",
                     help="optional: dataset spec to run for judge labels")
    cal.add_argument("--baseline", type=Path,
                     help="or compare against saved run snapshot")
    cal.add_argument("--json", action="store_true")

    m = sub.add_parser("mine", help="export failed cases as new dataset")
    m.add_argument("dataset", help="dataset spec (builtin:name or path)")
    m.add_argument("--include-low", action="store_true")
    m.add_argument("--score-floor", type=float, default=0.5)
    m.add_argument("--out", type=Path, required=True)
    m.add_argument("--json", action="store_true")

    sv = sub.add_parser("serve", help="start the eval HTTP API")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8080)
    sv.add_argument("--state-dir", default="api-state")
    sv.add_argument("--sample-rate", type=float, default=0.1)

    e = sub.add_parser("exp", help="experiment registry")
    esub = e.add_subparsers(dest="exp_cmd", required=True)
    ec = esub.add_parser("create")
    ec.add_argument("name"); ec.add_argument("dataset")
    ec.add_argument("--version", type=int, default=1)
    ec.add_argument("--config", default="{}")
    ec.add_argument("--file", type=Path,
                    default=Path("experiments.json"))
    er = esub.add_parser("record")
    er.add_argument("name"); er.add_argument("run", type=Path,
                    help="run result JSON (from run --json)")
    er.add_argument("--label"); er.add_argument("--file", type=Path,
                    default=Path("experiments.json"))
    el = esub.add_parser("list")
    el.add_argument("--file", type=Path, default=Path("experiments.json"))
    el.add_argument("--json", action="store_true")
    ex = esub.add_parser("compare")
    ex.add_argument("name"); ex.add_argument("--file", type=Path,
                    default=Path("experiments.json"))
    ex.add_argument("--json", action="store_true")

    args = p.parse_args(argv)

    if args.cmd == "list":
        items = [{"name": k, "cases": len(fn().cases)}
                 for k, (fn, _) in _BUILTIN.items()]
        print(json.dumps(items, indent=2) if args.json else
              "\n".join(f"{i['name']}: {i['cases']} cases" for i in items))
        return 0

    if args.cmd == "history":
        rows = hist_trend(args.file, args.dataset) if not args.json else \
            json.dumps(hist_trend_rows(args.file, args.dataset), indent=2)
        print(rows)
        return 0

    if args.cmd == "online":
        ev = OnlineEvaluator(sample_rate=args.sample_rate,
                             state_path=args.state)
        traces = [json.loads(l) for l in args.traces.read_text()
                  .splitlines() if l.strip()]
        scored = [ev.ingest(t) for t in traces]
        scored = [s for s in scored if s]
        if args.seal_baseline:
            ev.seal_baseline()
        out = {"status": "completed", "traces": len(traces),
               "scored": len(scored), "status_": ev.status(),
               "alerts": ev.alerts[-10:],
               "scores": [s["score"] for s in scored]}
        print(json.dumps(out, indent=2, default=str) if args.json else
              f"online eval: {len(traces)} traces, {len(scored)} scored\n"
              f"  {ev.status()}\n"
              f"  alerts: {len(ev.alerts)}")
        return 0

    if args.cmd == "calibrate":
        human_raw = load_labels(args.labels)
        human = consensus_labels(human_raw)
        if args.dataset:
            ds2, solve2 = _load_dataset(args.dataset)
            runner = EvalRunner(solve2)
            jrun = runner.run(ds2)
            judge_labels = labels_from_run(jrun)
        elif args.baseline:
            # baseline snapshot has cases{id:{score,passed}} — rebuild labels
            snap = load_baseline(args.baseline)
            judge_labels = {cid: ("pass" if v["passed"] else "fail")
                            for cid, v in snap.get("cases", {}).items()}
        else:
            print("calibrate needs --run <dataset> or --baseline <snap>",
                  file=sys.stderr)
            return 2
        result = calibrate(judge_labels, human)
        print(json.dumps(result, indent=2, default=str) if args.json else
              f"calibration: {result['verdict']}\n"
              f"  shared={result['shared']} agreement={result['agreement']} "
              f"kappa={result['kappa']}\n"
              f"  disagreements: {len(result['disagreements'])}")
        return 0

    if args.cmd == "mine":
        ds3, solve3 = _load_dataset(args.dataset)
        runner = EvalRunner(solve3)
        res = runner.run(ds3)
        cands = mine_from_dataset_run(ds3, res,
                                      include_low_score=args.include_low,
                                      score_floor=args.score_floor)
        n = export_candidates(cands, args.out)
        print(json.dumps({"mined": n, "out": str(args.out)}, indent=2)
              if args.json else f"mined {n} cases → {args.out}")
        return 0

    if args.cmd == "serve":
        from .api import serve
        server = serve(host=args.host, port=args.port,
                       state_dir=args.state_dir,
                       sample_rate=args.sample_rate)
        print(f"eval API → http://{args.host}:{server.server_port} "
              f"(openapi: /openapi.json, state: {args.state_dir})")
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            server.shutdown()
        return 0

    if args.cmd == "exp":
        store = ExperimentStore(args.file)
        if args.exp_cmd == "create":
            exp = store.create(args.name, args.dataset, args.version,
                               json.loads(args.config))
            print(f"created experiment {exp['name']}")
            return 0
        if args.exp_cmd == "record":
            run = json.loads(args.run.read_text())
            store.record_run(args.name, run, args.label)
            print(f"recorded run {run.get('run_id')} → {args.name}")
            return 0
        if args.exp_cmd == "list":
            items = store.list()
            print(json.dumps(items, indent=2) if args.json else
                  "\n".join(f"{i['name']}: {i['dataset']} v"
                            f"{i['dataset_version']} ({i['n_runs']} runs)"
                            for i in items))
            return 0
        # compare
        cmp = store.compare(args.name)
        print(json.dumps(cmp, indent=2, default=str) if args.json else
              ExperimentStore.compare_report(cmp))
        return 0

    ds, solve = _load_dataset(args.dataset)

    if args.cmd == "stats":
        out = ds.stats()
        print(json.dumps(out, indent=2) if args.json else
              f"{out['name']} v{out['version']}: {out['n_cases']} cases\n"
              f"  splits: {out['splits']}\n"
              f"  metrics: {out['metrics']}\n"
              f"  tags: {out['tags']}\n"
              f"  expect_error: {out['expect_error']}")
        return 0

    if args.cmd == "run":
        tracer = Tracer()
        judge = keyword_judge
        if args.judge == "mock":
            from .llm_judges import mock_llm_judge
            judge = mock_llm_judge()
        runner = EvalRunner(solve, judge=judge, tracer=tracer,
                            pass_threshold=args.pass_threshold,
                            workers=args.workers)
        result = runner.run(ds, tag=args.tag, split=args.split)
        if result["status"] != "completed":
            print(json.dumps(result, indent=2, default=str))
            return 1
        if args.stats:
            result["stats"] = run_stats(result)
        if args.trace:
            tracer.export_jsonl(args.trace)
        if args.baseline:
            save_baseline(result, args.baseline)
        if args.history:
            hist_record(result, args.history)
        # budget gates
        from .budgets import budget_report, check_budgets
        bcheck = check_budgets(
            result, max_wall_ms=args.max_wall_ms,
            max_case_latency_ms=args.max_case_latency_ms,
            max_mean_latency_ms=args.max_mean_latency_ms,
            min_pass_rate=args.min_pass_rate)
        result["budget"] = bcheck
        _emit(result, args, args.html)
        if not args.json:
            print(budget_report(bcheck))
        ok = (result["summary"]["pass_rate"] >= args.pass_threshold
              and bcheck["ok"])
        return 0 if ok else 1

    # compare
    baseline = load_baseline(args.baseline)
    tracer = Tracer()
    runner = EvalRunner(solve, tracer=tracer, workers=args.workers)
    current = runner.run(ds)
    diff = compare(baseline, current)
    if args.html:
        args.html.write_text(render_compare_html(diff))
        print(f"html report → {args.html}")
    print(json.dumps(diff, indent=2, default=str) if args.json else
          compare_report(diff))
    return 0 if diff["verdict"] != "REGRESSION" else 1


def hist_trend_rows(path: Path, dataset: str | None) -> list[dict]:
    from .history import load
    return load(path, dataset)


if __name__ == "__main__":
    sys.exit(main())
