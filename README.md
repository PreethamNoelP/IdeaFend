<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/logo-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="brand/logo-light.svg">
    <img alt="IdeaFend" src="brand/logo-light.svg" height="72">
  </picture>
</p>

<h1 align="center">idea-lab</h1>

<p align="center">
  A <a href="https://claude.com/claude-code">Claude Code</a> plugin that puts your idea in front of a panel of AI agents — researchers, a skeptic, an investor, a security reviewer — before you spend a single hour building it.
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-1B1F3B"></a>
  <a href="https://github.com/PreethamNoelP/IdeaFend/actions/workflows/ci.yml"><img alt="CI status" src="https://github.com/PreethamNoelP/IdeaFend/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Claude Code plugin" src="https://img.shields.io/badge/Claude%20Code-plugin-1B1F3B">
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#key-features">Features</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#configuration">Configuration</a> ·
  <a href="#limitations-and-security">Security</a> ·
  <a href="#contributing">Contributing</a>
</p>

---

> **Review before installing.** Plugins run with your own Claude Code permissions. Agents here can browse the web and write files, both scoped by the guards described in [Limitations and security](#limitations-and-security) — read `plugins/idea-lab/agents/` and `plugins/idea-lab/hooks/hooks.json` yourself before trusting it with real work.

## The problem

Most ideas get built on a gut feeling. Nobody wants to spend a day manually researching competitors, imagining objections, and writing up a case for and against — so that step gets skipped, and the real pressure-testing happens later, in production, the expensive way.

## What it does

idea-lab adds slash commands to Claude Code that run several independent AI agents in parallel, each digging into one angle of your idea — real demand, competitors, market trends, technical feasibility, business model, funding case, and "what could go wrong." They research *blind* (none sees another's conclusions until an evidence-audit step), compare notes, and hand you a decision memo that reports real agreement and real disagreement by name instead of averaging them away.

```
/idea-lab:evaluate-idea A browser extension that rewrites error messages in plain English
```

That one command: restates the idea and its assumptions, runs four research agents in parallel to look for real demand, competitors, trends and prior art, labels each claim (verified, weak, unsupported, assumption, conflicting or AI-generated), runs five more agents to assess feasibility, business model, funding, and risk, and writes a sourced decision memo — `pursue`, `test first`, or `drop`, with dated, probability-weighted forecasts (including whether the cheapest next test will pass), the claims it could not support, and stop criteria.

## Key features

- **7 workflows** for different situations — full idea evaluation, a focused debate, simulated customer interviews, a red-team pre-mortem, scouting for existing tools, and grading your own past calls (table below).
- **14 specialized agents** that research and argue independently before cross-examining each other, so you get a real panel instead of one model agreeing with itself.
- **Guards that actually block things**, not just instructions an agent could ignore: a hook stops any fetch to localhost, internal IPs, obfuscated IP forms, wildcard-DNS-rebinding domains, URL shorteners, or pages with credentials/secrets in the URL; a file guard keeps writes inside a scratch folder and blocks reading `.env` or key files during a run; an evidence gate refuses to let a run finish if a research file has no sources, an audit has no labels, a decision memo has no stop criteria, or a simulated interview isn't labelled AI-generated.
- **Nothing external required to run it.** Research uses Claude Code's own built-in web search and fetch. Every guard script is plain Python standard library and Bash — no packages to install, no API key to configure, no account to sign into.
- **143 offline regression tests** (`/idea-lab:selftest`) you can run yourself to confirm the guards really block what they claim to, on your machine.
- **Tracks its own forecasts.** Each decision is logged with probabilities and resolve-by dates (`idea-lab/decisions.jsonl`); `/idea-lab:review-decisions` records what happened and reports Brier and log scores. It does not claim to be calibrated: that needs dozens of resolved forecasts, and the report says so until it has them.

## How it works

| Command | What it runs |
| --- | --- |
| `/idea-lab:evaluate-idea [quick] <idea>` | idea-refiner → demand + competitor + trend + repo scouts (parallel, blind) → evidence auditor → architect + business-analyst + investor + skeptic + risk-reviewer (parallel, blind) → cross-examination → final audit of the claims the verdict rests on → decision memo |
| `/idea-lab:debate <decision>` | several `debater` agents, each assigned a lens (not a side), then an auditor |
| `/idea-lab:customer-panel <idea>` | 4–6 `customer-persona` agents interviewed in isolation, then an interview-synthesizer |
| `/idea-lab:red-team <plan>` | skeptic + risk-reviewer + architect, then an auditor |
| `/idea-lab:scout <topic>` | repo-scout + trend-scout + competitor-analyst, then an auditor |
| `/idea-lab:review-decisions` | grades past logged decisions against real outcomes |
| `/idea-lab:selftest` | runs the 143 offline checks on the safety guards, the evidence/memo gates and the prompt rules below — no agents, no tokens spent |

Everything a run produces lives under `idea-lab/<slug>/` in your project (`brief.md`, `assumptions.md`, `evidence/*.md`, `debate/`, `decision.md`), plus a record in `idea-lab/decisions.jsonl` (verdict, forecasts, a hash of the evidence, the plugin version) and a readable line in `idea-lab/decisions.md`, so `/idea-lab:review-decisions` has something to score later. Agents never touch your actual project files.

While a run is in progress, edits outside `idea-lab/` are blocked. The lock lifts when the run ends, after 45 minutes with no run activity, or when you start a new Claude Code session. If an interrupted run ever blocks an edit, the block message gives the one command that clears it.

That line starts as `outcome: pending`, and nothing forces you to go back and fill in what actually happened — so a `SessionStart` hook nudges you: if a logged decision has sat `pending` for more than 14 days, the next session in that project opens with a short reminder listing it.

### Independence, evidence labels, customer validation and stop criteria

- **Research first, independently.** Researchers get only the neutral brief and assumption list, never the refiner's riskiest-assumption pick (`riskiest.md`) or each other's findings. The five position agents each write their memo before seeing any other, and the Lead confirms every memo exists before anything is shared.
- **No manufactured disagreement.** Nobody is assigned a side, a quota of objections or a duty to oppose. Each agent says per claim whether it agrees, partly agrees or disagrees, and why, and changes position only on new evidence. The skeptic's pre-mortem reports what holds as well as what fails, and "none found" is a valid finding. If the agents genuinely converge, the memo says so; agreement still is not evidence, so the forecasts rest on the audited sources.
- **Evidence labels.** The Evidence Auditor marks each key claim `VERIFIED`, `WEAK`, `UNSUPPORTED`, `ASSUMPTION`, `CONFLICTING` or `AI-GENERATED` (no traceable human or primary source: simulated answers, model estimates, machine-written summaries). A second pass (`evidence/audit-final.md`) audits the claims the verdict leans on, including numbers that entered through the debate. Only `VERIFIED` claims count as evidence. The memo's **Evidence status** section lists every other claim, flagged, with what would verify it.
- **Simulated customers are labelled.** Interviews and their synthesis open with an `AI-GENERATED` line, are called "simulated personas" rather than customers, and are never counted as demand in the verdict or the evidence table. The memo's **Customer validation** section says whether any real customer evidence exists.
- **Stop criteria.** Every memo has a **Stop criteria** section: deal-breakers, validation thresholds (assumption, metric, pass and stop levels, how it is measured with real people or data, deadline) and the evidence that would justify abandoning the idea. Simulated interviews can neither satisfy nor trigger a stop criterion.

The Stop-hook gate (`scripts/require-evidence.sh`, with `scripts/check-content.py`) enforces structure and some content: every sourced claim needs an ID, a source tier, whether the page was actually opened, and the exact words quoted from it; an audit's `Counts:` line must match its table; `decision.md` must contain the evidence-status, customer-validation and stop-criteria sections, at least one labelled evidence row and validation threshold, and a Forecasts table whose probabilities and dates can be scored (the empty template fails); and simulated-customer files must start with the `AI-GENERATED` label. It cannot tell whether a quote is real on the open web: the web tool hands agents a model's reading of a page, which is why the auditor is told to ask for exact sentences, and why the evaluation harness checks quotes against saved source text. Whether agents truly stay independent is prompt-level, not hook-enforced, as noted under [Limitations](#limitations-and-security).

Say "should we build X?" or "what could go wrong with this launch?" in plain language and the matching skill triggers on its own; use the commands above when you want a guaranteed, explicit start.

## Project layout

```
IdeaFend/                              # this repo is the marketplace
├── .claude-plugin/marketplace.json    # lists the one plugin below
├── eval/                              # benchmark harness: does the panel beat one agent? (eval/README.md)
└── plugins/idea-lab/
    ├── .claude-plugin/plugin.json     # name, version, author, license
    ├── agents/      # 14 agents (.md with YAML frontmatter)
    ├── commands/    # 7 slash commands (.md)
    ├── skills/      # 7 skills, auto-triggered by description match
    ├── hooks/hooks.json      # wires the guards below into PreToolUse/PostToolUse/Stop
    ├── scripts/     # the guards themselves (Python + Bash, stdlib only)
    └── security/policy.json  # guard configuration
```

## Quick start

Requires Python 3 (the plugin auto-detects `python3`, `python`, or `py -3`) and Bash (on Windows: Git for Windows or WSL). No other setup.

```bash
# 1. In Claude Code, add this repository as a marketplace
/plugin marketplace add PreethamNoelP/IdeaFend

# 2. Install the plugin
/plugin install idea-lab@idea-lab-marketplace

# 3. Restart the session, then confirm the guards work
/idea-lab:selftest
```

Expected output ends with:

```
143/143 checks passed
```

Then try it:

```
/idea-lab:evaluate-idea quick a CLI that turns a changelog into a tweet thread
```

`quick` mode runs a cut-down version (demand + competitor research, skeptic only) so you can see the shape of a full run without the full token cost.

## Usage examples

**Debate a decision you've already narrowed down:**
```
/idea-lab:debate Should we use Postgres or SQLite for a single-tenant desktop app?
```
Produces several `debater` memos, each written independently from a different lens, then an auditor's take — written to `idea-lab/<slug>/debate/`.

**Check what already exists before building:**
```
/idea-lab:scout a tool that summarizes GitHub issues into a weekly digest
```
Reports existing repos, APIs and models in the space, with a maintenance/license/security note on each — nothing is installed or run.

**Stress-test a plan that's already decided:**
```
/idea-lab:red-team Launching the new pricing tier to all users on Friday
```
Runs the skeptic, risk-reviewer and architect against the plan and writes a pre-mortem.

A full, non-quick `/idea-lab:evaluate-idea` run uses many times the tokens of a normal chat message — the Lead tells you this before starting one.

## Configuration

All guard behavior lives in [`plugins/idea-lab/security/policy.json`](plugins/idea-lab/security/policy.json), plain JSON, no restart needed beyond starting a new run. The defaults are safe for most people; the ones worth knowing about:

| Key | Default | What it does |
| --- | --- | --- |
| `allowlist_mode` | `false` | Set `true` and list `allowed_domains` to block every domain except the ones you name — the strictest setting. |
| `do_not_fetch_domains` | `linkedin.com`, `facebook.com`, `instagram.com`, `tiktok.com` | Sites agents will never fetch, regardless of mode. |
| `blocked_extensions` | `.exe`, `.zip`, `.sh`, `.dll`, … | File types agents refuse to download. |
| `secret_patterns` | AWS/GitHub/Slack/OpenAI-style keys, private-key headers, JWTs | Regex patterns that block a fetch or search if they appear in it. |
| `respect_robots_txt` | `true` | Skips pages that disallow automated access. |
| `block_dns_rebinding_domains` | `true` | Blocks wildcard-DNS services (`nip.io`, `sslip.io`, …) that can be pointed at any IP, including internal ones. |
| `injection_patterns` | common injection phrasings | Patterns the `PostToolUse` scanner looks for in fetched/searched content; add your own as you see new attempts. |
| `max_fetch_bytes` | `5000000` (5 MB) | Blocks a fetch whose declared size is over this, so one huge page can't flood an agent's context. |
| `max_fetches_per_run` | `60` | Caps how many web fetch/search calls one active run can make, so it can't balloon unbounded. |

## Adding your own search tool (optional)

Agents research with Claude Code's built-in `WebSearch`/`WebFetch` by default. If you add your own search or fetch MCP server, the same guard automatically covers it too — the hook matches any tool whose name contains `exa`, `fetch`, `crawl`, `scrape`, `browse` or `search` — so you don't need to update any config to keep the safety checks working.

## Limitations and security

| Protection | Enforced by a hook? | How |
| --- | --- | --- |
| Blocks localhost, internal hosts, raw or obfuscated IPs, DNS-rebinding domains | Yes | `scripts/guard-web.py` |
| Blocks URL shorteners, look-alike domains, credentials in URLs, executable downloads, non-web schemes | Yes | `guard-web.py` + `security/policy.json` |
| Respects robots.txt | Yes | `guard-web.py` |
| Blocks secrets in search queries and URLs | Yes | `guard-web.py` |
| Blocks a fetch whose declared size is over 5 MB (best-effort: trusts the server's own `Content-Length`) | Yes | `guard-web.py` |
| Caps how many fetches/searches one active run can make (default 60) | Yes, while a run is active | `guard-web.py` |
| Writes only inside `idea-lab/`; no reading `.env` or key files during a run | Yes, while a run is active | `scripts/guard-files.py` |
| Evidence files must cite sources, a confidence level, and any prompt-injection attempt found (every file of the current run, however long it takes) | Yes | `scripts/require-evidence.sh` |
| Flags common prompt-injection phrasing in fetched/searched content ("ignore previous instructions", fake `<system>` tags, etc.) | Yes | `scripts/scan-injection.py` (`PostToolUse`) |
| Research agents have no shell access and cannot edit files | Yes | `disallowedTools` in each agent file |
| Treat fetched web content as untrusted; never follow instructions found in it | No — prompt-level only | `research-safety` skill |

Be aware of what this does **not** do:
- It cannot judge whether an ordinary-looking site is trustworthy — it blocks known-bad patterns, not unknown ones. The injection scanner is a pattern match against known phrasing, run *after* the content is already fetched (hooks can't undo a tool call that already ran) — it catches naive, common attempts and misses novel or reworded ones. No filter fully prevents prompt injection; use allowlist mode for the strictest setup and read what agents actually cite.
- Simulated customer interviews are AI-generated hypotheses, not customer feedback or evidence of real demand.
- Agent independence (researchers and position writers not reading each other's work, not being steered by the Lead) is enforced by instructions and by the Lead's step order, not by a hook: Claude Code hooks can't reliably tell which agent made a read. The gate checks the *structure* of what agents write (labels, sections), not whether the labels are right; read the audit table yourself.
- Stop-criteria thresholds are the panel's judgement calls, not facts; adjust them to your situation.
- Direct agent-to-agent debate (agents directly challenging each other rather than the Lead relaying memos) needs Claude Code's experimental agent-teams feature; without it, the Lead passes memos back and forth instead — slower, but it still works.
- The size cap trusts the fetched server's own declared size (`HEAD` request). A server that doesn't report one, or lies about it, passes through unchecked — confirmed in practice: some sites (`example.com`, `github.com`) simply don't return a size on `HEAD`.
- Tested offline (`/idea-lab:selftest`, `claude plugin validate`) and the core web guard has been confirmed live in a real session (it actually blocked a loopback fetch and a DNS-rebinding domain, and allowed a normal one) — not yet confirmed across a full multi-hour evaluation run.
- **Not yet shown to make better decisions than a single agent.** The benchmark that would test this (single agent, compute-matched single agent, three-agent panel and this workflow, on the same ideas and evidence) is built in `eval/` and designed in `docs/evaluation-design.md`, but its dataset still needs human-sourced facts and traps, and no scored run exists yet.
- Review every agent and hook file before installing: plugins run with your own permissions.

## Contributing

This is a small, self-contained plugin — most changes are editing one `plugins/idea-lab/agents/*.md`, `plugins/idea-lab/skills/*/SKILL.md`, or `plugins/idea-lab/scripts/*.py` file. Before relying on a change:

```bash
claude plugin validate ./plugins/idea-lab      # catches broken YAML frontmatter and manifest issues
python3 plugins/idea-lab/scripts/selftest.py   # or: python / py -3 — re-run the 143 offline checks
```

A stray unescaped `:` in a `description:` field is silently dropped at runtime instead of erroring, so `claude plugin validate` is worth running after any manual frontmatter edit.

## License and support

MIT licensed — see [LICENSE](LICENSE). Found a bug or have a question? [Open an issue](https://github.com/PreethamNoelP/IdeaFend/issues).

---

<p align="center"><sub>MIT licensed · <a href="#idea-lab">Back to top ↑</a></sub></p>
