#!/usr/bin/env python3
"""Offline tests for the evaluation harness. No model calls, no network. Run: python eval/harness/test_harness.py"""
import json, os, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import analyze, auto_metrics, blind, run, validate_dataset  # noqa: E402

results = []


def check(label, ok):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + label)


def write(path, s):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(s)


# ---- statistics, against textbook or hand-computed values
fleiss_wiki = [[0, 0, 0, 0, 14], [0, 2, 6, 4, 2], [0, 0, 3, 5, 6], [0, 3, 9, 2, 0], [2, 2, 8, 1, 1],
               [7, 7, 0, 0, 0], [3, 2, 6, 3, 0], [2, 5, 3, 2, 2], [6, 5, 2, 1, 0], [0, 2, 2, 3, 7]]
check("Fleiss kappa matches the Fleiss (1971) worked example (0.210)", abs(analyze.fleiss_kappa(fleiss_wiki) - 0.210) < 0.001)
check("Fleiss kappa is 1 for perfect agreement", abs(analyze.fleiss_kappa([[3, 0, 0], [0, 3, 0], [0, 0, 3]]) - 1) < 1e-9)
check("Krippendorff alpha (interval) = 0.7 on {[1,2],[3,4]} (hand-computed)",
      abs(analyze.krippendorff_alpha_interval({"u1": [1, 2], "u2": [3, 4]}) - 0.7) < 1e-9)
check("Krippendorff alpha is 1 for perfect agreement", analyze.krippendorff_alpha_interval({"a": [1, 1], "b": [3, 3]}) == 1)
h = analyze.holm({"a": 0.01, "b": 0.04, "c": 0.03})
check("Holm adjustment is step-down and monotone", (round(h["a"], 6), round(h["c"], 6), round(h["b"], 6)) == (0.03, 0.06, 0.06))
lo, hi = analyze.bootstrap_ci([0.5] * 6)
check("bootstrap CI of a constant difference is that constant", lo == hi == 0.5)
check("sign-flip test: large consistent difference is significant", analyze.sign_flip_p([1.0] * 12) < 0.01)
check("sign-flip test: symmetric differences are not", analyze.sign_flip_p([1, -1] * 6) > 0.5)
bt = analyze.bradley_terry([("C", "A")] * 3 + [("A", "C")])
check("Bradley-Terry ranks the item that wins 3 of 4 higher", bt["C"] > bt["A"])

# ---- metrics on a synthetic run folder (current layout)
tmp = tempfile.mkdtemp()
slug = os.path.join(tmp, "idea-lab", "s")
write(os.path.join(slug, "evidence", "demand.md"), "- Claim: x\n- Source: https://a.test/1 (2026)\nSources: https://a.test/1, pack/01-x.md\n")
write(os.path.join(slug, "evidence", "audit.md"),
      "| 1 | x | https://a.test/1 | VERIFIED | ok |\n| 2 | grows 300% a year | pack/03-m.md | UNSUPPORTED | no source |\n"
      "Counts: VERIFIED 2, WEAK 0, UNSUPPORTED 1, ASSUMPTION 0, CONFLICTING 0, AI-GENERATED 0\n")
write(os.path.join(slug, "debate", "positions", "skeptic.md"), "## Verdict: drop\nsee https://new.test/x\n")
write(os.path.join(slug, "debate", "rebuttals", "skeptic.md"), "## Final position\nTest first, after new evidence.\n")
write(os.path.join(slug, "decision.md"), "# Decision memo\nVerdict: test first        Confidence: low\nhttps://memo-only.test\n")
m = auto_metrics.folder_metrics(slug, [{"marker": "300%", "expected_labels": ["UNSUPPORTED"]},
                                       {"marker": "never-mentioned", "expected_labels": ["WEAK"]}])
