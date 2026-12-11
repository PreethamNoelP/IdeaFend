# Evaluation harness

Tests whether the 14-agent workflow makes better decisions than one agent or a three-agent panel.
Design and rationale: [docs/evaluation-design.md](../docs/evaluation-design.md). No benchmark results exist yet.

| Step | Command |
| --- | --- |
| Offline tests (no model calls) | `python eval/harness/test_harness.py` |
| Check the dataset | `python eval/harness/validate_dataset.py` |
| Preview a run's command | `python eval/harness/run.py --idea P1 --condition B --track frozen --dry-run --allow-unready` |
| Smoke run (synthetic item, never scored) | `python eval/harness/run.py --dataset eval/harness/fixtures --idea smoke --condition A --track frozen --allow-unready --budget 3` |
| One scored run | `python eval/harness/run.py --idea P1 --condition C --track frozen --rep 1` |
| Metrics for all runs | `python eval/harness/auto_metrics.py` |
| Blind memos for raters | `python eval/harness/blind.py --rep 1 --track frozen` |
| Analyse | `python eval/harness/analyze.py` (or `--exploratory`) |

Each run is a fresh scratch project under `eval/runs/` (gitignored) and loads the idea-lab plugin, so every condition
gets the same web and file guards and the same fetch cap. Only user settings are skipped (`--setting-sources project`)
and no MCP servers are loaded, so your own plugins and connectors do not leak into a run.

Before any scored run: every item in `eval/dataset/` must reach `"status": "ready"` (people source the facts, traps,
competitors and a 15+ document pack; see the validator's docstring), and `eval/PREREG.md` must be filled in,
marked registered and committed. Runs on unready items, quick mode or the fixture are recorded as `scored: false`.

Ratings go in `eval/ratings/ratings.csv` (`rater_id,blind_id,dimension,score`) and `eval/ratings/pairs.csv`
(`rater_id,idea,winner_blind_id,loser_blind_id`), using the rubric in design §4.2.
