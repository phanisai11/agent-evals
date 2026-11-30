"""Run tracing — per-case spans exported as JSONL.

Each case run produces one span:
  {"trace_id","case_id","span":"case","start","end","latency_ms",
   "input","actual","expected","score","passed","tags","error"}
"""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


@dataclass
class TraceSpan:
    trace_id: str
    case_id: str
    start: float
    end: float = 0.0
    latency_ms: float = 0.0
    input: Any = None
    actual: Any = None
    expected: Any = None
    score: Optional[float] = None
    passed: Optional[bool] = None
    tags: list[str] = field(default_factory=list)
    error: Optional[str] = None

    def finish(self, **kw) -> "TraceSpan":
        self.end = time.time()
        self.latency_ms = round((self.end - self.start) * 1000, 2)
        for k, v in kw.items():
            setattr(self, k, v)
        return self

    def to_dict(self) -> dict:
        return {
            "trace_id": self.trace_id, "case_id": self.case_id,
            "span": "case",
            "start": self.start, "end": self.end,
            "latency_ms": self.latency_ms,
            "input": self.input, "actual": self.actual,
            "expected": self.expected, "score": self.score,
            "passed": self.passed, "tags": self.tags,
            "error": self.error,
        }


class Tracer:
    """Collects spans for one eval run; exports JSONL."""

    def __init__(self, run_id: Optional[str] = None):
        self.run_id = run_id or uuid.uuid4().hex[:12]
        self.spans: list[TraceSpan] = []

    def begin(self, case_id: str, inp: Any,
              expected: Any = None, tags: Optional[list] = None) -> TraceSpan:
        span = TraceSpan(trace_id=self.run_id, case_id=case_id,
                         start=time.time(), input=inp, expected=expected,
                         tags=tags or [])
        self.spans.append(span)
        return span

    def export_jsonl(self, path: str | Path) -> int:
        with open(path, "w") as f:
            for s in self.spans:
                f.write(json.dumps(s.to_dict(), default=str) + "\n")
        return len(self.spans)
