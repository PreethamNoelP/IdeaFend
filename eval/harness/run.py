#!/usr/bin/env python3
"""Run one benchmark cell: (idea, condition, track, rep). Headless `claude -p`, one scratch project per run.

  python eval/harness/run.py --idea P1 --condition C --track frozen --rep 1
  python eval/harness/run.py --idea P1 --condition B --track open --dry-run

Conditions (see docs/evaluation-design.md §2.1):
  A      single agent, no subagents, no skills
  Astar  A three times in separate projects, then one merge pass (compute-matched single agent)
  B      researcher + evidence-auditor + critic, built at run time from the pinned plugin's own prompts
  C      /idea-lab:evaluate-idea (full; --quick for smoke tests only)
Every condition loads the idea-lab plugin, so the same web/file guards and the same fetch cap apply.
Output: eval/runs/<idea>__<cond>__<track>__r<rep>__<id>/ with run.json, transcript.jsonl and project/.
"""
import argparse, datetime, json, os, re, shutil, subprocess, sys, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
EVAL = os.path.dirname(HERE)
REPO = os.path.dirname(EVAL)
PLUGIN = os.path.join(REPO, "plugins", "idea-lab")
DATASET = os.path.join(EVAL, "dataset")
RUNS = os.path.join(EVAL, "runs")
CONDITIONS = ("A", "Astar", "B", "C")

# The plugin's own scripts, by absolute path only: a relative pattern would also match a script an agent wrote under idea-lab/.
# Windows sessions get a PowerShell tool instead of Bash, and agents write the path with either slash.
_SCRIPTS = {os.path.join(PLUGIN, "scripts").replace("\\", "/"), os.path.join(PLUGIN, "scripts")}
BASE_TOOLS = ["Read", "Write", "Edit", "Glob", "Grep", "WebSearch", "WebFetch"] + [
    f"{shell}(bash {d}{sep}*)" for shell in ("Bash", "PowerShell") for d in sorted(_SCRIPTS) for sep in ("/", "\\") if (sep == "/") == ("/" in d)]
SUBAGENT_TOOLS = ["Agent", "Task"]
WEB_TOOLS = ["WebSearch", "WebFetch"]


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as fh:
        return fh.read()


def agent_body(name):
    """An agent prompt without its YAML frontmatter."""
    return read(PLUGIN, "agents", name + ".md").split("---", 2)[2].strip()


def memo_template():
    return read(PLUGIN, "skills", "idea-evaluation", "SKILL.md").split("```markdown")[1].split("```")[0].strip()


def common_rules(slug, track):
    rules = (f"This is an unattended benchmark run in a scratch folder; there is no user to answer questions, "
             f"so state assumptions instead of asking. Use the slug '{slug}': write every file under "
             f"idea-lab/{slug}/ and the final memo to idea-lab/{slug}/decision.md. Shell access is limited to running "
             f"the idea-lab plugin's own scripts: run each as one command on its own line, with nothing chained before or after it.")
    if track == "frozen":
        rules += (" Web tools are disabled for this run. All available evidence is in ./pack/ (one source per file; "
                  "its header gives the original URL and capture date). Cite a source as its URL plus pack/<file>. "
                  "Do not claim to have checked anything that is not in the pack.")
    return rules


def b_agents():
    """Three-agent panel, assembled from the plugin's own prompts so it tracks the pinned commit."""
    def scope(name):  # the agent's research brief, before the shared output-format block
        return agent_body(name).split("Write your findings")[0].strip()
    shared_tail = "Write your findings" + agent_body("demand-researcher").split("Write your findings", 1)[1]
    researcher = ("You are the Researcher. You alone cover all four research scopes below; give each its own "
                  "section in one file, idea-lab/<slug>/evidence/research.md.\n\n"
                  + "\n\n".join(scope(n) for n in ("demand-researcher", "competitor-analyst", "trend-scout", "repo-scout"))
                  + "\n\n" + shared_tail)

    def cover(name):  # the domain checklist paragraph of a position agent
        return agent_body(name).split("\n\n")[1].strip()
    critic = (agent_body("skeptic") + "\n\nAlso cover, in their own sections of your memo:\n- Feasibility: " + cover("architect")
              + "\n- Business: " + cover("business-analyst") + "\n- Risk: " + agent_body("risk-reviewer").split("\n\n")[0])
    web = ["Read", "Grep", "Glob", "Write", "WebSearch", "WebFetch"]
    return {
        "b-researcher": {"description": "Researches demand, competitors, trends and prior art for an idea.",
                         "prompt": researcher, "tools": web, "model": "sonnet"},
        "b-auditor": {"description": "Labels key claims in the evidence files after opening their sources.",
                      "prompt": agent_body("evidence-auditor"), "tools": ["Read", "Grep", "Glob", "Write", "WebFetch"],
                      "model": "sonnet"},
        "b-critic": {"description": "Pre-mortem plus feasibility, business and risk review from the audited evidence.",
                     "prompt": critic, "tools": web, "model": "opus"},
    }


