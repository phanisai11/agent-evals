"""Dataset schema: eval cases, datasets, validation.

Case JSON:
  {"id": "tc-001", "input": {...}, "expected": {...},
   "metric": "exact|contains|regex|json|numeric|set|judge",
   "tags": ["regression", "edge"], "rubric": "optional judge rubric"}

Dataset JSON:
  {"name": "...", "version": 1, "cases": [...]}
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

VALID_METRICS = {"exact", "contains", "regex", "json", "numeric",
                 "set", "judge", "custom"}


@dataclass
class EvalCase:
    id: str
    input: Any
    expected: Any
    metric: str = "exact"
    tags: list[str] = field(default_factory=list)
    rubric: Optional[str] = None
    timeout_s: float = 30.0
    expect_error: bool = False  # case passes iff solve() raises/times out

    @classmethod
    def from_dict(cls, d: dict) -> "EvalCase":
        return cls(
            id=str(d["id"]),
            input=d.get("input"),
            expected=d.get("expected"),
            metric=d.get("metric", "exact"),
            tags=list(d.get("tags", [])),
            rubric=d.get("rubric"),
            timeout_s=float(d.get("timeout_s", 30.0)),
            expect_error=bool(d.get("expect_error", False)),
        )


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
        return cls.from_dict(json.loads(Path(path).read_text()))

    def by_tag(self, tag: str) -> list[EvalCase]:
        return [c for c in self.cases if tag in c.tags]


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
        if c.input is None and not c.expect_error:
            problems.append(f"{c.id}: missing input")
    return problems
