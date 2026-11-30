"""CLI: python -m evals run|compare|list|trace"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .cases import Dataset
from .demo_systems import (judge_demo_dataset, math_dataset, math_solve,
                           triage_dataset, triage_solve)
from .judge import keyword_judge
from .report import (compare, compare_report, load_baseline, report,
                     save_baseline)
from .runner import EvalRunner
from .tracing import Tracer

_BUILTIN = {
    "triage": (triage_dataset, lambda i, c: triage_solve(i)),
    "math": (math_dataset, math_solve),
    "judge": (judge_demo_dataset,
              lambda i, c: {"answer": "Incident summary: SEV-1 outage "
                            "resolved; root cause was a bad deploy, fix "
                            "verified."}),
}


def _load_dataset(spec: str) -> tuple[Dataset, object]:
    """'builtin:name' or a path to dataset JSON + matching solve."""
    if spec.startswith("builtin:"):
        name = spec.split(":", 1)[1]
        ds_fn, solve = _BUILTIN[name]
        return ds_fn(), solve
    path = Path(spec)
    ds = Dataset.load(path)
    alias = {"triage-demo": "triage", "math-demo": "math",
             "judge-demo": "judge"}.get(ds.name)
    solve = _BUILTIN[alias][1] if alias else _BUILTIN["math"][1]
    return ds, solve


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="evals",
                                description="Agent eval harness")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run a dataset")
    r.add_argument("dataset", help="builtin:name or path to dataset JSON")
    r.add_argument("--tag", help="only run cases with this tag")
    r.add_argument("--baseline", type=Path,
                   help="save run snapshot as regression baseline")
    r.add_argument("--trace", type=Path,
                   help="export per-case spans as JSONL")
    r.add_argument("--json", action="store_true")
    r.add_argument("--pass-threshold", type=float, default=1.0)

    c = sub.add_parser("compare", help="diff a run vs a saved baseline")
    c.add_argument("baseline", type=Path)
    c.add_argument("dataset", help="builtin:name or dataset JSON to re-run")
    c.add_argument("--json", action="store_true")

    l = sub.add_parser("list", help="list builtin datasets")
    l.add_argument("--json", action="store_true")

    args = p.parse_args(argv)

    if args.cmd == "list":
        items = [{"name": k, "cases": len(fn().cases)}
                 for k, (fn, _) in _BUILTIN.items()]
        print(json.dumps(items, indent=2) if args.json else
              "\n".join(f"{i['name']}: {i['cases']} cases" for i in items))
        return 0

    ds, solve = _load_dataset(args.dataset)

    if args.cmd == "run":
        tracer = Tracer()
        runner = EvalRunner(solve, tracer=tracer,
                            pass_threshold=args.pass_threshold)
        result = runner.run(ds, tag=args.tag)
        if result["status"] != "completed":
            print(json.dumps(result, indent=2, default=str))
            return 1
        if args.trace:
            tracer.export_jsonl(args.trace)
        if args.baseline:
            save_baseline(result, args.baseline)
        if args.json:
            print(json.dumps(result, indent=2, default=str))
        else:
            print(report(result))
        return 0 if result["summary"]["pass_rate"] >= args.pass_threshold else 1

    # compare
    baseline = load_baseline(args.baseline)
    tracer = Tracer()
    runner = EvalRunner(solve, tracer=tracer)
    current = runner.run(ds)
    diff = compare(baseline, current)
    print(json.dumps(diff, indent=2) if args.json else
          compare_report(diff))
    return 0 if diff["verdict"] != "REGRESSION" else 1


if __name__ == "__main__":
    sys.exit(main())