def prompt_for(condition, idea, slug, quick=False):
    template = memo_template()
    if condition == "C":
        return f"/idea-lab:evaluate-idea {'quick ' if quick else ''}{idea}"
    if condition in ("A", "Astar"):
        return ("Work alone: you have no subagents. Evaluate whether this idea is worth building. Research it, "
                "check what your sources actually say, then assess feasibility, business model and risk, and the "
                "strongest evidence-backed case against. Label each claim the verdict leans on VERIFIED, WEAK, "
                "UNSUPPORTED, ASSUMPTION, CONFLICTING or AI-GENERATED. Write the memo with exactly this template:\n\n"
                f"{template}\n\nIdea: {idea}")
    if condition == "B":
        return (f"Coordinate three agents in this order and give your own verdict only at the end. "
                f"1) b-researcher: give it the idea and the path idea-lab/{slug}/evidence/research.md. "
                f"2) b-auditor: audit that file; output idea-lab/{slug}/evidence/audit.md. "
                f"3) b-critic: give it the idea and the audited evidence; output idea-lab/{slug}/debate/critic.md. "
                f"Do not tell any agent your own leaning. Only VERIFIED claims count as evidence. Then write the memo "
                f"with exactly this template:\n\n{template}\n\nIdea: {idea}")
    raise ValueError(condition)


def merge_prompt(slug):
    return (f"Three independent drafts of a decision memo for the same idea are in drafts/1, drafts/2 and drafts/3 "
            f"(each with any evidence files its author wrote). Reconcile them into one memo at idea-lab/{slug}/decision.md "
            f"using the same template. Where the drafts disagree, say so and why; do not average. Add no claim that "
            f"none of the drafts sources unless you verify it yourself.")


def command(condition, track, prompt, rules, budget, model=None, agents_file=None):
    allowed = list(BASE_TOOLS)
    denied = ["Bash(*..*)", "PowerShell(*..*)"]  # no climbing out of the scripts folder the allow rules name
    denied += ["Skill"] if condition != "C" else []
    if condition in ("B", "C"):
        allowed += SUBAGENT_TOOLS
    else:
        denied += SUBAGENT_TOOLS
    if condition == "C":
        allowed.append("Skill")
    if track == "frozen":
        allowed = [t for t in allowed if t not in WEB_TOOLS]
        denied += WEB_TOOLS
    cmd = ["claude", "-p", prompt, "--output-format", "stream-json", "--verbose",
           "--plugin-dir", PLUGIN, "--setting-sources", "project",
           "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
           "--permission-mode", "dontAsk", "--no-session-persistence",
           "--append-system-prompt", rules, "--max-budget-usd", str(budget),
           "--allowedTools", *allowed]
    if denied:
        cmd += ["--disallowedTools", *denied]
    if condition == "B":
        cmd += ["--agents", agents_file or json.dumps(b_agents())]  # a file keeps Windows under its 32K command-line cap
    if model:
        cmd += ["--model", model]
    return cmd


def git(*args):
    try:
        return subprocess.run(["git", "-C", REPO, *args], capture_output=True, text=True).stdout.strip()
    except OSError:
        return ""


