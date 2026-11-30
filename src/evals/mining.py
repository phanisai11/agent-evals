"""Regression mining — the dataset flywheel.

Production platforms (LangSmith "add trace to dataset", Braintrust
production→dataset) convert live failures into permanent test cases.
`mine_from_dataset_run` joins run results back to their source dataset
cases and emits candidate EvalCase dicts for failures (and optionally
low scorers), tagged `mined`, split=dev.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

from .cases import Dataset


def mine_from_dataset_run(dataset: Dataset, run: dict,
                          include_low_score: bool = False,
                          score_floor: float = 0.5) -> list[dict]:
    """Candidate cases from failed/low-scoring results.

    - passed=False → always mined
    - include_low_score → also mine passed cases with score < score_floor
    Output cases keep the original spec verbatim (input/expected/metric/
    rubric/thresholds) plus provenance under `mined_from`.
    """
    by_id = {c.id: c for c in dataset.cases}
    out, seen = [], set()
    for r in run.get("results", []):
        low = include_low_score and r["score"] < score_floor
        if r["passed"] and not low:
            continue
        case = by_id.get(r["case_id"])
        if case is None or case.id in seen:
            continue
        seen.add(case.id)
        out.append({
            "id": f"mined-{case.id}",
            "input": case.input, "expected": case.expected,
            "metric": case.metric,
            "tags": case.tags + ["mined"],
            "split": "dev", "rubric": case.rubric,
            "timeout_s": case.timeout_s,
            "expect_error": case.expect_error,
            "pass_threshold": case.pass_threshold,
            "mined_from": {"run_id": run.get("run_id"),
                           "score": r.get("score"),
                           "error": r.get("error"), "ts": time.time()},
        })
    return out


def export_candidates(cases: list[dict], path: str | Path) -> int:
    """Write mined cases as a JSONL dataset file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        for c in cases:
            f.write(json.dumps(c, default=str) + "\n")
    return len(cases)
