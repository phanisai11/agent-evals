# Workflow: eval-gated-change

Triggered when prompts, agents, models, tools, or datasets change.

## Steps

1. **Baseline first** (if not exists)
   ```bash
   PYTHONPATH=src python -m evals run <dataset> --baseline /tmp/eval-base.json
   ```

2. **Make the change** — prompt/model/tool/dataset edits.

3. **Verify**
   ```bash
   PYTHONPATH=src python -m pytest tests -q
   PYTHONPATH=src python -m evals run <dataset>
   PYTHONPATH=src python -m evals compare /tmp/eval-base.json <dataset>
   ```

4. **Decision**
   - `REGRESSION` → stop, investigate traced failures, do not proceed.
   - `NO_CHANGE`/`OK` → proceed; note pass_rate delta in the report.

5. **Report** — dataset+version, pass_rate before/after, verdict,
   any new failures with case IDs.
