"""Human annotation + judge calibration.

Production eval platforms (LangSmith, Braintrust, AWS calibrated evals)
require judge↔human agreement measurement before trusting automated
scores. This module provides:

- label files: JSONL {"case_id", "label", "annotator", "ts"}
- agreement metrics: percent agreement, Cohen's kappa, confusion matrix
- calibration: judge labels vs human labels on a golden set
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, Optional


def load_labels(path: str | Path) -> dict[str, dict[str, Any]]:
    """Load JSONL labels → {case_id: {label, annotator, ts}}.
    Multiple annotators per case: last write wins per annotator key
    'case_id|annotator'; use consensus_labels() to collapse."""
    out: dict[str, dict[str, Any]] = {}
    for line in Path(path).read_text().splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        key = f"{d['case_id']}|{d.get('annotator', 'anon')}"
        out[key] = {"case_id": d["case_id"], "label": d["label"],
                    "annotator": d.get("annotator", "anon"),
                    "ts": d.get("ts")}
    return out


def consensus_labels(labels: dict[str, dict]) -> dict[str, Any]:
    """Collapse per-annotator labels to majority vote per case_id."""
    by_case: dict[str, list] = {}
    for v in labels.values():
        by_case.setdefault(v["case_id"], []).append(v["label"])
    out = {}
    for cid, labs in by_case.items():
        counts = Counter(labs)
        top = counts.most_common()
        # tie → ambiguous marker
        out[cid] = top[0][0] if len(top) == 1 or top[0][1] > top[1][1] \
            else "AMBIGUOUS"
    return out


def labels_from_run(run: dict, positive_label: str = "pass") -> dict[str, Any]:
    """Derive per-case labels from an eval run (pass/fail)."""
    return {r["case_id"]: (positive_label if r["passed"] else "fail")
            for r in run.get("results", [])}


def percent_agreement(a: dict[str, Any], b: dict[str, Any]) -> float:
    shared = set(a) & set(b)
    if not shared:
        return 0.0
    return sum(1 for k in shared if a[k] == b[k]) / len(shared)


def cohens_kappa(a: dict[str, Any], b: dict[str, Any]) -> dict:
    """Cohen's kappa for categorical labels on shared case IDs."""
    shared = sorted(set(a) & set(b))
    n = len(shared)
    if n == 0:
        return {"kappa": 0.0, "n": 0, "agreement": 0.0}
    agree = sum(1 for k in shared if a[k] == b[k])
    po = agree / n
    ca, cb = Counter(a[k] for k in shared), Counter(b[k] for k in shared)
    labels = set(ca) | set(cb)
    pe = sum((ca.get(l, 0) / n) * (cb.get(l, 0) / n) for l in labels)
    kappa = (po - pe) / (1 - pe) if pe < 1 else 1.0
    return {"kappa": round(kappa, 4), "n": n,
            "agreement": round(po, 4),
            "po": round(po, 4), "pe": round(pe, 4)}


def confusion_matrix(a: dict[str, Any], b: dict[str, Any]) -> dict:
    """Matrix[a_label][b_label] = count over shared cases."""
    shared = set(a) & set(b)
    m: dict[str, dict[str, int]] = {}
    for k in shared:
        m.setdefault(str(a[k]), {})
        m[str(a[k])][str(b[k])] = m[str(a[k])].get(str(b[k]), 0) + 1
    return m


def calibrate(judge_labels: dict[str, Any],
              human_labels: dict[str, Any]) -> dict:
    """Judge-vs-human calibration report on shared cases."""
    shared = sorted(set(judge_labels) & set(human_labels))
    disagreements = [{"case_id": k, "judge": judge_labels[k],
                      "human": human_labels[k]}
                     for k in shared if judge_labels[k] != human_labels[k]]
    kap = cohens_kappa(judge_labels, human_labels)
    return {
        "shared": len(shared),
        "agreement": percent_agreement(judge_labels, human_labels),
        "kappa": kap["kappa"],
        "disagreements": disagreements,
        "confusion": confusion_matrix(judge_labels, human_labels),
        "verdict": ("CALIBRATED" if kap["kappa"] >= 0.8
                    else "MARGINAL" if kap["kappa"] >= 0.6
                    else "UNCALIBRATED"),
    }
