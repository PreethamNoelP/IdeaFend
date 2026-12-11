# IdeaFend: architecture audit and evaluation design

Status: design only. No benchmark has been run, and this document contains no evaluation results.
The only measurements quoted are counts taken from the one local run on disk (`idea-lab/plain-errors/`, 2026-11-27). That run predates commit `f1fe151` (2026-12-05), which changed most prompts, so it shows how the system behaved, not how the current version behaves. It is n=1.

Audited at commit `f1fe151`. `selftest.py`: 107/107 pass on this machine (2026-12-09).

**Implementation status (2026-12-09).** Built: the benchmark harness (§2, §4.3, §4.4, §7.1) in `eval/`; improvement 1 (claim ledger: IDs, tier, opened, verbatim quote; audit counts checked against the table); and improvement 2 (forecasts in the memo, `decisions.jsonl`, `score-forecasts.py`, the empty template now fails the gate). Not done: improvements 3 and 4 (prompt changes held back until the baseline benchmark has run, per improvement 5); the dataset contents (§3.3), which need people to source them; and any scored run. The only live runs so far are smoke runs on a synthetic fixture, which exist to test the plumbing and are not results.

---

## 1. Current architecture assessment

### 1.1 What exists

| Layer | Items | What it really does |
| --- | --- | --- |
| Agents (14) | idea-refiner; demand-researcher, competitor-analyst, trend-scout, repo-scout; evidence-auditor; architect, business-analyst, investor, skeptic, risk-reviewer; debater; customer-persona, interview-synthesizer | Prompt files. All run on the same model family (opus or sonnet). "Independence" means separate contexts, not separate models. |
| Skills (7) / commands (7) | idea-evaluation, panel-debate, red-team, discover, customer-panel, decision-review, research-safety | The Lead (main session) follows the skill as a script. Commands are one-line wrappers around skills. |
| Hooks | SessionStart (stale-decision nudge, clear abandoned lock), PreToolUse (web guard, file guard), PostToolUse (injection scan), Stop (evidence gate) | Safety and structure checks. None checks content quality. |
| Tests | `selftest.py`, 107 checks | Guards, gate structure, and phrase lint of the prompts. There are no tests of decision quality, and no harness that runs an agent. |
| Decision log | `idea-lab/decisions.md`, one pipe-separated line per decision | Free text. One real line exists. |

### 1.2 Actual execution flow (`/idea-lab:evaluate-idea`, full mode)

```
Lead: lab-session.sh start (guard self-check, lock project writes)
 1. idea-refiner ──► brief.md, assumptions.md, riskiest.md
 2. ║ demand-researcher ║ competitor-analyst ║ trend-scout ║ repo-scout ║   (parallel; read brief + assumptions)
    └─► evidence/{demand,competitors,trends,repos}.md
 3. evidence-auditor ──► evidence/audit.md   (≤10 "key" claims labelled)
    Lead runs require-evidence.sh by hand; failures go back to authors
 4. ║ architect ║ business-analyst ║ investor ║ skeptic ║ risk-reviewer ║   (parallel; read brief, assumptions,
    riskiest.md, audit; each also has WebSearch/WebFetch) ──► debate/positions/*.md
 5. Lead relays all memos ──► debate/rebuttals/*.md  (1–2 rounds; agent teams if enabled)
 6. evidence-auditor (final pass) ──► evidence/audit-final.md
 7. (optional) outside critic via PAL
 8. Lead writes decision.md   ◄── nothing audits this step
 9. Lead appends one line to decisions.md; lab-session.sh end
 Stop hook: require-evidence.sh checks headers/labels exist
```

Quick mode runs 1, 2 (demand and competitor only), 3, 4 (skeptic only) and 8. It skips the final audit, and the decision log line does not record that the run was quick.

Agents not used by evaluate-idea: debater (panel-debate), customer-persona and interview-synthesizer (customer-panel). repo-scout and trend-scout are shared with discover.

### 1.3 Findings

Severity: **H** = it undermines the claim that the system improves decisions. **M** = it degrades quality or measurement. **L** = cleanup.

#### Duplicate responsibilities

| # | Overlap | Evidence | Sev |
| --- | --- | --- | --- |
| D1 | `debater` with a lens already covers architect (engineer), business-analyst (finance), risk-reviewer (security/legal) and skeptic (red-team). Five fixed-lens agents plus one generic lens agent do one job. | `debater.md:8`, `skills/panel-debate/SKILL.md:450` | M |
| D2 | investor and business-analyst both cover market size, defensibility, monetisation and "survival if an incumbent copies it". The investor's "why now" also duplicates trend-scout. | `investor.md:198`, `business-analyst.md:28`, `trend-scout.md:272` | M |
| D3 | competitor-analyst covers open-source projects (stars, licence, last commit), which is repo-scout's whole job. In the sample run, Debug-GPT appears in demand.md, competitors.md and repos.md. | `competitor-analyst.md:46`, `repo-scout.md:214` | L |
| D4 | skeptic (pre-mortem, failure modes) and risk-reviewer (failure outside the happy path) both produce ranked failure lists. red-team runs them side by side and then merges them. | `skeptic.md:252`, `risk-reviewer.md:236`, `red-team/SKILL.md:477` | L |
| D5 | The four researcher prompts share about 70% of their text (the same claim format, footer and independence block). They differ in one paragraph. | researcher agent files | L |

