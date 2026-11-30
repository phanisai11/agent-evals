"""HTTP API for the eval harness — stdlib server, OpenAPI 3 documented.

Endpoints (all JSON):
  GET  /healthz
  GET  /openapi.json
  GET  /v1/datasets                     — builtin datasets + stats
  POST /v1/run                          — {dataset|cases, tag?, split?,
                                          workers?, pass_threshold?}
  POST /v1/compare                      — {baseline, dataset}
  POST /v1/online/ingest                — {trace} → score record
  GET  /v1/online/status                — evaluator status + alerts
  POST /v1/labels                       — {case_id,label,annotator}
  GET  /v1/calibrate                    — ?labels=path → judge↔human
  GET  /v1/experiments                  — list experiments
  POST /v1/experiments/{name}/runs      — {run: <result json>} record
  GET  /v1/experiments/{name}/compare   — multi-run table

Run: `python -m evals serve --port 8080`
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse, parse_qs

from .cases import Dataset, EvalCase
from .demo_systems import (judge_demo_dataset, math_dataset, math_solve,
                           projection_solve, session_dataset, session_solve,
                           trajectory_dataset, triage_dataset,
                           triage_solve)
from .experiments import ExperimentStore
from .judge import keyword_judge
from .online import OnlineEvaluator
from .report import compare, compare_report
from .runner import EvalRunner
from .annotations import calibrate, consensus_labels, load_labels, \
    labels_from_run

_BUILTIN = {
    "triage": (triage_dataset, lambda i, c: triage_solve(i)),
    "math": (math_dataset, math_solve),
    "judge": (judge_demo_dataset,
              lambda i, c: {"answer": "Incident summary: SEV-1 outage "
                            "resolved; root cause was a bad deploy, fix "
                            "verified."}),
    "trajectory": (trajectory_dataset, projection_solve),
    "session": (session_dataset, session_solve),
}
_NAME2KEY = {"triage-demo": "triage", "math-demo": "math",
             "judge-demo": "judge", "trajectory-demo": "trajectory",
             "session-demo": "session"}


def resolve_dataset(spec: Any):
    """'builtin:name', dataset dict, or list of case dicts → (Dataset, solve)."""
    if isinstance(spec, dict) and "cases" in spec:
        ds = Dataset.from_dict(spec)
    elif isinstance(spec, list):
        ds = Dataset(name="inline", version=1,
                     cases=[EvalCase.from_dict(c) for c in spec])
    elif isinstance(spec, str) and spec.startswith("builtin:"):
        name = spec.split(":", 1)[1]
        return _BUILTIN[name][0](), _BUILTIN[name][1]
    elif isinstance(spec, str):
        path = Path(spec)
        if path.exists():
            ds = Dataset.load(path)
        else:
            raise ValueError(f"dataset not found: {spec}")
    else:
        raise ValueError("dataset must be builtin:name, path, dict, or list")
    key = ds.name if ds.name in _BUILTIN else _NAME2KEY.get(ds.name)
    solve = _BUILTIN[key][1] if key else _BUILTIN["math"][1]
    return ds, solve


OPENAPI_SPEC = {
    "openapi": "3.0.3",
    "info": {"title": "agent-evals API", "version": "4.0.0",
             "description": "Evaluation harness: datasets, metrics, "
                            "judges, online scoring, experiments."},
    "paths": {
        "/healthz": {"get": {"summary": "Health check",
                             "responses": {"200": {"description": "ok"}}}},
        "/openapi.json": {"get": {"summary": "This spec"}},
        "/v1/datasets": {"get": {"summary": "List builtin datasets",
                                  "responses": {"200": {"description":
                                      "dataset stats array"}}}},
        "/v1/run": {"post": {"summary": "Run a dataset",
            "requestBody": {"content": {"application/json": {"schema": {
                "type": "object",
                "properties": {
                    "dataset": {}, "tag": {"type": "string"},
                    "split": {"enum": ["dev", "test"]},
                    "workers": {"type": "integer"},
                    "pass_threshold": {"type": "number"},
                    "judge": {"enum": ["keyword", "mock"]}}}}}},
            "responses": {"200": {"description": "run result"}}}},
        "/v1/compare": {"post": {"summary": "Compare run vs baseline",
            "responses": {"200": {"description": "diff"}}}},
        "/v1/online/ingest": {"post": {"summary": "Score a production trace",
            "responses": {"200": {"description": "score record|null"}}}},
        "/v1/online/status": {"get": {"summary": "Online evaluator status"}},
        "/v1/labels": {"post": {"summary": "Submit human label",
            "responses": {"200": {"description": "stored"}}}},
        "/v1/calibrate": {"get": {"summary": "Judge↔human calibration",
            "parameters": [{"name": "labels", "in": "query",
                            "required": True, "schema": {"type": "string"}}],
            "responses": {"200": {"description": "calibration report"}}}},
        "/v1/experiments": {"get": {"summary": "List experiments"},
            "post": {"summary": "Create experiment",
                     "requestBody": {"content": {"application/json":
                         {"schema": {"type": "object", "properties": {
                             "name": {"type": "string"},
                             "dataset": {},
                             "dataset_version": {"type": "integer"},
                             "config": {"type": "object"}}}}}}}},
        "/v1/experiments/{name}/runs": {"post": {"summary": "Record a run"}},
        "/v1/experiments/{name}/compare": {"get": {"summary": "Compare runs"}},
    },
}


class EvalAPI:
    """Holds shared state (online evaluator, experiment store, labels)."""

    def __init__(self, state_dir: str | Path = "api-state",
                 sample_rate: float = 0.1):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.online = OnlineEvaluator(
            sample_rate=sample_rate,
            state_path=self.state_dir / "online-state.json")
        self.experiments = ExperimentStore(self.state_dir / "experiments.json")
        self.labels_path = self.state_dir / "labels.jsonl"

    def datasets(self) -> list[dict]:
        return [{"name": k, "cases": len(fn().cases),
                 "stats": fn().stats()}
                for k, (fn, _) in _BUILTIN.items()]

    def run(self, body: dict) -> dict:
        ds, solve = resolve_dataset(body.get("dataset"))
        runner = EvalRunner(
            solve, judge=keyword_judge, workers=body.get("workers", 1),
            pass_threshold=body.get("pass_threshold", 1.0))
        return runner.run(ds, tag=body.get("tag"),
                          split=body.get("split"))

    def compare(self, body: dict) -> dict:
        ds, solve = resolve_dataset(body.get("dataset"))
        baseline = body.get("baseline")
        if isinstance(baseline, str) and Path(baseline).exists():
            from .report import load_baseline
            baseline = load_baseline(baseline)
        runner = EvalRunner(solve)
        current = runner.run(ds)
        return compare(baseline, current)

    def ingest(self, trace: dict) -> Optional[dict]:
        return self.online.ingest(trace)

    def add_label(self, body: dict) -> dict:
        import time
        rec = {"case_id": body["case_id"], "label": body["label"],
               "annotator": body.get("annotator", "anon"),
               "ts": body.get("ts", time.time())}
        with open(self.labels_path, "a") as f:
            f.write(json.dumps(rec) + "\n")
        return rec

    def calibrate(self, labels_path: Optional[str] = None,
                  dataset_spec: Optional[str] = None) -> dict:
        labels_path = labels_path or str(self.labels_path)
        human = consensus_labels(load_labels(labels_path))
        if dataset_spec:
            ds, solve = resolve_dataset(dataset_spec)
            jrun = EvalRunner(solve).run(ds)
            judge_labels = labels_from_run(jrun)
        else:
            judge_labels = {}
        return calibrate(judge_labels, human)


def make_handler(api: EvalAPI):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, obj: Any) -> None:
            body = json.dumps(obj, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length", 0))
            if not n:
                return {}
            return json.loads(self.rfile.read(n) or b"{}")

        def log_message(self, *a):  # quiet
            pass

        def do_GET(self):
            u = urlparse(self.path)
            path, qs = u.path, parse_qs(u.query)
            try:
                if path == "/healthz":
                    return self._send(200, {"ok": True})
                if path == "/openapi.json":
                    return self._send(200, OPENAPI_SPEC)
                if path == "/v1/datasets":
                    return self._send(200, api.datasets())
                if path == "/v1/online/status":
                    return self._send(200, api.online.status())
                if path == "/v1/calibrate":
                    return self._send(200, api.calibrate(
                        labels_path=qs.get("labels", [None])[0],
                        dataset_spec=qs.get("dataset", [None])[0]))
                if path == "/v1/experiments":
                    return self._send(200, api.experiments.list())
                if path.startswith("/v1/experiments/") and \
                        path.endswith("/compare"):
                    name = path.split("/")[3]
                    return self._send(200, api.experiments.compare(name))
                return self._send(404, {"error": "not found"})
            except Exception as e:  # noqa: BLE001
                return self._send(500, {"error": f"{type(e).__name__}: {e}"})

        def do_POST(self):
            u = urlparse(self.path)
            path = u.path
            try:
                body = self._body()
                if path == "/v1/run":
                    return self._send(200, api.run(body))
                if path == "/v1/compare":
                    return self._send(200, api.compare(body))
                if path == "/v1/online/ingest":
                    return self._send(200, api.ingest(body))
                if path == "/v1/labels":
                    return self._send(200, api.add_label(body))
                if path == "/v1/experiments":
                    exp = api.experiments.create(
                        body["name"], body.get("dataset", "inline"),
                        int(body.get("dataset_version", 1)),
                        body.get("config"))
                    return self._send(200, {"created": exp["name"]})
                if path.startswith("/v1/experiments/") and \
                        path.endswith("/runs"):
                    name = path.split("/")[3]
                    run = body.get("run", body)
                    return self._send(200, api.experiments.record_run(
                        name, run, body.get("label")))
                return self._send(404, {"error": "not found"})
            except Exception as e:  # noqa: BLE001
                return self._send(500, {"error": f"{type(e).__name__}: {e}"})

    return Handler


def serve(host: str = "127.0.0.1", port: int = 8080,
          state_dir: str = "api-state",
          sample_rate: float = 0.1) -> ThreadingHTTPServer:
    api = EvalAPI(state_dir=state_dir, sample_rate=sample_rate)
    server = ThreadingHTTPServer((host, port), make_handler(api))
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server
