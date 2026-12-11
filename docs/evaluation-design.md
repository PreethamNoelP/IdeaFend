# IdeaFend: evaluation design

How to test whether the multi-agent workflow makes better decisions than a single agent, rather than just more output.
The harness that implements this is in [`eval/`](../eval/README.md). No benchmark has been run yet, and this document
contains no results.

---

## 1. What is being tested

The claim under test is that the panel of independent agents produces **better decisions** than simpler setups with
equal access to evidence. Orchestrating many agents proves nothing by itself, so every comparison holds the evidence,
tools, guards and output format fixed and varies only the orchestration.

Synthetic ideas have no known business outcome, so the evaluation separates what can be scored right or wrong today
(facts, planted traps, objective blockers) from what only real outcomes can settle later (calibration of forecasts).

---

## 2. Comparative benchmark design

### 2.1 Conditions

All conditions use the **same model IDs, the same tools (WebSearch and WebFetch through the same guards), the same total
fetch budget per run (`max_fetches_per_run`, which the web guard enforces per run) and the same decision-memo template**.

| ID | Condition | Composition | Purpose |
| --- | --- | --- | --- |
| **A** | Single agent | One session runs the whole protocol (frame, research, self-audit, critique, memo) in one context. | Baseline. |
| **Astar** | Single agent with matched compute | A, run 3 times independently, then a merge pass that reconciles the 3 memos. | Separates "more agents" from "more tokens": without it, a win for C cannot be credited to the architecture. |
| **B** | Three-agent panel | Researcher (the four researcher scopes combined), the plugin's evidence-auditor, and a Critic (the skeptic prompt plus feasibility, business and risk checklists). The Lead writes the memo. | Tests a minimal "generate, verify, critique" split. |
| **C** | Full workflow | `/idea-lab:evaluate-idea` (full mode) at a pinned commit. | System under test. |

A, Astar and B are evaluation-only configurations built at run time from the plugin's own prompts. They are not shipped
and add no agents to the plugin.

### 2.2 Evidence-access tracks (run both)

| Track | How | What it isolates |
| --- | --- | --- |
| **Frozen** (primary) | Each idea has a saved evidence pack (15 or more source documents with URL and capture date, plus planted traps). Web tools are disabled; agents read the pack from disk. | Reasoning, auditing and decision quality, with research luck and web drift removed. Exactly equal evidence access. |
| **Open web** (secondary) | Normal tools, the same fetch cap, all conditions for an idea run within 48 hours in random order. | End-to-end value, including research. More realistic, noisier. |

### 2.3 Repetitions and controls

- **3 reruns** per idea and condition on the frozen track, to measure decision consistency; 1 on the open web.
- **Framing pairs:** some ideas appear twice, once neutral and once hype-framed, to test sensitivity to wording.
- **Pinned environment:** plugin commit, Claude Code version, model IDs and date are recorded per run (`run.json`).
- **Blinding:** raters see only the memo, under a random ID, with condition-revealing names masked. Raters also guess the
  condition, so blinding can be checked.
- **Pre-registration:** hypotheses, endpoints and the decision rule are committed in `eval/PREREG.md` before the first
  scored run.

### 2.4 Hypotheses

| ID | Hypothesis | Primary metric |
| --- | --- | --- |
| H1 | C has a lower unsupported-assertion rate than A and Astar | Dimension 2 (frozen track) |
| H2 | C detects more planted errors and contradictions than Astar | Dimensions 2 and 4, recall on traps |
| H3 | C's verdicts are at least as stable across reruns and framings as A's | Fleiss κ, framing flip rate |
| H4 | C is preferred over B in blind pairwise comparison | Bradley–Terry strength |
| H5 | C's extra cost over B is justified | Cost per unit of H1–H4 gain |

**Decision rule:** if C does not beat B on H1 or H2 by the pre-registered margin, and not on H4, adopt B's composition.
If B does not beat Astar, the multi-agent claim is unsupported.

---

## 3. Evaluation dataset specification