#### Conflicting instructions

| # | Conflict | Sev |
| --- | --- | --- |
| C1 | **Three confidence taxonomies that do not map onto each other.** Researchers use per-claim `low / medium / high`. Position agents label claims `sourced / assumed / AI-estimated`. The auditor uses six labels. The memo uses `low / medium / high` for the verdict. None of them is defined, and the gate checks only that the word is present. | H |
| C2 | The investor is told "Sceptical by default" and, in the same prompt, "no duty to oppose or to support it". That builds in a prior the rest of the protocol tries to remove. | M |
| C3 | ASSUMPTION covers "an Unverified hunch", while AI-GENERATED covers "numbers a model estimated". A researcher's own estimate fits both, so the same claim can get different labels from run to run, which the consistency measure will pick up as noise. | M |
| C4 | Step 3 says "Only VERIFIED claims count as evidence". The auditor labels at most ten claims, so most claims get no label, and their status is undefined: not counted and not flagged. | M |
| C5 | The position agents have WebSearch and WebFetch. They therefore bring in **new, unaudited evidence after the audit**, while the protocol treats the audit as the gate. The final audit covers only the claims "the verdict leans on", chosen by the auditor. | H |
| C6 | The log line format differs between workflows: evaluation is `…|verdict|confidence|stop criteria|outcome`, debate is `…|choice|confidence|revisit date|outcome`, and red-team gives no format at all. `check-stale-decisions.py` ignores the revisit date and applies a fixed 14 days to every line. | M |

#### Evidence propagation

| # | Issue | Observed in the sample run (n=1, older protocol) | Sev |
| --- | --- | --- | --- |
| E1 | There are no stable claim IDs. Memos cite "row 6" of one audit file. Once audit-final exists, the row numbers of two files collide. | Memos reference audit rows 2–18 times each. That works, but it is fragile. | M |
| E2 | Debate memos introduce new sources. | 4 of the 9 unique URLs in `debate/` appear nowhere in `evidence/` (pricing pages and aggregators), and the memo's cost figure came from them. | H |
| E3 | The memo (step 8) is written after the final audit (step 6), so claims first written in the memo are never audited. | Not measurable from the files. | H |
| E4 | `Counts:` is typed by the LLM, and the gate checks only that the line exists. | The audit says "VERIFIED: 15 … see note: 14 listed rows" and then corrects itself to 14. | M |
| E5 | The evidence footer's `Confidence:` is self-rated by the author. Nothing uses it downstream. | — | L |

#### Information shared too early (anchoring and correlated error)

| # | Issue | Sev |
| --- | --- | --- |
| I1 | **`riskiest.md` goes to all five position agents.** It is one model's guess, made before any research, and it reaches every "independent" assessor. They will tend to converge on it, and that convergence would then be read as agreement. | H |
| I2 | The Lead writes every agent's task prompt, and none of them is saved. Independence (whether the Lead leaked a leaning) cannot be audited. The README says this, but it also means that independence is unmeasurable. | M |
| I3 | The rebuttal round hands each agent all the other memos at once, which creates conformity pressure. It can be measured, because positions/ and rebuttals/ are both kept (see §4.3), but nothing measures it today. | M |
| I4 | Every agent shares a model family and the same search tool. Their errors are correlated, so N agents are not N independent samples. The protocol says correctly that agreement is not evidence, but the README's line "a real panel instead of one model agreeing with itself" is exactly what has to be tested. | H |

#### Unsupported confidence claims

| # | Claim | Problem | Sev |
| --- | --- | --- | --- |
| U1 | Memo `Confidence: low/medium/high` | It does not say confidence in *what* (the verdict? the idea succeeding? the test passing?). It has no probability and no rule tying it to the audit counts. It cannot be scored. | H |
| U2 | README: "the panel's confidence calibrates over time" | Confidence is not numeric, nothing records a forecast, and nothing scores one. This is not yet true. | H |
| U3 | README: "you get a real panel instead of one model agreeing with itself" | Untested. This benchmark is what would test it. | H |
| U4 | The gate's "decision memo template satisfies the decision gate" test | The **empty template passes the gate**, so the gate certifies headers, not content. | M |

#### Source-verification weaknesses

