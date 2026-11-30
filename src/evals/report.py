"""Reporting + regression diffing.

report(result)        — human-readable summary
save/load baseline    — JSON snapshot of a run's per-case scores
compare(baseline, run)— regression report: score deltas, new failures,
                        fixed cases, pass-rate trend
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from .metrics import aggregate


def report(run: dict) -> str:
    s = run.get("summary", {})
    lines = [
        f"eval run {run.get('run_id')} — {run.get('dataset')} "
        f"v{run.get('dataset_version')}"
        + (f" [tag={run['tag_filter']}]" if run.get("tag_filter") else ""),
        f"  cases: {s.get('n')}   pass_rate: {s.get('pass_rate')}   "
        f"mean_score: {s.get('mean_score')}",
    ]
    if s.get("by_tag"):
        tags = ", ".join(f"{t}={v}" for t, v in s["by_tag"].items())
        lines.append(f"  by_tag: {tags}")
    failures = [r for r in run.get("results", []) if not r["passed"]]
    if failures:
        lines.append(f"  failures ({len(failures)}):")
        for r in failures:
            why = r.get("error") or f"score={r['score']}"
            lines.append(f"    ✗ {r['case_id']}: {why}")
    return "\n".join(lines)


def baseline_snapshot(run: dict) -> dict:
    """Minimal snapshot for regression comparison."""
    return {
        "dataset": run.get("dataset"),
        "dataset_version": run.get("dataset_version"),
        "run_id": run.get("run_id"),
        "cases": {r["case_id"]: {"score": r["score"], "passed": r["passed"]}
                  for r in run.get("results", [])},
        "summary": run.get("summary", {}),
    }


def save_baseline(run: dict, path: str | Path) -> None:
    Path(path).write_text(json.dumps(baseline_snapshot(run), indent=2))


def load_baseline(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


def compare(baseline: dict, run: dict) -> dict:
    """Regression diff: baseline snapshot vs new run."""
    old = baseline.get("cases", {})
    new = {r["case_id"]: r for r in run.get("results", [])}
    regressions, improvements, unchanged = [], [], []
    for cid, oldc in old.items():
        newc = new.get(cid)
        if newc is None:
            continue
        d = round(newc["score"] - oldc["score"], 4)
        if d < 0:
            regressions.append({"case_id": cid, "delta": d,
                                "was": oldc["score"], "now": newc["score"]})
        elif d > 0:
            improvements.append({"case_id": cid, "delta": d,
                                 "was": oldc["score"], "now": newc["score"]})
        else:
            unchanged.append(cid)
    new_failures = [cid for cid, c in new.items()
                    if not c["passed"] and old.get(cid, {}).get("passed")]
    old_pass = baseline.get("summary", {}).get("pass_rate", 0.0)
    new_pass = run.get("summary", {}).get("pass_rate", 0.0)
    from .stats import compare_stats
    paired = compare_stats(
        {"results": [{"case_id": cid, **old[cid]} for cid in old]},
        run) if old else None
    return {
        "baseline_run": baseline.get("run_id"),
        "current_run": run.get("run_id"),
        "pass_rate": {"baseline": old_pass, "current": new_pass,
                      "delta": round(new_pass - old_pass, 4)},
        "regressions": sorted(regressions, key=lambda x: x["delta"]),
        "improvements": improvements,
        "new_failures": new_failures,
        "unchanged": len(unchanged),
        "paired": paired,
        "verdict": ("REGRESSION" if regressions or new_failures
                    else "OK" if improvements else "NO_CHANGE"),
    }


def compare_report(diff: dict) -> str:
    lines = [
        f"compare {diff['baseline_run']} → {diff['current_run']}: "
        f"{diff['verdict']}",
        f"  pass_rate {diff['pass_rate']['baseline']} → "
        f"{diff['pass_rate']['current']} "
        f"({diff['pass_rate']['delta']:+.4f})",
    ]
    paired = diff.get("paired")
    if paired and paired.get("mcnemar"):
        m = paired["mcnemar"]
        sig = "significant" if m["significant"] else "not significant"
        lines.append(f"  mcnemar: b={m['b']} c={m['c']} "
                     f"chi2={m['chi2']} p={m['p_value']} ({sig})")
    for r in diff["regressions"][:10]:
        lines.append(f"  ▼ {r['case_id']}: {r['was']} → {r['now']} "
                     f"({r['delta']:+.4f})")
    for c in diff["new_failures"][:10]:
        lines.append(f"  ✗ newly failing: {c}")
    for i in diff["improvements"][:10]:
        lines.append(f"  ▲ {i['case_id']}: {i['was']} → {i['now']} "
                     f"({i['delta']:+.4f})")
    return "\n".join(lines)
