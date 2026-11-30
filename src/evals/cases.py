"""Dataset schema: eval cases, datasets, splits, validation, stats.

Case JSON:
  {"id": "tc-001", "input": {...}, "expected": {...},
   "metric": "exact|contains|regex|json|numeric|set|schema|trajectory|
              f1|judge|custom",
   "tags": ["regression", "edge"], "rubric": "...",
   "split": "dev|test", "timeout_s": 30, "expect_error": false}

Dataset JSON:
  {"name": "...", "version": 1, "cases": [...]}

JSONL datasets: one case object per line (same fields).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Optional

VALID_METRICS = {"exact", "contains", "regex", "json", "numeric",
                 "set", "schema", "trajectory", "f1", "judge", "custom",
                 "session"}
VALID_SPLITS = {"dev", "test"}


@dataclass
class EvalCase:
    id: str
    input: Any
    expected: Any
    metric: str = "exact"
    tags: list[str] = field(default_factory=list)
    rubric: Optional[str] = None
    split: str = "dev"
    timeout_s: float = 30.0
    expect_error: bool = False  # case passes iff solve() raises/times out
    pass_threshold: Optional[float] = None  # per-case override

    @classmethod
    def from_dict(cls, d: dict) -> "EvalCase":
        return cls(
            id=str(d["id"]),
            input=d.get("input"),
            expected=d.get("expected"),
            metric=d.get("metric", "exact"),
            tags=list(d.get("tags", [])),
            rubric=d.get("rubric"),
            split=d.get("split", "dev"),
            timeout_s=float(d.get("timeout_s", 30.0)),
            expect_error=bool(d.get("expect_error", False)),
            pass_threshold=(float(d["pass_threshold"])
                            if d.get("pass_threshold") is not None else None),
        )

    def to_dict(self) -> dict:
        return {"id": self.id, "input": self.input,
                "expected": self.expected, "metric": self.metric,
                "tags": self.tags, "rubric": self.rubric,
                "split": self.split, "timeout_s": self.timeout_s,
                "expect_error": self.expect_error,
                "pass_threshold": self.pass_threshold}


@dataclass
class Dataset:
    name: str
    version: int
    cases: list[EvalCase]

    @classmethod
    def from_dict(cls, d: dict) -> "Dataset":
        return cls(name=d.get("name", "unnamed"),
                   version=int(d.get("version", 1)),
                   cases=[EvalCase.from_dict(c) for c in d["cases"]])

    @classmethod
    def load(cls, path: str | Path) -> "Dataset":
        path = Path(path)
        if path.suffix == ".jsonl":
            cases = [EvalCase.from_dict(json.loads(line))
                     for line in path.read_text().splitlines()
                     if line.strip()]
            return cls(name=path.stem, version=1, cases=cases)
        return cls.from_dict(json.loads(path.read_text()))

    def by_tag(self, tag: str) -> list[EvalCase]:
        return [c for c in self.cases if tag in c.tags]

    def by_split(self, split: str) -> list[EvalCase]:
        return [c for c in self.cases if c.split == split]

    def stats(self) -> dict:
        tags: dict[str, int] = {}
        metrics: dict[str, int] = {}
        splits: dict[str, int] = {"dev": 0, "test": 0}
        for c in self.cases:
            for t in c.tags:
                tags[t] = tags.get(t, 0) + 1
            metrics[c.metric] = metrics.get(c.metric, 0) + 1
            splits[c.split] = splits.get(c.split, 0) + 1
        return {"name": self.name, "version": self.version,
                "n_cases": len(self.cases), "tags": tags,
                "metrics": metrics, "splits": splits,
                "expect_error": sum(1 for c in self.cases
                                    if c.expect_error)}


def validate_dataset(ds: Dataset) -> list[str]:
    """Return list of problems; empty means valid."""
    problems = []
    if not ds.cases:
        problems.append("dataset has no cases")
    seen = set()
    for c in ds.cases:
        if c.id in seen:
            problems.append(f"duplicate case id: {c.id}")
        seen.add(c.id)
        if c.metric not in VALID_METRICS:
            problems.append(f"{c.id}: unknown metric '{c.metric}'")
        if c.metric == "judge" and not c.rubric:
            problems.append(f"{c.id}: judge metric requires a rubric")
        if c.metric == "schema" and not isinstance(c.expected, dict):
            problems.append(f"{c.id}: schema metric expects a dict spec")
        if c.split not in VALID_SPLITS:
            problems.append(f"{c.id}: invalid split '{c.split}'")
        if c.metric == "session" and not (
                isinstance(c.input, dict) and c.input.get("turns")):
            problems.append(f"{c.id}: session metric requires "
                            "input.turns[]")
        if c.input is None and not c.expect_error:
            problems.append(f"{c.id}: missing input")
    return problems