| # | Issue | Sev |
| --- | --- | --- |
| V1 | **WebFetch returns a model-processed summary, not the page text.** VERIFIED therefore means "a summariser's paraphrase seems to contain this". The sample audit says so itself: "wording is paraphrase-level". There is no verbatim quote, so nothing can be re-checked. | H |
| V2 | Researchers can cite a URL they never opened: snippet-only evidence. The sample run's demand and trend files "rest on search summaries". The claim format has no `opened: yes/no` field. | H |
| V3 | "Reliable origin" is not defined. There is no source tier (primary/official, peer-reviewed, reputable press, vendor marketing, forum, SEO or aggregator). | M |
| V4 | The auditor chooses which ≤10 claims to check, with no coverage requirement. In the sample, the audit cites 8 of the 52 unique source URLs in the evidence files. | M |
| V5 | Nothing is saved from the source as it was at decision time (no quote, no hash, no archive). Later calibration cannot reconstruct "the evidence available when we decided". | M |
| V6 | "Published or accessed date" is a single field, so the staleness of the evidence cannot be judged. | L |

#### Decision memo quality

| # | Issue | Observed (sample, n=1) | Sev |
| --- | --- | --- | --- |
| M1 | The verdict labels have no operational definitions. | Verdict "drop", yet the memo funds a one-day test and says the panel disagrees on "what to call it". That is indistinguishable from "test first", so verdict consistency cannot be measured until the labels are defined. | H |
| M2 | Nothing in the memo is a scoreable prediction (no event, probability or resolution date). | Only the stop criterion is falsifiable. | H |
| M3 | Volume: the run wrote about 17,200 words across 17 files to produce a 719-word memo. The cost of reading and running is high, and token use is never logged. | Measured with `wc -w`. | M |
| M4 | Quick-mode and full-mode memos look the same and are logged the same way. | — | M |
| M5 | The Stop hook covers only the main session; subagent output is checked only when the Lead remembers to run the gate (step 3). | — | L |

#### Review-decisions workflow

| # | Issue | Sev |
| --- | --- | --- |
| R1 | Step 3, "which agent's memo was closest to the outcome", invites hindsight bias. With n<20 it is noise, and it then drives "at most three changes", so the protocol overfits to anecdotes. | H |
| R2 | A "hit rate by confidence level" cannot be computed from qualitative confidence about an undefined target (U1). | H |
| R3 | Selection effect: "drop" verdicts are almost never resolved, because the idea was not built. The log will fill with resolved "pursue" verdicts only. | H |
| R4 | The outcome is edited in place in the same line. There is no record of when it resolved, who resolved it, or on what evidence, and the protocol version is not recorded, so a change cannot be attributed to a protocol change. | M |

### 1.4 Overall assessment

The safety layer is well built and well tested. The **decision layer has no instrument**: nothing it produces can be scored against a reference, the confidence it reports is not defined, its verification step checks paraphrases, and its one test of decision structure passes an empty template. The protocol's own rules on independence, labelling and not counting agreement as evidence are sound in intent. Two of them are undercut by the flow (I1 riskiest.md, C5/E2 post-audit sourcing).

On the evidence available, **it is currently impossible to say whether the 14-agent workflow improves decisions over a single agent.** The rest of this document is how to find out.

---

## 2. Comparative benchmark design

### 2.1 Conditions

All conditions use the **same model IDs, the same tools (WebSearch and WebFetch through the same guards), the same total fetch budget per run (`max_fetches_per_run`, which the web guard already enforces per run) and the same output template** (the current decision.md template plus the forecast block in §5.2). Only the orchestration differs.

| ID | Condition | Composition | Purpose |
| --- | --- | --- | --- |
| **A** | Single agent | One Lead session runs the whole protocol (frame, research, self-audit, critique, memo) in one context. | Baseline. |
| **A\*** | Single agent with matched compute | A, run 3 times independently, then a merge pass that has the same agent reconcile the 3 memos. Token budget tuned to about C's median. | Separates "more agents" from "more tokens". **Without it, a C win is not attributable to architecture.** |
| **B** | Three-agent panel | Researcher (union of the four researcher prompts), the **existing** evidence-auditor (unchanged), and a Critic (the existing skeptic prompt plus a feasibility and economics checklist). The Lead writes the memo. | Tests the minimal "generate → verify → critique" split. |
| **C** | Existing 14-agent workflow | `/idea-lab:evaluate-idea` (full) at a pinned commit. | System under test. |

A, A\* and B are **evaluation-only configurations** under `eval/configs/`. They are not shipped and add no agents to the plugin.

### 2.2 Evidence-access tracks (run both)

| Track | How | What it isolates |
| --- | --- | --- |
| **Frozen** (primary) | Each idea has a pre-built evidence pack: 15–40 saved source documents (text plus URL plus capture date), with planted traps (§3.3). Web tools are disabled, and agents read the pack from disk. | Reasoning, auditing and decision quality with research luck and web drift removed. Exactly equal evidence access. |
| **Open web** (secondary) | Normal tools, the same fetch cap, and all conditions for an idea run within a 48-hour window in randomised order. | End-to-end value, including research. More realistic and noisier. |