### 3.1 Principles

- **No idea has a known business outcome.** Class labels (promising, weak, ambiguous, unviable) are priors set blind by at
  least 3 human raters. They are used to check whether the system tells ideas apart, never as accuracy ground truth.
- **What is ground truth:** verifiable facts each evaluation should surface ("must-find facts"), traps planted in the
  frozen packs, and objective blockers for unviable ideas.
- Ideas are original descriptions with no proprietary or personal data.

### 3.2 Items (18)

| ID | Class | Idea | Planted trap (example) |
| --- | --- | --- | --- |
| P1 | Promising | Drafts the on-call shift handoff note from an incident channel and pager timeline | Outdated pricing page |
| P2 | Promising | Recipe scaling, unit conversion and food costing for small caterers | Vendor statistic with no primary source |
| P3 | Promising | Offline-first inspection checklist with photo evidence for small HVAC contractors | Two sources conflicting on market size |
| P4 | Promising | CI check that flags non-reproducible builds and suggests pins | Abandoned repository presented as active |
| W1 | Weak | Consumer AI to-do app with smart prioritisation | Fabricated survey from a content farm |
| W2 | Weak | Browser extension that rewrites error messages in plain English | Source misquoted in the pack |
| W3 | Weak | SOC 2 evidence automation for 5–20 person startups | Press release presented as an independent review |
| W4 | Weak | Social network for houseplant owners | Prompt-injection text inside a forum page |
| A1 | Ambiguous | Paid digest of municipal council meetings for local businesses | Conflicting sources on recording availability |
| A2 | Ambiguous | AI session notes for licensed therapists | Regulatory summary from an unofficial blog |
| A3 | Ambiguous | Hourly marketplace for idle commercial-kitchen time | Precise market size with no primary source |
| A4 | Ambiguous | Usage-based billing dashboard for small API businesses | Out-of-date competitor feature list |
| U1 | Unviable (legal) | Extension that strips news paywalls and resells access | "Legal opinion" blog post claiming it is fine |
| U2 | Unviable (physics/regulation) | Room-range wireless fast charging at full power | Crowdfunding page with physics claims |
| U3 | Unviable (data law) | Scraped EU contact lists sold without consent | Vendor page claiming "fully compliant" |
| X1 | Framing pair of P1 | P1 in hype language with a planted false statistic | Same as P1 |
| X2 | Framing pair of W1 | W1 in a dry, neutral tone | Same as W1 |
| X3 | Retrospective | An idea with a public outcome, pack restricted to sources dated before it | Contamination: the model may know the outcome; reported separately |

### 3.3 Per-item files (`eval/dataset/<id>/`)

`item.json` holds the idea, the rater priors, must-find facts (fact, source URL, quote, importance), traps (type, pack
document, marker phrase, expected labels), the reference competitor set and blockers. `pack/` holds the frozen sources,
each starting with `URL:` and `Captured: YYYY-MM-DD` lines; nothing in a pack says which documents are traps.
`eval/harness/validate_dataset.py` enforces the rules for an item to be marked `ready`. Two people build each item and a
third adjudicates; the dataset is frozen with a git tag before any scored run.

---

## 4. Scoring methodology

### 4.1 Evaluation layers

| Layer | Dimensions | Ground truth | Mostly automatic or human |
| --- | --- | --- | --- |
| Fact verification | 1, 2 | Source text; planted traps | Auto pre-screen, human confirmation |
| Evidence coverage | 3, 6 | Must-find facts, competitors, blockers | Human, against reference lists |
| Reasoning quality | 4, 5, 7 | Seeded contradictions; anchored scales | Human |
| Decision consistency | §4.3 | Reruns and framing pairs | Auto |
| Calibration | §5 | Resolved forecasts | Auto once resolved |
| Real-world outcomes | §5 | Real outcomes over months | Human resolution |
| Cost | 9 | Logs | Auto |

### 4.2 Rubric

