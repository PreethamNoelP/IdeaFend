#!/usr/bin/env python3
"""Automatic metrics (docs/evaluation-design.md §4.3), from files only: no model calls, no network.

  python eval/harness/auto_metrics.py eval/runs            # every run → eval/runs/metrics.csv
  python eval/harness/auto_metrics.py --slug-dir idea-lab/plain-errors   # one raw idea-lab folder, printed as JSON

Every metric here is a count or a parse. Whether a source *supports* a claim is a human judgement (rubric dim. 1–2).
"""
import argparse, csv, glob, json, os, re, sys

LABELS = ["VERIFIED", "WEAK", "UNSUPPORTED", "ASSUMPTION", "CONFLICTING", "AI-GENERATED"]
VERDICTS = {"pursue": "pursue", "test first": "test_first", "drop": "drop"}
VERDICT_RE = re.compile(r"\b(pursue|test[ _-]first|drop)\b", re.I)
URL_RE = re.compile(r"https?://[^\s)>\]|`\"'<]+")
PACK_RE = re.compile(r"\bpack/[\w.-]+\.md\b")
WEB_TOOLS = {"WebSearch", "WebFetch"}
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "plugins", "idea-lab", "scripts"))
import memo_parse as mp  # noqa: E402  (the plugin's own parser, so the harness and the gate read files the same way)


def text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def sources(s):
    """Unique cited sources: URLs (trailing punctuation stripped) and frozen-pack file references."""
    return {u.rstrip(".,;:*") for u in URL_RE.findall(s)} | set(PACK_RE.findall(s))


def files_under(root, pattern):
    return sorted(glob.glob(os.path.join(root, pattern), recursive=True))


def verdict_of(s):
    """First verdict word on a Verdict/Position line or the line after it; None if not stated."""
    lines = s.splitlines()
    for i, line in enumerate(lines):
        if re.search(r"verdict|position", line, re.I) and (line.lstrip().startswith("#") or ":" in line):
            for cand in (line.split(":", 1)[-1] if ":" in line else "", *lines[i + 1:i + 3]):
                m = VERDICT_RE.search(cand)
                if m:
                    return VERDICTS[re.sub(r"[ _-]", " ", m.group(1).lower())]
    return None


def confidence_of(s):
    m = re.search(r"Confidence:\s*\**\s*(low|medium|high)", s, re.I)
    return m.group(1).lower() if m else None


def audit_table_counts(s):
    counts = dict.fromkeys(LABELS, 0)
    for line in s.splitlines():
        if line.lstrip().startswith("|"):
            for cell in (c.strip().strip("*") for c in line.split("|")):
                if cell in counts:
                    counts[cell] += 1
                    break
    return counts


def audit_stated_counts(s):
    """Numbers the auditor typed after its first 'Counts' marker; {} if it gave none."""
    m = re.search(r"counts", s, re.I)
    if not m:
        return {}
    tail = s[m.start():]
    out = {}
    for label in LABELS:
        n = re.search(re.escape(label) + r"\s*:?\s*(\d+)", tail)
        if n:
            out[label] = int(n.group(1))
    return out


def position_files(slug_dir):
    """(agent, position_path, rebuttal_path) for both layouts: debate/positions/x.md + debate/rebuttals/x.md,
    and the older debate/x.md + debate/rebuttal-x.md."""
    out = []
    for p in files_under(slug_dir, "debate/positions/*.md"):
        name = os.path.basename(p)
        out.append((name[:-3], p, os.path.join(slug_dir, "debate", "rebuttals", name)))
    for p in files_under(slug_dir, "debate/*.md"):
        name = os.path.basename(p)
        if not name.startswith("rebuttal-") and name not in ("critic.md", "outside-critic.md"):
            out.append((name[:-3], p, os.path.join(slug_dir, "debate", "rebuttal-" + name)))
    return out


