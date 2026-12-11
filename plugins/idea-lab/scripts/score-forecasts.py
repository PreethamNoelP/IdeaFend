#!/usr/bin/env python3
"""Resolve and score the forecasts in idea-lab/decisions.jsonl.

  score-forecasts.py resolve <decision-id> <F#> <1|0|ambiguous|void> --evidence "<link or note>" [--resolver user]
  score-forecasts.py open        # forecasts past their resolve-by date with no resolution
  score-forecasts.py report      # Brier and log scores of resolved forecasts

Resolutions are appended as separate records; a forecast is resolved once (a second resolve is refused, so an outcome
cannot be quietly rewritten). 'ambiguous' and 'void' are recorded and excluded from scoring.
Calibration claims need data: the report shows a reliability table only from 50 resolved forecasts, and says so below that.
"""
import argparse, datetime, json, math, os, sys

MIN_FOR_RELIABILITY = 50


def jsonl_path(root):
    return os.path.join(root, "idea-lab", "decisions.jsonl")


def load(path):
    if not os.path.isfile(path):
        return [], {}
    decisions, resolutions = [], {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            rec = json.loads(line)
            if rec.get("type") == "resolution":
                resolutions[(rec["decision"], rec["forecast"])] = rec
            elif rec.get("type") == "decision":
                decisions.append(rec)
    return decisions, resolutions


def scored(decisions, resolutions):
    """[(decision, forecast, outcome 0/1)] for forecasts resolved as 0 or 1."""
    out = []
    for d in decisions:
        for f in d.get("forecasts", []):
            r = resolutions.get((d["id"], f["id"]))
            if r and r["outcome"] in (0, 1):
                out.append((d, f, r["outcome"]))
    return out


def brier(p, o):
    return (p - o) ** 2


def log_score(p, o):
    """Negative log-likelihood (lower is better); p is clipped away from 0 and 1."""
    p = min(max(p, 1e-6), 1 - 1e-6)
    return -math.log(p if o == 1 else 1 - p)


def report(decisions, resolutions):
    rows = scored(decisions, resolutions)
    lines = [f"Decisions logged: {len(decisions)}. Forecasts: {sum(len(d.get('forecasts', [])) for d in decisions)}. "
             f"Resolved and scorable: {len(rows)}."]
    if not rows:
        lines.append("Nothing to score yet: no forecast has resolved as 0 or 1.")
        return "\n".join(lines)
    b = sum(brier(f["p"], o) for _, f, o in rows) / len(rows)
    ls = sum(log_score(f["p"], o) for _, f, o in rows) / len(rows)
    base = sum(o for *_, o in rows) / len(rows)
    lines += [f"Mean Brier score: {b:.3f} (0 is perfect; always answering 0.5 scores 0.250).",
              f"Mean log score: {ls:.3f} (lower is better; always answering 0.5 scores {math.log(2):.3f}).",
              f"Observed frequency of 'yes': {base:.2f} across resolved forecasts.", "",
              "| decision | forecast | p | outcome | error (p - outcome) | Brier |", "| --- | --- | --- | --- | --- | --- |"]
    lines += [f"| {d['id']} | {f['id']}{' (conditional)' if f.get('conditional') else ''} | {f['p']:.2f} | {o} | {f['p'] - o:+.2f} | {brier(f['p'], o):.3f} |"
              for d, f, o in rows]
    lines.append("")
    if len(rows) < MIN_FOR_RELIABILITY:
        lines.append(f"Sample too small for a calibration claim: {len(rows)} of the {MIN_FOR_RELIABILITY} resolved forecasts needed "
                     "before a reliability table means anything. Do not tune prompts on these numbers.")
    else:
        lines += ["| p bin | forecasts | mean p | observed |", "| --- | --- | --- | --- |"]
        for lo in [i / 10 for i in range(10)]:
            inbin = [(f["p"], o) for _, f, o in rows if lo <= f["p"] < lo + 0.1 or (lo == 0.9 and f["p"] == 1)]
            if inbin:
                lines.append(f"| {lo:.1f}-{lo + 0.1:.1f} | {len(inbin)} | {sum(p for p, _ in inbin) / len(inbin):.2f} | "
                             f"{sum(o for _, o in inbin) / len(inbin):.2f} |")
    return "\n".join(lines)


def open_forecasts(decisions, resolutions, today):
    """[(decision_id, forecast_id, resolves_by)] past their date with no resolution record."""
    out = []
    for d in decisions:
        for f in d.get("forecasts", []):
            try:
                due = datetime.date.fromisoformat(f["resolves_by"])
            except (TypeError, ValueError):
                continue
            if due < today and (d["id"], f["id"]) not in resolutions:
                out.append((d["id"], f["id"], f["resolves_by"]))
    return out


def resolve(path, decisions, resolutions, decision_id, forecast_id, outcome, evidence, resolver, today):
    d = next((d for d in decisions if d["id"] == decision_id), None)
    if not d or not any(f["id"] == forecast_id for f in d.get("forecasts", [])):
        return f"no forecast {forecast_id} in decision {decision_id}"
    if (decision_id, forecast_id) in resolutions:
        return f"{decision_id} {forecast_id} is already resolved; resolutions are not rewritten"
    if not evidence.strip():
        return "say what the outcome rests on (--evidence)"
    value = {"1": 1, "0": 0, "yes": 1, "no": 0}.get(outcome.lower(), outcome.lower())
    if value not in (0, 1, "ambiguous", "void"):
        return "outcome must be 1, 0, ambiguous or void"
    rec = {"type": "resolution", "decision": decision_id, "forecast": forecast_id, "outcome": value,
           "resolved": today.isoformat(), "resolver": resolver, "evidence": evidence}
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    ap.add_argument("--today", help=argparse.SUPPRESS)  # tests
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("resolve")
    r.add_argument("decision")
    r.add_argument("forecast")
    r.add_argument("outcome")
    r.add_argument("--evidence", required=True)
    r.add_argument("--resolver", default="user")
    sub.add_parser("open")
    sub.add_parser("report")
    a = ap.parse_args(argv)
    today = datetime.date.fromisoformat(a.today) if a.today else datetime.date.today()
    path = jsonl_path(a.root)
    decisions, resolutions = load(path)
    if a.cmd == "resolve":
        err = resolve(path, decisions, resolutions, a.decision, a.forecast, a.outcome, a.evidence, a.resolver, today)
        if err:
            print(err, file=sys.stderr)
            return 1
        print(f"resolved {a.decision} {a.forecast}: {a.outcome}")
    elif a.cmd == "open":
        due = open_forecasts(decisions, resolutions, today)
        print("\n".join(f"{d} {f} (due {by})" for d, f, by in due) or "no forecasts are past due")
    else:
        print(report(decisions, resolutions))
    return 0


if __name__ == "__main__":
    sys.exit(main())
