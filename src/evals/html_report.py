"""Self-contained HTML eval report — no external assets.

render_html(run) -> str : full report page (summary, by_tag, failures table)
render_compare_html(diff, baseline_label, current_label) -> str
"""
from __future__ import annotations

import html
import json

from .stats import run_stats

_CSS = """
body{font-family:-apple-system,monospace,sans-serif;margin:2rem;color:#1a1a1a}
h1{font-size:1.4rem} h2{font-size:1.05rem;margin-top:1.5rem}
table{border-collapse:collapse;width:100%;font-size:.85rem}
td,th{border:1px solid #ddd;padding:.3rem .5rem;text-align:left}
th{background:#f5f5f5}.pass{color:#0a7d2c}.fail{color:#b00020}
.mono{font-family:ui-monospace,monospace;font-size:.8rem}
.card{display:inline-block;border:1px solid #ddd;border-radius:8px;
padding:.8rem 1.2rem;margin:.3rem}
"""


def _esc(x) -> str:
    return html.escape(str(x))


def render_html(run: dict, stats: dict | None = None) -> str:
    stats = stats or run_stats(run)
    s = run.get("summary", {})
    rows = []
    for r in run.get("results", []):
        cls = "pass" if r["passed"] else "fail"
        mark = "✓" if r["passed"] else "✗"
        rows.append(
            f"<tr class='{cls}'><td>{mark}</td><td class='mono'>"
            f"{_esc(r['case_id'])}</td><td>{r['score']}</td>"
            f"<td>{r.get('latency_ms', 0):.1f}ms</td>"
            f"<td>{_esc(r.get('error') or r.get('judge_reason') or '')}</td></tr>")
    tags = "".join(f"<span class='card'><b>{_esc(t)}</b> {_esc(v)}</span>"
                   for t, v in (s.get("by_tag") or {}).items())
    return f"""<!doctype html><html><head><meta charset="utf-8">
<title>eval {_esc(run.get('run_id'))}</title><style>{_CSS}</style></head>
<body>
<h1>Eval report — {_esc(run.get('dataset'))} v{run.get('dataset_version')}</h1>
<p class="mono">run {_esc(run.get('run_id'))} · {_esc(run.get('tag_filter') or 'all cases')} · workers={run.get('workers', 1)} · wall={run.get('wall_ms', 0):.0f}ms</p>
<div>
<span class="card"><b>cases</b> {stats['n']}</span>
<span class="card"><b>pass_rate</b> {stats['pass_rate']}
  <small>CI95 [{stats['pass_rate_ci95'][0]}, {stats['pass_rate_ci95'][1]}]</small></span>
<span class="card"><b>mean_score</b> {stats['mean_score']}
  <small>CI95 [{stats['mean_score_ci95'][0]}, {stats['mean_score_ci95'][1]}]</small></span>
</div>
<h2>By tag</h2><div>{tags or '—'}</div>
<h2>Cases</h2>
<table><tr><th></th><th>case</th><th>score</th><th>latency</th><th>note</th></tr>
{''.join(rows)}
</table></body></html>"""


def render_compare_html(diff: dict) -> str:
    verdict_color = {"OK": "#0a7d2c", "NO_CHANGE": "#666",
                     "REGRESSION": "#b00020"}[diff["verdict"]]
    regs = "".join(
        f"<tr class='fail'><td class='mono'>{_esc(r['case_id'])}</td>"
        f"<td>{r['was']} → {r['now']}</td><td>{r['delta']:+.4f}</td></tr>"
        for r in diff.get("regressions", []))
    imps = "".join(
        f"<tr class='pass'><td class='mono'>{_esc(i['case_id'])}</td>"
        f"<td>{i['was']} → {i['now']}</td><td>{i['delta']:+.4f}</td></tr>"
        for i in diff.get("improvements", []))
    return f"""<!doctype html><html><head><meta charset="utf-8">
<title>eval compare</title><style>{_CSS}</style></head><body>
<h1>Regression compare</h1>
<p style="color:{verdict_color};font-weight:bold;font-size:1.2rem">
{_esc(diff['verdict'])}</p>
<p class="mono">{_esc(diff.get('baseline_run'))} → {_esc(diff.get('current_run'))}
· pass_rate {diff['pass_rate']['baseline']} → {diff['pass_rate']['current']}
({diff['pass_rate']['delta']:+.4f})</p>
<h2>Regressions</h2>
<table><tr><th>case</th><th>score</th><th>delta</th></tr>{regs or '<tr><td colspan=3>none</td></tr>'}</table>
<h2>Improvements</h2>
<table><tr><th>case</th><th>score</th><th>delta</th></tr>{imps or '<tr><td colspan=3>none</td></tr>'}</table>
</body></html>"""
