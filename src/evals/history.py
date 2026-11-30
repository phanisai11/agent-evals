"""Run history + trend tracking.

history.jsonl: append-only log of run summaries —
  {"ts", "run_id", "dataset", "dataset_version", "n", "pass_rate",
   "mean_score", "pass_rate_ci95", "mean_score_ci95", "workers", "wall_ms"}

trend() renders an ASCII sparkline of pass_rate over recent runs.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

from .stats import run_stats

_SPARK = "▁▂▃▄▅▆▇█"


def record(run: dict, path: str | Path) -> dict:
    """Append a run summary to the history file; returns the entry."""
    entry = {
        "ts": time.time(), "run_id": run.get("run_id"),
        "dataset": run.get("dataset"),
        "dataset_version": run.get("dataset_version"),
        "n": run.get("summary", {}).get("n", len(run.get("results", []))),
        "pass_rate": run.get("summary", {}).get("pass_rate"),
        "mean_score": run.get("summary", {}).get("mean_score"),
        "workers": run.get("workers"),
        "wall_ms": run.get("wall_ms"),
    }
    stats = run_stats(run)
    entry["pass_rate_ci95"] = stats["pass_rate_ci95"]
    entry["mean_score_ci95"] = stats["mean_score_ci95"]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        f.write(json.dumps(entry) + "\n")
    return entry


def load(path: str | Path, dataset: Optional[str] = None,
         limit: int = 50) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    rows = [json.loads(l) for l in p.read_text().splitlines() if l.strip()]
    if dataset:
        rows = [r for r in rows if r.get("dataset") == dataset]
    return rows[-limit:]


def sparkline(values: list[float], width: int = 40) -> str:
    if not values:
        return "(no data)"
    lo, hi = min(values), max(values)
    if hi == lo:
        return _SPARK[3] * min(len(values), width)
    out = []
    step = max(1, len(values) // width)
    for v in values[::step][:width]:
        idx = int((v - lo) / (hi - lo) * (len(_SPARK) - 1))
        out.append(_SPARK[idx])
    return "".join(out)


def trend(path: str | Path, dataset: Optional[str] = None) -> str:
    rows = load(path, dataset)
    if not rows:
        return "no history yet"
    rates = [r["pass_rate"] for r in rows if r.get("pass_rate") is not None]
    lines = [f"{len(rows)} runs recorded"]
    if rates:
        lines.append(f"pass_rate trend: {sparkline(rates)}")
        lines.append(f"  latest={rates[-1]}  best={max(rates)}  "
                     f"worst={min(rates)}")
    lines.append(f"  last run: {rows[-1].get('dataset')} "
                 f"{rows[-1].get('run_id')} @ {rows[-1].get('ts')}")
    return "\n".join(lines)
