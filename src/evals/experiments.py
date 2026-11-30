"""Experiments — named run groups for versioned comparison.

Mirrors LangSmith "experiments" and prompt-version A/B flows: each
experiment pins a dataset (name+version) and accumulates runs tagged
with a config label (prompt version, model, code sha). `compare`
renders the multi-run table.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

from .report import baseline_snapshot
from .stats import run_stats


class ExperimentStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.data = {"experiments": {}}
        if self.path.exists():
            self.data = json.loads(self.path.read_text())

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2))

    def create(self, name: str, dataset: str, dataset_version: int,
               config: Optional[dict] = None) -> dict:
        if name in self.data["experiments"]:
            raise ValueError(f"experiment exists: {name}")
        exp = {"name": name, "dataset": dataset,
               "dataset_version": dataset_version,
               "config": config or {}, "runs": [], "created": time.time()}
        self.data["experiments"][name] = exp
        self._save()
        return exp

    def record_run(self, name: str, run: dict,
                   label: Optional[str] = None) -> dict:
        exp = self.data["experiments"].get(name)
        if exp is None:
            raise KeyError(f"unknown experiment: {name}")
        entry = {"run_id": run.get("run_id"), "label": label,
                 "ts": time.time(), "summary": run.get("summary", {}),
                 "snapshot": baseline_snapshot(run)}
        exp["runs"].append(entry)
        self._save()
        return entry

    def get(self, name: str) -> dict:
        return self.data["experiments"][name]

    def list(self) -> list[dict]:
        return [{"name": k, "dataset": v["dataset"],
                 "dataset_version": v["dataset_version"],
                 "n_runs": len(v["runs"]),
                 "config": v["config"]}
                for k, v in self.data["experiments"].items()]

    def compare(self, name: str) -> dict:
        """Side-by-side run comparison within an experiment."""
        exp = self.get(name)
        rows = []
        for r in exp["runs"]:
            snap = r["snapshot"]
            stats = run_stats({"results": [
                {"case_id": cid, **v}
                for cid, v in snap.get("cases", {}).items()]})
            rows.append({
                "label": r.get("label") or r["run_id"],
                "run_id": r["run_id"], "ts": r["ts"],
                "pass_rate": stats["pass_rate"],
                "pass_rate_ci95": stats["pass_rate_ci95"],
                "mean_score": stats["mean_score"],
                "n": stats["n"],
            })
        # best = highest pass_rate (ties → higher mean_score)
        best = max(rows, key=lambda r: (r["pass_rate"], r["mean_score"]),
                   default=None)
        return {"experiment": name, "dataset": exp["dataset"],
                "dataset_version": exp["dataset_version"],
                "config": exp["config"], "runs": rows,
                "best": best["label"] if best else None}

    @staticmethod
    def compare_report(cmp: dict) -> str:
        lines = [f"experiment {cmp['experiment']} "
                 f"({cmp['dataset']} v{cmp['dataset_version']})"]
        if cmp.get("config"):
            lines.append(f"  config: {cmp['config']}")
        for r in cmp["runs"]:
            marker = " ◄ best" if r["label"] == cmp.get("best") else ""
            lines.append(
                f"  {r['label']:<24} pass={r['pass_rate']} "
                f"CI95[{r['pass_rate_ci95'][0]},{r['pass_rate_ci95'][1]}] "
                f"mean={r['mean_score']} n={r['n']}{marker}")
        return "\n".join(lines)
