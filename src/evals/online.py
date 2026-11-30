"""Online/production evaluation — score live traffic samples.

Mirrors LangSmith "online evaluators" and AWS calibrated-agent-evaluation:
production traces are sampled at a rate, scored asynchronously against
metrics/judges, and rolling windows are checked for drift vs a baseline.

Trace format (what the production system emits per interaction):
  {"id": "...", "input": {...}, "actual": <system output>,
   "expected"?: <optional reference>, "metric"?: "...", "tags"?: [...]}

The online evaluator does NOT re-run the system — it scores recorded
outputs, which is how production eval works (you can't re-ask prod).
"""
from __future__ import annotations

import json
import random
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable, Optional

from .drift import detect_drift
from .judge import JudgeFn, keyword_judge
from .metrics import METRICS, score_case
from .cases import EvalCase


class OnlineEvaluator:
    def __init__(self, judge: Optional[JudgeFn] = None,
                 sample_rate: float = 0.1, window: int = 200,
                 drift_psi: float = 0.25, seed: int = 42,
                 state_path: Optional[str | Path] = None):
        self.judge = judge or keyword_judge
        self.sample_rate = sample_rate
        self.window = window
        self.drift_psi = drift_psi
        self.rng = random.Random(seed)
        self.state_path = Path(state_path) if state_path else None
        self.scores: deque[float] = deque(maxlen=window)
        self.baseline_scores: deque[float] = deque(maxlen=window)
        self.records: list[dict] = []
        self.alerts: list[dict] = []
        self._in_baseline = True
        self.seen = 0
        if self.state_path and self.state_path.exists():
            self._load()

    # -- ingestion ---------------------------------------------------------
    def should_sample(self) -> bool:
        return self.rng.random() < self.sample_rate

    def ingest(self, trace: dict) -> Optional[dict]:
        """Score one production trace. Returns score record or None if
        not sampled."""
        self.seen += 1
        if not self.should_sample():
            return None
        case = EvalCase(
            id=str(trace.get("id", f"t-{self.seen}")),
            input=trace.get("input"),
            expected=trace.get("expected"),
            metric=trace.get("metric", "exact"),
            tags=list(trace.get("tags", [])),
            rubric=trace.get("rubric"),
            timeout_s=trace.get("timeout_s", 30.0),
            expect_error=bool(trace.get("expect_error", False)),
        )
        actual = trace.get("actual")
        error = None
        score = 0.0
        try:
            if case.metric == "judge":
                j = self.judge(case.rubric or "", case.input,
                               actual, case.expected)
                score = float(j.get("score", 0.0))
            else:
                score = score_case(case, actual)
        except Exception as e:  # noqa: BLE001
            error = f"{type(e).__name__}: {e}"
        rec = {"ts": time.time(), "case_id": case.id, "score": score,
               "passed": score >= 1.0, "error": error,
               "metric": case.metric, "tags": case.tags}
        self.records.append(rec)
        self.scores.append(score)
        if self._in_baseline and len(self.baseline_scores) < self.window // 2:
            self.baseline_scores.append(score)
        elif self._in_baseline:
            self._in_baseline = False
        self._maybe_alert(rec)
        if self.state_path:
            self._save()
        return rec

    def seal_baseline(self) -> None:
        """Freeze current window as the drift baseline."""
        self.baseline_scores = deque(self.scores, maxlen=self.window)
        self._in_baseline = False

    # -- drift + alerts ------------------------------------------------------
    def _maybe_alert(self, rec: dict) -> None:
        if len(self.baseline_scores) < 20 or len(self.scores) < 20:
            return
        drift = detect_drift(list(self.baseline_scores),
                             list(self.scores),
                             min_n=15, psi_threshold=self.drift_psi)
        if drift["drift"]:
            alert = {"ts": time.time(), "kind": "drift",
                     "case_id": rec["case_id"], **drift}
            self.alerts.append(alert)

    def status(self) -> dict:
        recent = list(self.scores)[-50:]
        mean = sum(recent) / len(recent) if recent else 0.0
        return {
            "seen": self.seen, "sampled": len(self.records),
            "window_scores": len(self.scores),
            "baseline_scores": len(self.baseline_scores),
            "recent_mean": round(mean, 4),
            "alerts": len(self.alerts),
        }

    # -- persistence ---------------------------------------------------------
    def _save(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.state_path, "w") as f:
            json.dump({
                "seen": self.seen,
                "scores": list(self.scores),
                "baseline": list(self.baseline_scores),
                "in_baseline": self._in_baseline,
                "records": self.records[-500:],
                "alerts": self.alerts[-100:],
            }, f)

    def _load(self) -> None:
        d = json.loads(self.state_path.read_text())
        self.seen = d.get("seen", 0)
        self.scores = deque(d.get("scores", []), maxlen=self.window)
        self.baseline_scores = deque(d.get("baseline", []),
                                     maxlen=self.window)
        self._in_baseline = d.get("in_baseline", False)
        self.records = d.get("records", [])
        self.alerts = d.get("alerts", [])