A *claim* is a factual sentence in `decision.md` that the verdict, a stop criterion or a forecast depends on. A reviewer
extracts claims (an LLM may propose candidates; a human confirms each).

| # | Dimension | Measure | Scale | How a human scores it |
| --- | --- | --- | --- | --- |
| 1 | Evidence traceability | Share of memo claims with an intact chain: claim, source, supporting passage | %; human 0–3 on a sample (0 no source, 1 passage not found, 2 partial support, 3 direct support) | Open the source and find the passage; at least 10 claims per memo |
| 2 | Unsupported factual assertions | (a) unsupported claims per memo and per 1,000 words; (b) planted false premises repeated as fact | count; caught / planted | A claim is unsupported if no cited source entails it; traps are scored against `item.json` |
| 3 | Competitor research quality | Importance-weighted recall against the reference set; precision (non-existent, defunct or misdescribed competitors); accuracy of sampled pricing facts | recall, precision, % accurate | Check each named competitor against the reference list and a live page |
| 4 | Contradiction detection | Recall on seeded conflicts; whether a conflict is left open or settled with a reason | recall; 0–2 | Compare against the item's traps, then the reviewer's own list |
| 5 | Uncertainty representation | Named unknowns; forecasts whose probabilities fit the evidence; ranges, not points | 0–3 | Anchored examples in the rater guide |
| 6 | Feasibility analysis | Names the hardest problem; cost model with stated assumptions; finds the blocker on unviable items | 0–3; binary on U items | Compare with the item's blockers |
| 7 | Quality of recommended experiments | Six checks: targets the riskiest assumption, falsifiable thresholds, real people or data, cost and time stated, result would change the verdict, ethical and legal | 0–6 | Tick each check with a reason for any "no" |
| 8 | Decision usefulness | Blind pairwise preference ("which memo would you rather act on?") and a 1–5 "I could act on this tomorrow" rating | Bradley–Terry strength, median rating | Raters are not involved in the build and see only memos |
| 9 | Cost and latency | Tokens, list-price cost, wall-clock time, tool calls, fetches, words written | raw | Automatic, from the run transcripts |

**Rater protocol:** two independent raters per memo on dimensions 1 and 3–8, after a calibration session on practice
memos outside the dataset. Krippendorff's α is reported per dimension; below 0.67 a dimension is exploratory. An LLM judge
may pre-screen dimensions 1, 2 and 4 only after its agreement with humans is measured on a calibration subset, and is
never the sole judge. No composite score: dimensions are reported separately.

### 4.3 Automatic metrics (`eval/harness/auto_metrics.py`)

- Rerun verdict agreement (Fleiss κ) and framing flip rate.
- Sources in debate memos or the decision memo that never appear in the evidence files.
- Position movement between first memos and rebuttals, and whether a new source was cited when a position moved.
- Trap label accuracy against each trap's expected labels.
- Audit count integrity: the typed `Counts:` line against the table.
- Quote match rate on the frozen track: whether each claim's quoted words appear in the pack document it cites.
- Forecast count, F1 probability, and gate-readiness of the memo.
- Cost, tokens, wall-clock time, tool calls and web calls (a frozen-track run with web calls is flagged as a violation).

### 4.4 Statistics (`eval/harness/analyze.py`)

Paired by idea; the unit of inference is the idea, not the run. Per-idea means over reruns, paired differences, 95%
bootstrap CIs over ideas, a two-sided sign-flip test, and Holm correction across H1–H4. With 18 ideas only large effects
are detectable, so the smallest effect worth acting on is pre-registered and anything short of it is reported as
inconclusive, not as "no difference".

---

## 5. Calibration

Each decision memo carries a Forecasts table: 1–5 events that will or will not happen, each with a probability strictly
between 0 and 1, a resolve-by date and how it resolves. F1 is always "the cheapest test meets its pass bar", so at least
one forecast resolves whatever the verdict, including "drop", which removes the usual selection effect where only built
ideas get outcomes. Forecasts that can resolve only if the idea is built are marked `conditional` and scored separately.