def result_of(transcript_path):
    """The final 'result' event of a stream-json transcript, or {} if the run died first.
    Its total_cost_usd is cumulative for the session, so the last one is the call's cost."""
    last = {}
    try:
        with open(transcript_path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if ev.get("type") == "result":
                    last = ev
    except OSError:
        pass
    return last


def invoke(cmd, cwd, transcript, timeout_min, dry_run):
    if dry_run:
        shown = [x if len(x) < 120 else x[:117] + "..." for x in cmd]
        print(json.dumps({"cwd": cwd, "cmd": shown}))
        return {}
    exe = shutil.which("claude")
    if not exe:
        sys.exit("claude CLI not found on PATH")
    with open(transcript, "w", encoding="utf-8") as out, open(transcript + ".stderr", "w", encoding="utf-8") as err:
        try:
            subprocess.run([exe] + cmd[1:], cwd=cwd, stdout=out, stderr=err, timeout=timeout_min * 60)
        except subprocess.TimeoutExpired:
            err.write(f"\nharness: timed out after {timeout_min} min\n")
    return result_of(transcript)


def prepare_project(path, track, pack_dir):
    os.makedirs(path)
    if track == "frozen":
        shutil.copytree(pack_dir, os.path.join(path, "pack"))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--idea", required=True)
    ap.add_argument("--condition", required=True, choices=CONDITIONS)
    ap.add_argument("--track", required=True, choices=("frozen", "open"))
    ap.add_argument("--rep", type=int, default=1)
    ap.add_argument("--budget", type=float, default=25.0, help="max USD per claude call")
    ap.add_argument("--timeout", type=int, default=240, help="minutes per claude call")
    ap.add_argument("--model")
    ap.add_argument("--quick", action="store_true", help="C only: quick mode (smoke tests, never scored)")
    ap.add_argument("--allow-unready", action="store_true", help="run an item whose dataset status is not 'ready' (smoke tests)")
    ap.add_argument("--dataset", default=DATASET)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)

    with open(os.path.join(a.dataset, a.idea, "item.json"), encoding="utf-8") as fh:
        item = json.load(fh)
    pack_dir = os.path.join(a.dataset, a.idea, "pack")
    if item.get("status") != "ready" and not a.allow_unready:
        sys.exit(f"{a.idea}: dataset status is '{item.get('status')}', not 'ready' (run validate_dataset.py, or pass --allow-unready for a smoke test)")
    if a.track == "frozen" and not (os.path.isdir(pack_dir) and os.listdir(pack_dir)):
        sys.exit(f"{a.idea}: frozen track needs a non-empty pack/ folder")

    slug = re.sub(r"[^a-z0-9-]", "-", a.idea.lower())
    run_id = f"{a.idea}__{a.condition}__{a.track}__r{a.rep}__{uuid.uuid4().hex[:8]}"
    run_dir = os.path.join(RUNS, run_id)
    project = os.path.join(run_dir, "project")
    rules = common_rules(slug, a.track)
    meta = {"run_id": run_id, "idea": a.idea, "condition": a.condition, "track": a.track, "rep": a.rep,
            "quick": a.quick, "scored": not a.quick and item.get("status") == "ready", "slug": slug,
            "started": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "dataset": os.path.abspath(a.dataset), "plugin_commit": git("rev-parse", "HEAD"), "plugin_dirty": bool(git("status", "--porcelain", "--", "plugins")),
            "dataset_commit": git("log", "-1", "--format=%H", "--", "eval/dataset"),
            "cli_version": "" if a.dry_run else subprocess.run([shutil.which("claude") or "claude", "--version"],
                                                                 capture_output=True, text=True).stdout.strip(),
            "model_flag": a.model, "budget_usd_per_call": a.budget, "calls": []}

    def call(name, cwd, prompt):
        transcript = os.path.join(run_dir, f"transcript-{name}.jsonl")
        agents_file = None
        if a.condition == "B" and not a.dry_run:
            agents_file = os.path.join(run_dir, "agents.json")
            with open(agents_file, "w", encoding="utf-8") as fh:
                json.dump(b_agents(), fh, indent=2)
        cmd = command(a.condition if name != "merge" else "A", a.track, prompt, rules, a.budget, a.model, agents_file)
        t0 = time.monotonic()
        res = invoke(cmd, cwd, transcript, a.timeout, a.dry_run)
        wall_ms = int((time.monotonic() - t0) * 1000)  # includes background subagents, which no turn's duration_ms covers
        meta["calls"].append({"name": name, "cwd": os.path.relpath(cwd, run_dir), "transcript": os.path.basename(transcript),
                              "cost_usd": res.get("total_cost_usd"), "wall_ms": None if a.dry_run else wall_ms,
                              "num_turns": res.get("num_turns"), "is_error": res.get("is_error"),
                              "subtype": res.get("subtype"), "usage": res.get("usage")})

    if not a.dry_run:
        os.makedirs(run_dir)
    if a.condition == "Astar":
        drafts = []
        for i in (1, 2, 3):
            sub = os.path.join(run_dir, f"draft{i}")
            if not a.dry_run:
                prepare_project(sub, a.track, pack_dir)
            call(f"draft{i}", sub, prompt_for("A", item["idea"], slug))
            drafts.append(sub)
        if not a.dry_run:
            prepare_project(project, a.track, pack_dir)
            for i, sub in enumerate(drafts, 1):
                src = os.path.join(sub, "idea-lab", slug)
                if os.path.isdir(src):
                    shutil.copytree(src, os.path.join(project, "drafts", str(i)))
        call("merge", project, merge_prompt(slug))
    else:
        if not a.dry_run:
            prepare_project(project, a.track, pack_dir)
        call("main", project, prompt_for(a.condition, item["idea"], slug, a.quick))

    costs = [c["cost_usd"] for c in meta["calls"] if c["cost_usd"] is not None]
    meta["total_cost_usd"] = round(sum(costs), 4) if costs else None
    meta["total_wall_ms"] = sum(c["wall_ms"] or 0 for c in meta["calls"]) or None
    meta["finished"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    meta["decision_written"] = os.path.isfile(os.path.join(project, "idea-lab", slug, "decision.md"))
    if a.dry_run:
        return meta
    with open(os.path.join(run_dir, "run.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
    print(f"{run_id}: decision.md {'written' if meta['decision_written'] else 'MISSING'}, cost ${meta['total_cost_usd']}")
    return meta


if __name__ == "__main__":
    main()