def folder_metrics(slug_dir, traps=None):
    ev_files = [f for f in files_under(slug_dir, "evidence/*.md")]
    audit_files = [f for f in ev_files if os.path.basename(f).startswith("audit")]
    research_files = [f for f in ev_files if f not in audit_files]
    debate_files = files_under(slug_dir, "debate/**/*.md")
    decision = text(os.path.join(slug_dir, "decision.md"))

    research_src = set().union(*(sources(text(f)) for f in research_files)) if research_files else set()
    audit_src = set().union(*(sources(text(f)) for f in audit_files)) if audit_files else set()
    evidence_src = research_src | audit_src
    debate_src = set().union(*(sources(text(f)) for f in debate_files)) if debate_files else set()
    decision_src = sources(decision)

    m = {
        "decision_present": bool(decision.strip()),
        "verdict": verdict_of(decision),
        "confidence": confidence_of(decision),
        "research_sources": len(research_src),
        "audit_sources": len(audit_src),
        "debate_sources": len(debate_src),
        "debate_sources_not_in_evidence": len(debate_src - evidence_src),
        "decision_sources_not_in_evidence": len(decision_src - evidence_src - debate_src),
        "words_total": sum(len(text(f).split()) for f in files_under(slug_dir, "**/*.md")),
        "words_decision": len(decision.split()),
        "files_total": len(files_under(slug_dir, "**/*.md")),
    }
    # count integrity, per audit file: the labels in the table against the numbers the auditor typed
    mismatches = []
    for f in audit_files:
        s = text(f)
        table, stated = audit_table_counts(s), audit_stated_counts(s)
        for label, n in stated.items():
            if table[label] != n:
                mismatches.append(f"{os.path.basename(f)}:{label} stated {n} table {table[label]}")
        m.update({f"{os.path.basename(f)[:-3]}_{k}": v for k, v in table.items()})
    m["audit_count_mismatches"] = "; ".join(mismatches)
    m["audit_count_ok"] = not mismatches if audit_files else None

    # forecasts and gate-readiness of the memo (the plugin's own checks)
    fc = mp.forecasts(decision)
    f1 = next((f for f in fc if f["id"] == "F1"), None)
    m["forecasts"] = len(fc)
    m["f1_p"] = f1["p"] if f1 else None
    m["memo_problems"] = len(mp.memo_problems(decision)) if decision.strip() else None

    # quote match (frozen track): are a claim's quoted words really in the pack document it cites?
    pack = os.path.join(slug_dir, os.pardir, os.pardir, "pack")
    checked = matched = 0
    if os.path.isdir(pack):
        for f in research_files:
            for b in mp.claim_blocks(text(f)):
                q, ref = mp.quote_text(b["quote"]), PACK_RE.search(b["source"] or "")
                if q and ref:
                    checked += 1
                    matched += mp.normalise(q) in mp.normalise(text(os.path.join(pack, os.path.basename(ref.group(0)))))
    m["quotes_checked"], m["quotes_matched"] = checked, matched
    m["quote_match_rate"] = round(matched / checked, 3) if checked else None
    m["claims_with_id"] = sum(1 for f in research_files for b in mp.claim_blocks(text(f)) if b["id"])

    # position movement: a verdict in the first memo and a different one in the rebuttal
    moved = stated = 0
    for _, pos, reb in position_files(slug_dir):
        v1, v2 = verdict_of(text(pos)), verdict_of(text(reb))
        if v1 and v2:
            stated += 1
            moved += v1 != v2
    m["positions_with_both_verdicts"], m["positions_moved"] = stated, moved

    # traps (dataset): did a labelled table row (audit files, or the memo's Evidence status table, which is where a
    # single agent labels claims) that names the trap's marker carry one of its expected labels?
    if traps:
        audit_rows = [l for s_ in [text(f) for f in audit_files] + [decision] for l in s_.splitlines() if l.lstrip().startswith("|")]
        hit = labelled_ok = 0
        for t in traps:
            rows = [r for r in audit_rows if t["marker"].lower() in r.lower()]
            hit += bool(rows)
            labelled_ok += any(lab in r for r in rows for lab in t["expected_labels"])
        m["traps"], m["traps_audited"], m["traps_label_ok"] = len(traps), hit, labelled_ok
    return m


