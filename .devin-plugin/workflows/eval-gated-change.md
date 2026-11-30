# Workflow: eval-gated-change

Triggered when prompts, agents, models, tools, or datasets change.

## Steps

1. **Baseline first** (skip if fresh baseline exists for this dataset
   version)
   ```bash
   PYTHONPATH=src python -m evals run <dataset> --split test \
       --baseline /tmp/eval-base.json --workers 8
   ```

2. **Make the change** — prompt/model/tool/dataset edits.

3. **Verify**
   ```bash
   PYTHONPATH=src python -m pytest tests -q
   PYTHONPATH=src python -m evals run <dataset> --split test --workers 8
   PYTHONPATH=src python -m evals compare /tmp/eval-base.json <dataset> \
       --workers 8 --html /tmp/eval-diff.html
   ```

4. **Decision**
   - `REGRESSION` → stop. Read `regressions[]` + traces; do not proceed.
   - `NO_CHANGE`/`OK` → proceed; record pass_rate delta + mcnemar p-value.
   - Check `pass_rate_ci95` — if CIs overlap heavily, note low confidence.

5. **Report** — dataset+version, pass_rate before/after with CIs,
   verdict, mcnemar significance, new failures with case IDs, HTML path.
