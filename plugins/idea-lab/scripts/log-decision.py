#!/usr/bin/env python3
"""Log a finished decision memo: one JSON record in idea-lab/decisions.jsonl and one readable line in idea-lab/decisions.md.

  log-decision.py idea-lab/<slug> [--workflow evaluation] [--mode full|quick]

Refuses (exit 1) a memo whose forecasts or verdict cannot be scored later (see memo_parse.memo_problems).
The JSONL file is append-only: outcomes are added later as separate resolution records (score-forecasts.py resolve),
never by editing this record. The record freezes what was known at decision time: the forecasts, the verdict,
the audit counts, a hash of the evidence files and the plugin version.
"""
import argparse, datetime, glob, hashlib, json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import memo_parse as mp  # noqa: E402


def plugin_version():
    try:
        with open(os.path.join(os.path.dirname(HERE), ".claude-plugin", "plugin.json"), encoding="utf-8") as fh:
            return json.load(fh).get("version")
    except (OSError, ValueError):
        return None


def plugin_commit():
    try:
        r = subprocess.run(["git", "-C", HERE, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10)
        return r.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def evidence_snapshot(slug_dir):
    files = sorted(glob.glob(os.path.join(slug_dir, "evidence", "*.md")))
    h = hashlib.sha256()
    for f in files:
        h.update(os.path.basename(f).encode())
        with open(f, "rb") as fh:
            h.update(fh.read())
    final = [f for f in files if os.path.basename(f) == "audit-final.md"] or [f for f in files if os.path.basename(f) == "audit.md"]
    counts = None
    if final:
        with open(final[0], encoding="utf-8", errors="replace") as fh:
            counts, _ = mp.audit_counts(fh.read())
    return {"files": [os.path.basename(f) for f in files], "sha256": h.hexdigest() if files else None,
            "audit": os.path.basename(final[0]) if final else None, "label_counts": counts}


def first_line_after(text, prefix):
    m = re.search(r"^" + re.escape(prefix) + r"\s*(.*)$", text, re.M | re.I)
    return m.group(1).strip() if m else ""


def build_record(slug_dir, workflow, mode, today, existing_ids):
    with open(os.path.join(slug_dir, "decision.md"), encoding="utf-8") as fh:
        text = fh.read()
    errs = mp.memo_problems(text)
    if errs:
        raise ValueError("; ".join(errs))
    slug = os.path.basename(os.path.normpath(slug_dir))
    base = f"{today.isoformat()}-{slug}"
    rid, n = base, 2
    while rid in existing_ids:
        rid, n = f"{base}-{n}", n + 1
    return {
        "type": "decision", "id": rid, "created": today.isoformat(), "slug": slug,
        "workflow": workflow, "mode": mode, "verdict": mp.verdict(text),
        "protocol": {"plugin_version": plugin_version(), "commit": plugin_commit()},
        "evidence": evidence_snapshot(slug_dir),
        "experiment": first_line_after(text, "Cheapest test that could settle it (cost, time, pass bar):"),
        "deal_breakers": first_line_after(text, "Deal-breakers:"),
        "forecasts": mp.forecasts(text),
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("slug_dir")
    ap.add_argument("--workflow", default="evaluation")
    ap.add_argument("--mode", default="full", choices=("full", "quick"))
    ap.add_argument("--today", help=argparse.SUPPRESS)  # tests
    a = ap.parse_args(argv)
    today = datetime.date.fromisoformat(a.today) if a.today else datetime.date.today()
    lab = os.path.dirname(os.path.normpath(a.slug_dir))
    jsonl = os.path.join(lab, "decisions.jsonl")
    existing = set()
    if os.path.isfile(jsonl):
        with open(jsonl, encoding="utf-8") as fh:
            existing = {json.loads(l).get("id") for l in fh if l.strip()}
    try:
        rec = build_record(a.slug_dir, a.workflow, a.mode, today, existing)
    except (OSError, ValueError) as e:
        print(f"Not logged: decision.md cannot be scored later: {e}", file=sys.stderr)
        return 1
    with open(jsonl, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    f1 = next(f for f in rec["forecasts"] if f["id"] == "F1")
    line = (f"{rec['created']} | {rec['slug']} | {rec['workflow']} ({rec['mode']}) | {rec['verdict'].replace('_', ' ')} | "
            f"F1 p={f1['p']:.2f} by {f1['resolves_by']} | {rec['deal_breakers'][:160]} | outcome: pending\n")
    with open(os.path.join(lab, "decisions.md"), "a", encoding="utf-8") as fh:
        fh.write(line)
    print(f"logged {rec['id']}: {len(rec['forecasts'])} forecast(s), verdict {rec['verdict']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