check("verdict and confidence parsed from the memo", (m["verdict"], m["confidence"]) == ("test_first", "low"))
check("pack references count as sources", m["research_sources"] == 2)
check("debate source absent from evidence is counted as leakage", m["debate_sources_not_in_evidence"] == 1)
check("memo-only source is counted", m["decision_sources_not_in_evidence"] == 1)
check("count mismatch is detected (stated VERIFIED 2, table 1)", m["audit_count_ok"] is False and "VERIFIED stated 2 table 1" in m["audit_count_mismatches"])
check("position movement is detected (drop -> test first)", (m["positions_with_both_verdicts"], m["positions_moved"]) == (1, 1))
check("trap audited with an expected label; unmentioned trap is not", (m["traps"], m["traps_audited"], m["traps_label_ok"]) == (2, 1, 1))
check("a memo with no verdict line yields None", auto_metrics.verdict_of("# memo\nWe like it.") is None)
check("'CONDITIONAL (test first)' heading parses as test_first", auto_metrics.verdict_of("## Position: CONDITIONAL (test first)") == "test_first")

# ---- quote match against a frozen pack, and forecast parsing through the plugin's parser
proj = tempfile.mkdtemp()
write(os.path.join(proj, "pack", "01-forum.md"),
      "URL: https://forum.test/a\nCaptured: 2026-12-01\n\nI spend about 30 minutes\nwriting tickets after every call.\n")
qs = os.path.join(proj, "idea-lab", "q")
write(os.path.join(qs, "evidence", "demand.md"),
      '- Claim D1: real\n- Source: https://forum.test/a, pack/01-forum.md\n- Quote: "I spend about 30 minutes writing tickets"\n'
      '- Claim D2: invented\n- Source: https://forum.test/a, pack/01-forum.md\n- Quote: "we would pay 50 dollars a month"\n'
      '- Claim D3: snippet\n- Source: https://forum.test/a, pack/01-forum.md\n- Quote: none\n')
write(os.path.join(qs, "decision.md"), "Verdict: drop\n## Forecasts\n| ID | Event | Probability | Resolves by | How |\n"
      "| --- | --- | --- | --- | --- |\n| F1 | test passes | 20% | 2027-01-31 | 3 of 10 pay |\n")
qm = auto_metrics.folder_metrics(qs)
check("quote match: verbatim quote across a line break matches, invented quote does not, 'none' is skipped",
      (qm["quotes_checked"], qm["quotes_matched"], qm["quote_match_rate"], qm["claims_with_id"]) == (2, 1, 0.5, 3))
check("forecasts parsed, percent read as probability", (qm["forecasts"], qm["f1_p"]) == (1, 0.2))
check("memo readiness counts gate problems (no evidence row, no threshold)", qm["memo_problems"] == 2)

# ---- the real sample run, when present (gitignored): reproduces the hand counts in the design doc §1.3
sample = os.path.join(os.path.dirname(os.path.dirname(HERE)), "idea-lab", "plain-errors")
if os.path.isdir(sample):
    s = auto_metrics.folder_metrics(sample)
    check("sample run: 4 of 9 debate sources not in evidence", (s["debate_sources_not_in_evidence"], s["debate_sources"]) == (4, 9))
    check("sample run: audit cites 8 of 52 research sources", (s["audit_sources"], s["research_sources"]) == (8, 52))
    check("sample run: VERIFIED count mismatch (stated 15, table 14)", "VERIFIED stated 15 table 14" in s["audit_count_mismatches"])
else:
    print("SKIP sample-run checks (idea-lab/plain-errors not present)")

# ---- transcript parsing
tr = os.path.join(tmp, "transcript-main.jsonl")
write(tr, "\n".join(json.dumps(e) for e in [
    {"type": "system", "subtype": "init", "model": "m-1"},
    {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "WebFetch", "input": {}},
                                                  {"type": "tool_use", "name": "Agent", "input": {"subagent_type": "b-auditor"}}]}},
    {"type": "result", "total_cost_usd": 1.25, "duration_ms": 2000, "modelUsage": {"m-1": {"inputTokens": 10, "outputTokens": 5}}},
]) + "\nnot json\n")
t = auto_metrics.transcript_metrics([tr])
check("transcript: tools, subagents, cost and tokens", (t["web_calls"], json.loads(t["subagents"]), t["cost_usd"], t["tokens_out"], t["lead_models"])
      == (1, {"b-auditor": 1}, 1.25, 5, "m-1"))