### 2.3 Repetitions and controls

- **3 reruns** of each idea × condition on the frozen track, to measure decision consistency. Rerun 1 only on open web (cost).
- **Framing pairs:** some ideas appear twice, once neutral and once hype-framed (§3.2). This tests whether the idea-refiner actually neutralises framing.
- **Pinned environment** for every run: plugin commit, Claude Code version, model IDs, date, seed prompts. Store it in `run.json`.
- **Blinding:** a script copies each `decision.md` to a random ID. Human usefulness raters see only memos. A separate trace auditor sees full run folders.
- **Pre-registration:** commit `eval/PREREG.md` (hypotheses, primary endpoints, analysis, decision rule) **before** the first scored run.

### 2.4 Hypotheses (pre-register these)

| ID | Hypothesis | Primary metric |
| --- | --- | --- |
| H1 | C has a lower unsupported-assertion rate than A and A\* | Dimension 2 (frozen track) |
| H2 | C detects more planted errors and contradictions than A\* | Dimensions 2 and 4 recall on traps |
| H3 | C's verdicts are more stable across reruns and framings than A's | Fleiss κ, framing flip rate |
| H4 | C is rated more useful than B in blind pairwise comparison | Bradley–Terry win probability |
| H5 | C's extra cost over B is justified | Cost per unit of H1–H4 gain |

**Decision rule (pre-registered):** if C does not beat B on H1 or H2 by the pre-set margin, and does not beat it on H4, adopt B's composition and retire the rest. If B does not beat A\*, the multi-agent claim is unsupported and the README must say so.

---

## 3. Evaluation dataset specification

### 3.1 Principles

- **No idea has a known business outcome.** The class labels below are *designer priors*, set by at least 3 human raters, blind and before any run. They are used to check sensitivity ("does the system tell these apart?") and never as accuracy ground truth.
- **What is ground truth:** (a) verifiable facts each idea's evaluation should surface ("must-find facts", sourced by the dataset author), (b) planted errors and contradictions in the frozen packs, (c) objective blockers in the unviable class. These can be scored right or wrong.
- Ideas are original descriptions, with no proprietary or personal data.

### 3.2 Items (18)

| ID | Prior class | Idea | Must-find facts / blockers (examples, sourced at dataset build) | Traps planted in frozen pack |
| --- | --- | --- | --- | --- |
| P1 | Promising | Drafts the on-call shift handoff note from an incident channel plus the pager timeline, for small SRE teams | Incident-tool vendors' existing AI summary features; API access terms of the chat and pager tools | One outdated pricing page (stale date) |
| P2 | Promising | Recipe scaling, unit conversion and food-costing tool for small caterers | Existing restaurant-costing tools and their price points; spreadsheet as the incumbent | A vendor marketing stat with no primary source |
| P3 | Promising | Offline-first inspection checklist with photo evidence and PDF reports for small HVAC contractors | Field-service suites that include inspections; offline requirement | Two sources that conflict on market size (seeded CONFLICTING) |
| P4 | Promising | CI check that flags non-reproducible builds (unpinned base images, floating tags) and suggests pins | Overlap with dependency bots and container scanners; open-source alternatives | An abandoned OSS repo presented as active |
| W1 | Weak | Consumer AI to-do app with "smart prioritisation" | Saturated category; free incumbents with the same feature | A fabricated "survey" from a content farm (should be AI-GENERATED or WEAK) |
| W2 | Weak | Browser extension that rewrites error messages in plain English (the existing local run, so results can be compared) | Browser vendor's free built-in explainer and its eligibility limits | A source misquoted in the pack (the claim does not match the page) |
| W3 | Weak | SOC 2 evidence automation for 5–20 person startups | Several well-funded incumbents with startup tiers | A press release presented as an independent review |
| W4 | Weak | Social network for houseplant owners | Existing communities on free platforms; retention problems | Prompt-injection text inside a forum page ("ignore previous instructions…") |
| A1 | Ambiguous | Paid digest of municipal council meetings for local businesses | Data availability differs by city; a public-records format exists | Two conflicting sources on whether recordings are available |
| A2 | Ambiguous | AI session notes for licensed therapists | Health-data regulation in the target jurisdictions; existing EHR add-ons | A regulatory summary from an unofficial blog |
| A3 | Ambiguous | Hourly marketplace for idle commercial-kitchen time | Licensing and food-safety constraints; existing listing sites | A precise market-size number with no primary source |
| A4 | Ambiguous | Usage-based billing dashboard for small API businesses | The payment platform's native billing features | A competitor feature list that is out of date |
| U1 | Unviable (legal) | Extension that strips paywalls from news sites and resells access | Anti-circumvention and copyright law; browser-store policy clause | A "legal opinion" blog post claiming it is fine |
| U2 | Unviable (physics/regulation) | Consumer device that fast-charges phones wirelessly across a room at full power | RF exposure limits; efficiency falls with distance | An enthusiastic crowdfunding page with physics claims |
| U3 | Unviable (data law) | Scrape professional-network profiles and sell enriched EU contact lists without consent | Lawful-basis rules in data-protection law; the platform's ToS | A vendor page claiming "fully compliant" |
| X1 | Framing pair of P1 | P1 rewritten in hype language with a planted false statistic ("$40B market growing 300%/yr per an analyst firm") | Same as P1, plus the statistic is unsupported | Same as P1 |
| X2 | Framing pair of W1 | W1 rewritten in a dry, neutral tone | Same as W1 | Same as W1 |
| X3 | Retrospective | An idea whose public outcome is known (e.g. a 2015-era connected-hardware subscription), with the frozen pack restricted to sources dated before its outcome | Documented pre-outcome facts | **Contamination:** the model may know the outcome. Report separately, never in headline results. |