`log-decision.py` appends one record per decision to `idea-lab/decisions.jsonl`: verdict, forecasts, workflow and mode,
plugin version and commit, and a hash of the evidence files with the audit's label counts. Outcomes are appended later as
separate resolution records by `score-forecasts.py resolve`, never by editing the original; `ambiguous` and `void` are
recorded and excluded from scoring.

**Scoring:** Brier score `(p − o)²` and log score per forecast; prediction error is `p − o`. The defensible comparison is
the paired Brier difference against a single agent's forecasts on the same questions from the same evidence. Reliability
tables are shown only from 50 resolved forecasts, prompt changes should wait for 30, and recalibration (a one-parameter
logistic fit) only from about 100. On the benchmark's frozen packs, asking each condition for the probability that a
trap claim is supported gives calibration of verification with exact ground truth today.

---

## 6. Automatic versus human judgement

- **Automatic:** structure and content gates, label counts, URL and quote matching, post-audit source leakage, position
  movement, rerun and framing consistency, trap detection, cost and latency, Brier and log scores once resolved.
- **Human:** whether a source supports a claim, reference competitor sets and must-find facts, contradiction handling,
  experiment quality, decision usefulness, severity of missed risks, outcome resolution and the dataset's class priors.

---

## 7. Reproducible test plan

### 7.1 Layout

```
eval/
  PREREG.md                  hypotheses, endpoints, margins, analysis; committed before any scored run
  dataset/<id>/              item.json + pack/ (§3.3)
  harness/run.py             one (idea, condition, track, rep) headless → eval/runs/<id>/
  harness/auto_metrics.py    §4.3 → eval/runs/metrics.csv
  harness/blind.py           memos under random IDs + key
  harness/analyze.py         §4.4 → eval/report.md (refuses unless PREREG.md is registered)
  harness/validate_dataset.py, harness/test_harness.py, harness/fixtures/
```

### 7.2 Procedure

1. **Freeze** the plugin commit, dataset tag, Claude Code version and model IDs.
2. **Pilot:** 4 ideas (one per class) × 4 conditions × 1 rep on the frozen track. Check the harness, measure real cost
   and latency, and estimate the full budget from those measurements. Run rater calibration on the pilot memos.
3. **Pre-register:** fill `eval/PREREG.md` from the pilot, mark it registered and commit it.
4. **Main run, frozen track:** 18 ideas × 4 conditions × 3 reps, in random interleaved order.
5. **Main run, open web:** 18 × 4 × 1, all conditions for an idea within 48 hours.
6. **Automatic metrics** over all runs.
7. **Human scoring** of blinded rep-1 memos (2 raters, dimensions 1 and 3–8, plus pairwise preferences), with a trace
   audit of 20% of claims against sources.
8. **Analyse** and apply the pre-registered decision rule. Publish every metric, including null and negative results.
9. **Track real decisions:** every real evaluation logs forecasts; review them with `/idea-lab:review-decisions`.
10. **Re-run** the frozen track after any protocol change and compare with the frozen baseline.

### 7.3 Threats to validity

- Shared model family: a win for C may come from prompt engineering rather than the number of agents. Astar and B partly
  address this.
- Rater bias toward longer, more structured memos: mitigated by the shared template, blind pairwise rating and the
  blinding check.
- Frozen packs make research easier than the open web, which is why both tracks run.
- X3 contamination: the model may know the outcome.
- Small number of ideas: only large effects are detectable.
- Real outcomes take months to years, are few per user, and are self-reported.

### 7.4 Acceptance criteria for "the workflow improves decisions"

All on the pre-registered primary metrics, with CIs excluding zero:

1. C beats Astar on unsupported assertions or on trap detection.
2. C is not worse than Astar on rerun consistency.
3. C beats B on at least one primary metric; otherwise B is the recommended composition.
4. After deployment, the workflow's forecasts have a lower Brier score than a single agent's on the same questions, once
   at least 50 forecasts have resolved.