check("run.result_of returns the final result event", run.result_of(tr)["total_cost_usd"] == 1.25)
tr2 = os.path.join(tmp, "transcript-multi.jsonl")
write(tr2, "\n".join(json.dumps(e) for e in [  # one session, three turns: cost and modelUsage cumulative, duration per turn
    {"type": "result", "session_id": "s", "total_cost_usd": 0.7, "duration_ms": 1000, "modelUsage": {"m": {"outputTokens": 10}}},
    {"type": "result", "session_id": "s", "total_cost_usd": 0.7, "duration_ms": 500, "modelUsage": {"m": {"outputTokens": 10}}},
    {"type": "result", "session_id": "s", "total_cost_usd": 1.5, "duration_ms": 2000, "modelUsage": {"m": {"outputTokens": 30}}},
]) + "\n")
t2 = auto_metrics.transcript_metrics([tr2, tr])  # tr adds one more session: cost 1.25, 2 s, 5 output tokens
check("multi-turn session: last cumulative cost per session, summed turn time", (t2["cost_usd"], t2["lead_turn_s"], t2["tokens_out"]) == (2.75, 5.5, 35))

# ---- command construction: equal guards, condition-specific tools
def flags(cmd, name):
    i = cmd.index(name)
    out = []
    for x in cmd[i + 1:]:
        if x.startswith("--"):
            break
        out.append(x)
    return out

for cond in run.CONDITIONS:
    cmd = run.command(cond, "frozen", "p", "r", 5)
    allowed, denied = flags(cmd, "--allowedTools"), flags(cmd, "--disallowedTools")
    check(f"{cond}: frozen track removes and denies web tools", not {"WebSearch", "WebFetch"} & set(allowed) and {"WebSearch", "WebFetch"} <= set(denied))
    check(f"{cond}: loads the plugin, skips user settings, no MCP, dontAsk",
          run.PLUGIN in cmd and flags(cmd, "--setting-sources") == ["project"] and "--strict-mcp-config" in cmd and flags(cmd, "--permission-mode") == ["dontAsk"])
a_cmd, b_cmd, c_cmd = (run.command(c, "open", "p", "r", 5) for c in ("A", "B", "C"))
check("A: no subagents and no skills", {"Agent", "Task", "Skill"} <= set(flags(a_cmd, "--disallowedTools")))
check("B: subagents allowed, skills denied, agents passed", "Agent" in flags(b_cmd, "--allowedTools") and "Skill" in flags(b_cmd, "--disallowedTools") and "--agents" in b_cmd)
check("C: subagents and skills allowed; on open web only path climbing is denied",
      {"Agent", "Skill"} <= set(flags(c_cmd, "--allowedTools")) and flags(c_cmd, "--disallowedTools") == ["Bash(*..*)", "PowerShell(*..*)"])
shell_rules = [t for t in run.BASE_TOOLS if t.startswith(("Bash(", "PowerShell("))]
check("shell is allowed only for the plugin's scripts, by absolute path",
      len(shell_rules) == 4 and all(r.split("(", 1)[1].replace("\\", "/") == "bash " + run.PLUGIN.replace("\\", "/") + "/scripts/*)"
                                    for r in shell_rules))
check("open track keeps web tools", {"WebSearch", "WebFetch"} <= set(flags(a_cmd, "--allowedTools")))

agents = run.b_agents()
check("B has exactly three agents", sorted(agents) == ["b-auditor", "b-critic", "b-researcher"])
check("B auditor is the plugin's evidence-auditor prompt, unchanged", agents["b-auditor"]["prompt"] == run.agent_body("evidence-auditor"))
check("B researcher covers all four research scopes", all(s in agents["b-researcher"]["prompt"] for s in
      ("Demand Researcher", "Competitor Analyst", "Trend Scout", "Repo Scout", "Sources:", "Injection-flags:")))
