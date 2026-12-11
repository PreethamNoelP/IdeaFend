# Changelog

## 1.1.0

**Changed (may block existing workflows):** the Stop-hook gate now checks content as well as structure.
- `decision.md` needs one verdict, at least one labelled Evidence-status row, a validation threshold, and a Forecasts table
  (F1 required, probabilities strictly between 0 and 1, `YYYY-MM-DD` resolve-by dates). The empty template no longer passes.
- Research claims with a web source need an ID (`D1`, `C2`, ...), a source tier, whether the page was opened, and the exact
  quoted words.
- An audit's `Counts:` line must match its table.

**Added**
- Forecasts in the decision memo replace the `low / medium / high` confidence word.
- `log-decision.py` writes `idea-lab/decisions.jsonl`; `score-forecasts.py` records outcomes (append-only) and reports
  Brier and log scores. `/idea-lab:review-decisions` uses both.
- The stale-decision reminder uses each forecast's resolve-by date.
- `eval/`: a benchmark harness comparing a single agent, a compute-matched single agent, a three-agent panel and the full
  workflow ([design](docs/evaluation-design.md)). No results yet.
- `SECURITY.md`.

## 1.0.0

First release: 14 agents, 7 workflows, web and file guards, evidence gate, offline selftest.
