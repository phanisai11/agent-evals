"""CLI: python -m evals list|run|compare|stats|history|report"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .cases import Dataset
from .demo_systems import (judge_demo_dataset, math_dataset, math_solve,
                           projection_solve, trajectory_dataset,
                           triage_dataset, triage_solve)
from .html_report import render_compare_html, render_html
from .history import record as hist_record, trend as hist_trend
from .judge import keyword_judge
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
}

_NAME2KEY = {"triage-demo": "triage", "math-demo": "math",
             "judge-demo": "judge", "trajectory-demo": "trajectory"}


def _load_dataset(spec: str) -> tuple[Dataset, object]:
    """'builtin:name' or a path to dataset JSON/JSONL + matching solve."""
    if spec.startswith("builtin:"):
        name = spec.split(":", 1)[1]
        ds_fn, solve = _BUILTIN[name]
        return ds_fn(), solve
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
        runner = EvalRunner(solve, tracer=tracer,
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
        _emit(result, args, args.html)
        return 0 if result["summary"]["pass_rate"] >= args.pass_threshold else 1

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