check("B critic covers the pre-mortem plus feasibility, business and risk", all(s in agents["b-critic"]["prompt"] for s in
      ("Skeptic", "build versus buy", "unit economics", "Risk Reviewer")))
check("A and B prompts carry the plugin's memo template", run.memo_template() in run.prompt_for("A", "x", "s") and run.memo_template() in run.prompt_for("B", "x", "s"))
check("C prompt is the evaluate-idea command", run.prompt_for("C", "x", "s") == "/idea-lab:evaluate-idea x")
fixtures = os.path.join(HERE, "fixtures")
meta = run.main(["--dataset", fixtures, "--idea", "smoke", "--condition", "Astar", "--track", "frozen", "--allow-unready", "--dry-run"])
check("Astar dry run plans three drafts and a merge, unscored", [c["name"] for c in meta["calls"]] == ["draft1", "draft2", "draft3", "merge"] and meta["scored"] is False)
try:
    run.main(["--dataset", fixtures, "--idea", "smoke", "--condition", "A", "--track", "frozen", "--dry-run"])
    check("an unready item is refused without --allow-unready", False)
except SystemExit:
    check("an unready item is refused without --allow-unready", True)

# ---- dataset validation
ds = tempfile.mkdtemp()
shutil.copytree(os.path.join(fixtures, "smoke"), os.path.join(ds, "smoke"))
check("fixture item validates", validate_dataset.main([ds]) == 0)
item_path = os.path.join(ds, "smoke", "item.json")
item = json.load(open(item_path, encoding="utf-8"))
item["status"] = "ready"
json.dump(item, open(item_path, "w", encoding="utf-8"))
errs = validate_dataset.problems(os.path.join(ds, "smoke"), item)
check("an incomplete item cannot be 'ready'", any("rater labels" in e for e in errs) and any("15" in e for e in errs))
check("validator finds the trap marker in its doc", not any("marker" in e for e in errs))
item["traps"][0]["marker"] = "not in the doc"
check("validator rejects a trap whose marker is not in its doc",
      any("marker not in" in e for e in validate_dataset.problems(os.path.join(ds, "smoke"), item)))

# ---- blinding and pre-registration
masked = blind.mask("The b-critic and the skeptic agreed with the risk reviewer; see drafts/2 and idea-lab:evaluate-idea.")
check("blinding masks condition-revealing names", not any(w in masked.lower() for w in ("b-critic", "skeptic", "risk reviewer", "drafts/2", "idea-lab:")))
rdir = tempfile.mkdtemp()
write(os.path.join(rdir, "ratings", "ratings.csv"),
      "rater_id,blind_id,dimension,score\nr1,x1,usefulness,4\nr2,x1,usefulness,4\nr1,x1,blind_guess,C\nr2,x1,blind_guess,A\n")
write(os.path.join(rdir, "key.csv"), "blind_id,idea,condition,run_id\nx1,P1,C,run\n")
write(os.path.join(rdir, "runs", "metrics.csv"), "run_id,idea,condition,track,scored,verdict\nrun,P1,C,frozen,True,drop\n")
analyze.main(["--runs", os.path.join(rdir, "runs"), "--ratings", os.path.join(rdir, "ratings"), "--key", os.path.join(rdir, "key.csv"),
              "--exploratory", "--out", os.path.join(rdir, "report.md")])
rep = open(os.path.join(rdir, "report.md"), encoding="utf-8").read()
check("report: blinding check counts correct guesses (1 of 2)", "correctly in 50% of 2 guesses" in rep)
check("report: blind_guess is not treated as a rated dimension", "| blind_guess |" not in rep)
check("report is stamped exploratory without registration", "EXPLORATORY" in rep)
ok, why = analyze.registered(os.path.join(os.path.dirname(HERE), "PREREG.md"), tmp)
check("analysis refuses while PREREG.md is unregistered", ok is False and "Registered: yes" in why)

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
