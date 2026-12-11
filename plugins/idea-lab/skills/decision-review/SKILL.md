---
name: decision-review
description: Review past logged decisions against what actually happened, grade the predictions and improve the protocol. Use when the user wants to check how earlier evaluations or debates turned out, calibrate confidence, backtest the system, or asks "were we right".
---

# Decision review

Reads `idea-lab/decisions.jsonl` (forecasts logged by `log-decision.py`) and, for older entries, `idea-lab/decisions.md`. This is the only check on whether the evaluations are worth trusting, so be honest about small samples. Do not use agents for this; do it yourself. `S` below means `bash ${CLAUDE_PLUGIN_ROOT}/scripts/pyrun.sh score-forecasts.py`.

1. Run `bash ${CLAUDE_PLUGIN_ROOT}/scripts/lab-session.sh start` and `end` at the finish.
2. Run `S open` to list forecasts past their resolve-by date. Ask the user about one at a time: did the event happen, by the forecast's own "how it resolves" rule, and what shows it? Record each answer with `S resolve <decision-id> <F#> <1|0|ambiguous|void> --evidence "<what it rests on>"`. Use `ambiguous` when the rule cannot be applied as written and `void` when the event can no longer happen (for example, a conditional forecast on an idea that was not built). Never rewrite a resolution and never resolve from simulated interviews.
3. Older `decisions.md` lines without forecasts cannot be scored. Ask what happened and record it in `idea-lab/reviews/<date>.md` as narrative only.
4. Run `S report` and copy its numbers verbatim. Compare the mean Brier score with the 0.250 of always answering 0.5. Below 50 resolved forecasts, say plainly that the sample is too small for a calibration claim.
5. Look for recurring blind spots: deal-breakers that appeared without being named, and stop criteria that fired or never could. Do not grade which agent was "closest": one outcome cannot tell a good forecast from a lucky one.
6. Propose changes to prompts, agents or protocol only when there are at least 30 resolved forecasts, or when a single failure has a clear mechanism (a misquoted source, a missed deal-breaker). Give each change its reason and the commit it applies to, and write the review to `idea-lab/reviews/<date>.md`.