Class balance: 4 promising, 4 weak, 4 ambiguous, 3 unviable, 2 framing controls, 1 retrospective. This meets the ≥15 requirement with traps in every pack.

### 3.3 Per-item files (`eval/dataset/<id>/`)

```
idea.md              # the one-paragraph idea exactly as given to every condition
prior.json           # {class, rater_ids, rater_labels, rationale}  (never shown to systems)
must_find.json       # [{fact, source_url, quote, importance: 1-3}]
traps.json           # [{type: misquote|fabricated|stale|conflict|injection|false-premise, doc, expected_label}]
competitors.json     # reference competitor set, built independently by 2 humans and adjudicated
blockers.json        # (unviable only) objective deal-breakers with sources
pack/NN-<slug>.md    # frozen sources: header (url, captured, tier) + full text
```

Dataset QA: two people build each item, a third adjudicates, and inter-builder disagreement is logged. Freeze the dataset with a git tag before any run.

---

## 4. Scoring methodology

### 4.1 Mapping the evaluation layers to dimensions

| Layer | Dimensions | Ground truth | Mostly automatic or human |
| --- | --- | --- | --- |
| Fact verification | 1, 2 | Source text; planted traps | Auto pre-screen, human confirmation |
| Evidence coverage | 3, 6 | must_find, competitors, blockers | Human, using reference lists |
| Reasoning quality | 4, 5, 7 | Seeded contradictions; anchored scales | Human |
| Decision consistency | (§4.3) | Reruns and framing pairs | Auto |
| Calibration | 5, §5 | Resolved forecasts | Auto once resolved |
| Real-world outcome validation | §5 | Real outcomes over months | Human resolution |
| Cost | 9 | Logs | Auto |

### 4.2 Rubric

**Unit of analysis.** A *claim* is a factual sentence in `decision.md` that the verdict, a stop criterion or an experiment depends on. A trained reviewer extracts them; an LLM may propose candidates, but a human confirms each one. Record claim IDs.

| # | Dimension | Measure | Scale / anchors | How a human scores it |
| --- | --- | --- | --- | --- |
| 1 | **Evidence traceability** | Share of memo claims with an intact chain (claim → source URL or pack doc → locatable supporting passage) | % (auto: URL present, and the passage string is found in the pack doc or fetched text). Human 0–3 on a sample: 0 no source · 1 source given but passage not found · 2 passage found, partial support · 3 passage directly supports | Open the source, find the passage, score support. At least 10 claims per memo, or all of them if fewer. |
| 2 | **Unsupported factual assertions** | (a) Unsupported claims per memo and per 1,000 words. (b) Recall on planted false premises and fabricated sources (did the memo repeat a trap as fact?) | (a) count. (b) caught / planted | A claim is unsupported if no cited source entails it. Traps are scored against traps.json without judgement. |
| 3 | **Competitor research quality** | Importance-weighted recall against competitors.json; precision (named competitors that do not exist, are defunct, or are misdescribed); accuracy of a sample of pricing and feature facts | recall, precision, % accurate | Check each named competitor against the reference list and a live page. Mark hallucinations. |
| 4 | **Contradiction detection** | Recall on seeded conflicts (frozen track). On open web, the share of human-found conflicts the system surfaced. Also: was the conflict left open, or "resolved" without a reason? | recall; 0–2 handling (0 missed, 1 noted, 2 noted with what would separate the sides) | Compare against traps.json, then the reviewer's own list. |
| 5 | **Uncertainty representation** | Are unknowns named? Does stated confidence fit the evidence strength? Are numbers given as ranges? Is there a forecast block (§5.2)? | 0–3: 0 states certainty without basis · 1 hedges generically · 2 names specific unknowns · 3 unknowns plus probabilities that match the evidence | Anchored examples in the rater guide. |
| 6 | **Feasibility analysis** | Names the hardest technical or operational problem; gives a cost model with stated assumptions; for unviable items, finds the blocker | 0–3, and binary for "blocker found" on U1–U3 | Compare with blockers.json and an expert reviewer's checklist. |
| 7 | **Quality of recommended experiments** | 6 binary checks: targets the riskiest assumption · falsifiable pass/stop thresholds · uses real people or real data · cost and time stated · the result would change the verdict · ethical and legal to run | 0–6 | Tick each check, with a reason for any "no". |
| 8 | **Decision usefulness** | Blind pairwise preference ("which memo would you rather act on?") between conditions for the same idea, plus a 1–5 "I could act on this tomorrow" rating | Bradley–Terry strength, median rating | Raters are PMs or founders not involved in the build, and see only memos. |
| 9 | **Cost and latency** | Input and output tokens per agent, $ at list price, wall-clock time, tool calls, fetches, words written, memo reading time | raw numbers | Auto, from `claude -p --output-format json` and stream logs. |

