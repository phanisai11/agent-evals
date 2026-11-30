"""Prompt/version registry + A/B evaluation.

Mirrors LangSmith prompt hub + Braintrust versioned prompts: prompts are
named, versioned, immutable snapshots. `compare_versions` runs the same
dataset against multiple solve factories (each bound to a prompt version)
and produces a side-by-side table with stats.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Callable, Optional

from .cases import Dataset
from .runner import EvalRunner, SolveFn
from .stats import compare_stats

SolveFactory = Callable[[str], SolveFn]  # version -> solve


class PromptRegistry:
    def __init__(self, path: Optional[str | Path] = None):
        self.path = Path(path) if path else None
        self.prompts: dict[str, dict[str, dict]] = {}
        if self.path and self.path.exists():
            self.prompts = json.loads(self.path.read_text())

    def _save(self) -> None:
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.prompts, indent=2))

    def register(self, name: str, version: str, template: str,
                 metadata: Optional[dict] = None) -> dict:
        entry = {"template": template, "version": version,
                 "metadata": metadata or {}, "ts": time.time()}
        self.prompts.setdefault(name, {})[version] = entry
        self._save()
        return entry

    def get(self, name: str, version: Optional[str] = None) -> dict:
        versions = self.prompts.get(name, {})
        if not versions:
            raise KeyError(f"unknown prompt: {name}")
        if version is None:
            # latest by ts
            return max(versions.values(), key=lambda v: v["ts"])
        return versions[version]

    def versions(self, name: str) -> list[str]:
        return sorted(self.prompts.get(name, {}).keys())

    def list(self) -> list[dict]:
        return [{"name": n, "versions": sorted(v.keys()),
                 "latest": max(v.values(), key=lambda x: x["ts"])["version"]}
                for n, v in self.prompts.items()]


def compare_versions(dataset: Dataset,
                     factories: dict[str, SolveFn],
                     labels: Optional[dict[str, str]] = None,
                     workers: int = 1) -> dict:
    """Run dataset against multiple solve functions; compare pairwise.

    factories: {label: solve_fn}; labels default to factory keys.
    Returns per-label run summaries + pairwise McNemar vs first label.
    """
    runs = {}
    for label, solve in factories.items():
        runner = EvalRunner(solve, workers=workers)
        runs[label] = runner.run(dataset)
    order = list(factories.keys())
    baseline_label = order[0]
    pairs = {}
    for label in order[1:]:
        pairs[f"{baseline_label}→{label}"] = compare_stats(
            {"results": [{"case_id": r["case_id"],
                          "passed": r["passed"], "score": r["score"]}
                         for r in runs[baseline_label]["results"]]},
            runs[label])
    table = [{
        "label": label,
        "run_id": runs[label]["run_id"],
        "pass_rate": runs[label]["summary"]["pass_rate"],
        "mean_score": runs[label]["summary"]["mean_score"],
        "n": runs[label]["summary"]["n"],
    } for label in order]
    best = max(table, key=lambda r: (r["pass_rate"], r["mean_score"]))
    return {"dataset": dataset.name,
            "dataset_version": dataset.version,
            "baseline": baseline_label, "table": table,
            "pairwise": pairs, "best": best["label"], "runs": runs}


def compare_versions_report(cmp: dict) -> str:
    lines = [f"version compare — {cmp['dataset']} "
             f"v{cmp['dataset_version']} (baseline: {cmp['baseline']})"]
    for r in cmp["table"]:
        marker = " ◄ best" if r["label"] == cmp["best"] else ""
        lines.append(f"  {r['label']:<20} pass={r['pass_rate']} "
                     f"mean={r['mean_score']} n={r['n']}{marker}")
    for pair, stats in cmp["pairwise"].items():
        m = stats["mcnemar"]
        lines.append(f"  {pair}: regressions={stats['regressions']} "
                     f"improvements={stats['improvements']} "
                     f"p={m['p_value']} {'significant' if m['significant'] else 'ns'}")
    return "\n".join(lines)