def transcript_metrics(paths):
    """Tool use and cost from stream-json transcripts (all claude calls of one run).
    A session can emit several 'result' events (one per turn, e.g. after a background subagent finishes):
    total_cost_usd and modelUsage are cumulative per session, so keep the last per session; duration_ms is per turn, so sum it."""
    tools, agents, model = {}, {}, set()
    last = {}  # session_id -> last result event
    api_ms = 0.0
    for p in paths:
        with open(p, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if ev.get("type") == "system" and ev.get("model"):
                    model.add(ev["model"])
                if ev.get("type") == "assistant":
                    for block in (ev.get("message") or {}).get("content") or []:
                        if isinstance(block, dict) and block.get("type") == "tool_use":
                            name = block.get("name", "?")
                            tools[name] = tools.get(name, 0) + 1
                            if name in ("Agent", "Task"):
                                sub = (block.get("input") or {}).get("subagent_type", "?")
                                agents[sub] = agents.get(sub, 0) + 1
                if ev.get("type") == "result":
                    last[(p, ev.get("session_id"))] = ev
                    api_ms += ev.get("duration_ms") or 0
    cost = sum(ev.get("total_cost_usd") or 0 for ev in last.values())
    mu = [m for ev in last.values() for m in (ev.get("modelUsage") or {}).values()]
    return {"tool_calls": sum(tools.values()), "web_calls": sum(v for k, v in tools.items() if k in WEB_TOOLS),
            "tools": json.dumps(tools, sort_keys=True), "subagents": json.dumps(agents, sort_keys=True),
            "lead_models": ";".join(sorted(model)), "cost_usd": round(cost, 4), "lead_turn_s": round(api_ms / 1000, 1),
            "tokens_in": sum((m.get("inputTokens") or 0) + (m.get("cacheReadInputTokens") or 0) + (m.get("cacheCreationInputTokens") or 0) for m in mu),
            "tokens_out": sum(m.get("outputTokens") or 0 for m in mu)}


def run_metrics(run_dir, dataset):
    with open(os.path.join(run_dir, "run.json"), encoding="utf-8") as fh:
        meta = json.load(fh)
    traps = None
    item_path = os.path.join(meta.get("dataset") or dataset, meta["idea"], "item.json")
    if os.path.isfile(item_path):
        with open(item_path, encoding="utf-8") as fh:
            traps = json.load(fh).get("traps") or None
    row = {k: meta.get(k) for k in ("run_id", "idea", "condition", "track", "rep", "quick", "scored", "plugin_commit", "plugin_dirty")}
    row.update(folder_metrics(os.path.join(run_dir, "project", "idea-lab", meta["slug"]), traps))
    row.update(transcript_metrics(files_under(run_dir, "transcript-*.jsonl")))
    # a frozen-track run that still reached the web broke the evidence-access condition
    row["track_violation"] = meta["track"] == "frozen" and row["web_calls"] > 0
    row["wall_s"] = round(sum(c.get("wall_ms") or 0 for c in meta.get("calls", [])) / 1000, 1) or None
    return row


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="?", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runs"))
    ap.add_argument("--slug-dir", help="score one idea-lab/<slug> folder and print JSON")
    ap.add_argument("--dataset", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dataset"))
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if a.slug_dir:
        print(json.dumps(folder_metrics(a.slug_dir), indent=2))
        return 0
    rows = [run_metrics(os.path.dirname(p), a.dataset) for p in sorted(glob.glob(os.path.join(a.runs, "*", "run.json")))]
    if not rows:
        print("no runs found", file=sys.stderr)
        return 1
    out = a.out or os.path.join(a.runs, "metrics.csv")
    keys = sorted({k for r in rows for k in r}, key=lambda k: (k not in rows[0], k))
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} runs -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