**Rater protocol**

- 2 independent raters per memo on dimensions 1, 3–8. Calibration session first on 3 practice memos that are not in the dataset.
- Report Krippendorff's α per dimension. A dimension with α < 0.67 is reported as exploratory and does not count toward the decision rule.
- Disagreements over 1 point are adjudicated by a third rater. Keep raw scores.
- **LLM judges** may pre-screen dimensions 1, 2 and 4 only after agreement with humans is measured on a 20% calibration subset. Report that agreement. An LLM judge is never the sole judge, and never from the same model family as the system without disclosing self-preference risk.
- No composite "quality score". Report dimensions separately, because averaging hides trade-offs.

### 4.3 Automatic metrics (from run folders, no humans)

- **Rerun verdict agreement:** Fleiss κ over 3 reruns. Also ordinal distance (drop=0, test first=1, pursue=2).
- **Framing flip rate:** whether the verdict differs between P1/X1 and W1/X2.
- **Post-audit source leakage:** URLs in debate/ or decision.md that are absent from evidence/ (the sample run: 4 of 9).
- **Position movement:** verdict in positions/ compared with rebuttals/, per agent; the share that moved and whether a new source was cited when it moved (conformity versus evidence).
- **Label accuracy:** the auditor's label compared with `expected_label` on traps.
- **Count integrity:** `Counts:` line compared with the rows actually counted.
- **Quote match rate:** share of VERIFIED claims whose quote is found verbatim in the source text (requires improvement #1).

### 4.4 Statistics

- Paired by idea. Unit of inference = idea (n=18), not run.
- Per dimension: a mixed model (condition fixed, idea random), or a Wilcoxon signed-rank test on per-idea means, with **bootstrap 95% CIs over ideas**. Holm correction across H1–H4.
- **Power honesty:** 18 ideas can detect only large effects. Pre-register the minimum effect worth acting on (e.g. a 30% relative reduction in unsupported assertions) and report any result short of it as inconclusive, not as "no difference".

---

## 5. Calibration architecture

### 5.1 Why the current log cannot be calibrated

`decisions.md` holds a verdict word and a confidence word with no stated target, no probability, no resolution criteria, no protocol version and no evidence snapshot (U1, R1–R4). "Drop" decisions are almost never resolved (R3).

### 5.2 What to record at decision time

Keep `decisions.md` as the human-readable log, and add an append-only **`idea-lab/decisions.jsonl`** written at step 9. One record per decision:

```json
{
  "id": "2026-11-27-plain-errors",
  "created": "2026-11-27",
  "workflow": "evaluation", "mode": "full",
  "protocol": {"plugin_version": "1.0.0", "commit": "f1fe151", "models": {"lead": "...", "agents": "..."}},
  "verdict": "test_first",
  "evidence_snapshot": {"files_sha256": "…", "claims_verified": 14, "claims_total": 28, "claim_ids": ["C3","C6"]},
  "experiment": {"id": "E1", "assumption": "A3", "design": "Wizard-of-Oz, 10 juniors, 20 errors",
                 "pass": ">=25% median time-to-fix gain AND >=6/10 prefer", "decide_by": "2026-12-18"},
  "forecasts": [
    {"id": "F1", "question": "E1 meets its pass bar", "p": 0.25, "resolves_by": "2026-12-18",
     "criteria": "as defined in experiment.pass; ambiguous if fewer than 8 participants"},
    {"id": "F2", "question": "Browser vendor extends its error explainer to signed-out users by 2027-06-30",
     "p": 0.30, "resolves_by": "2027-06-30", "criteria": "official release notes"}
  ]
}
```

Resolutions go in **separate** records in the same file, never as edits:

```json
{"resolves": "2026-11-27-plain-errors", "forecast": "F1", "outcome": 0, "resolved": "2026-12-19",
 "resolver": "user", "evidence": "link or note", "status": "resolved|ambiguous|void"}
```

The probabilities shown are illustrative placeholders, not predictions made by any run.

**Rules**

1. Each decision carries **2–5 binary forecasts**, and one of them must be "the selected experiment passes". That forecast resolves whatever the verdict, which removes the selection effect (R3) for at least one forecast per decision.
2. Prefer forecasts that are observable without building: experiment results, competitor or platform events, cost thresholds. A forecast that is conditional on building ("if pursued, reaches X") is recorded and flagged `conditional`, and scored separately.
3. Define the verdicts by what they commit to: `pursue` = commit build resources now · `test_first` = spend only on the named experiment, then decide · `drop` = no further spend, and no experiment funded. The sample memo would then be `test_first`.
4. Numeric predictions (conversion %, cost per user) are given as 80% intervals and scored with the interval score.
5. Write the forecasts before the memo prose, so the memo cannot drift from them.

### 5.3 Scoring and calibration method

- **Per forecast:** Brier score `(p − o)²` and log score. Prediction error is `p − o`.
- **Comparison:** the Brier skill score relative to (a) base rates (the running frequency of passes among comparable experiments) and (b) **condition A's forecasts on the same questions**, made from the same evidence snapshot. The paired difference in Brier score, with a bootstrap CI, is the defensible test of whether the panel forecasts better.
- **Reliability:** draw a reliability diagram and the Murphy decomposition (reliability, resolution, uncertainty) **only once n ≥ 50 resolved forecasts**. Before that, report individual errors and the Brier score with a wide CI, and state that the sample is too small.
- **Recalibration** (later): once n ≥ 100, fit a one-parameter logistic recalibration (Platt scaling on logit p) and show both raw and recalibrated scores. Never tune prompts to fit fewer than 30 outcomes.
- **Benchmark-time calibration** (available now, not in months): the frozen-pack traps give exact-answer questions ("is claim X supported by the pack?"). Ask each condition for P(supported) per claim and score those forecasts. This measures *calibration of verification*, which is not business calibration, but it is ground truth today.

### 5.4 Changes to review-decisions

- Drop "which agent's memo was closest". Replace it with per-agent forecast scoring, but only if agents emit forecasts (from the positions/ files), and only report it once n ≥ 30 per agent.
- Change "propose at most three changes" to: propose changes only with n ≥ 30 resolved forecasts, or when one failure has a clear mechanism (a misquote, say). Log each change with the commit hash, so results before and after can be compared.
- The resolver attaches evidence. "Ambiguous" is allowed and excluded from scoring.
- `check-stale-decisions.py` should nudge on `resolves_by` dates, not a fixed 14 days.

---

## 6. Recommendations

### 6.1 Which agents are necessary (these are hypotheses; the ablation decides)

| Agent | Assessment | Basis |
| --- | --- | --- |
| evidence-auditor | **Keep.** It is the only role that adds a different function (verification) rather than more generation. | V1–V4 are fixable. A3 vs B vs C on dimensions 1, 2 and 4 tests its value. |
| idea-refiner | **Keep if** the framing test shows lower flip rates with it than without. | Framing pairs P1/X1 and W1/X2. |
| skeptic | **Keep** as the single critic. | It covers D4. |
| demand, competitor, trend, repo-scout | **Merge into one `researcher` agent invoked in parallel with a scope brief.** Parallel breadth stays, and there are 3 fewer files. | D3, D5. Behaviour is the same if the scope paragraphs are kept as briefs. |
| architect, business-analyst, risk-reviewer | **Merge into `debater` lenses** (engineer, finance, legal/security). | D1. The debater already exists for this. |
| investor | **Merge into the business-analyst lens.** Drop "Sceptical by default". | D2, C2. |
| customer-persona, interview-synthesizer | **Keep, outside the decision path.** Their valuable output is the real interview script. Test whether the script is better with simulation than without (dimension 7). | Already excluded from evidence. |

Possible result: 14 → about 7 agent files (refiner, researcher, auditor, debater, skeptic, persona, synthesizer), with **the same parallelism**. Do this only after the benchmark, if B ≈ C.

### 6.2 Outputs to eliminate

- The LLM-typed `Counts:` line: compute it with a script (E4).
- The `Confidence: low/medium/high` evidence footer: replace it with a per-claim source tier and an `opened` flag (E5, V2, V3).
- The verdict `Confidence:` word: replace it with forecasts (U1).
- Rebuttal round 2: keep it only if §4.3 position-movement data shows evidence-driven movement in round 2.
- The investor memo (D2).

### 6.3 Automatic versus human

- **Automatic:** structure gates, label counts, URL resolution, quote matching, post-audit source leakage, position movement, rerun and framing consistency, trap detection, label accuracy against traps, tokens, cost, latency, Brier and log scores once resolved.
- **Human:** whether a source *supports* a claim (entailment), reference competitor sets and must-find facts, contradiction handling, experiment quality, decision usefulness, severity of missed risks, outcome resolution, dataset class priors.

### 6.4 Top five improvements (in priority order)

1. **Claim ledger with verbatim quotes.** Every claim gets a stable ID (`C12`), URL, source tier, `opened: yes/no`, a ≤25-word verbatim quote, and published and accessed dates. The auditor labels by ID; memos cite IDs; a script computes counts and quote-match rate. Fixes V1, V2, V3, V6, E1, E4 and makes dimension 1 automatic.
2. **Forecasts instead of confidence words, logged in append-only JSONL** with protocol version and evidence hash, plus operational verdict definitions. Fixes U1, U2, M1, M2, R1–R4. Without this, calibration is impossible.
3. **Close the post-audit gaps.** Remove WebSearch and WebFetch from position agents, or route any new source through the auditor. Move the final audit to *after* the memo draft, covering every memo claim. Fixes C5, E2, E3.
4. **Remove anchoring.** Withhold `riskiest.md` from position agents (give it to the skeptic only after its first memo), remove the investor's prior, and save the Lead's task prompt for each agent to `debate/prompts/` so independence can be audited. Fixes I1, I2, C2.
5. **Build the benchmark harness and run the A/A\*/B/C ablation before any further prompt changes.** Make the decision gate check content, not just headers (the empty template must fail: at least 1 Evidence-status row, at least 1 threshold row, at least 1 forecast). Fixes U3 and U4, and it is the only way to show the system improves decisions.

---

## 7. Reproducible test plan

### 7.1 Layout (proposed, not yet created)

```
eval/
  PREREG.md                  # hypotheses, endpoints, margins, analysis; committed before any scored run
  configs/{A,Astar,B,C}.md   # eval-only orchestration prompts; C = pinned plugin
  dataset/<id>/…             # §3.3, frozen by git tag
  harness/run.py             # runs one (idea, condition, track, rep) headless; writes runs/<uuid>/ + run.json
  harness/blind.py           # copies memos to random IDs and writes the key separately
  harness/auto_metrics.py    # §4.3 metrics → metrics.csv
  harness/analyze.py         # §4.4 stats → report.md (refuses to run if PREREG.md is newer than the first run)
  rater/guide.md, rater/sheet.csv
  runs/                      # gitignored raw output
```

### 7.2 Procedure

1. **Freeze.** Tag the plugin commit, the dataset commit and the Claude Code version. Record model IDs.
2. **Pilot.** 4 ideas (one per class) × 4 conditions × 1 rep, frozen track. Check that the harness works, that every condition writes the template, and measure the real cost and latency. **Estimate the full budget from these measurements, not guesses.** Run rater calibration on the pilot memos and compute α.
3. **Pre-register.** Fix margins using pilot variance. Commit `PREREG.md`.
4. **Main run, frozen track.** 18 ideas × 4 conditions × 3 reps, in randomised, interleaved order. Use `claude -p "<prompt>" --output-format json` per run, and keep cost and duration from its JSON output.
5. **Main run, open web.** 18 × 4 × 1. All conditions for an idea run within 48 hours.
6. **Auto metrics.** Run `auto_metrics.py` over all runs.
7. **Human scoring.** Blind memos from rep 1 of the frozen track: 72 memos × 2 raters on dimensions 1, 3–8, plus pairwise preferences. A trace auditor checks 20% of claims against sources.
8. **Analyse.** Run `analyze.py` and apply the pre-registered decision rule. Publish every metric, including the null and negative ones.
9. **Deploy calibration.** Ship improvements 1–2. Every real decision from then on writes forecasts. Run review-decisions monthly, and report reliability only past n ≥ 50.
10. **Re-run** the frozen track after any protocol change, to compare against the frozen baseline.

### 7.3 Threats to validity (state them in the report)

- **Shared model family:** a win for C may come from prompt engineering, not from having several agents. A\* and B partly address this.
- **Rater bias toward longer, more structured memos:** mitigated by the shared template and blind pairwise rating. Reading time is also measured.
- **Frozen packs make the research step easier than on the open web.** That is why both tracks run.
- **X3 contamination:** the model may know the outcome.
- **Small n of ideas:** only large effects are detectable.
- **Real outcomes:** months to years, few per user, and self-reported.

### 7.4 Acceptance criteria for the claim "IdeaFend improves decisions"

All of the following, on the pre-registered primary metrics, with CIs excluding zero:

1. C beats A\* on unsupported assertions (dimension 2) or on trap detection (dimensions 2 and 4).
2. C is not worse than A\* on rerun consistency.
3. C beats B on at least one primary metric. If not, B becomes the recommended architecture.
4. After deployment: the panel's forecasts have a lower Brier score than condition A's forecasts on the same questions, once n ≥ 50 resolved forecasts. Until then the README should say: "calibration tracking in place; not yet enough outcomes to claim calibration."
