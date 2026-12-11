#!/usr/bin/env python3
"""Statistics for the benchmark (docs/evaluation-design.md §4.4). Stdlib only.

  python eval/harness/analyze.py                       # needs a registered PREREG.md
  python eval/harness/analyze.py --exploratory         # anything else; the report is stamped EXPLORATORY

Inputs (any may be missing; sections without data are skipped, never filled in):
  eval/runs/metrics.csv      from auto_metrics.py
  eval/blind/key.csv         from blind.py
  eval/ratings/ratings.csv   rater_id, blind_id, dimension, score
  eval/ratings/pairs.csv     rater_id, idea, winner_blind_id, loser_blind_id
Unit of inference is the idea: per-idea means, paired across conditions, bootstrap CIs over ideas.
"""
import argparse, csv, datetime, glob, json, os, random, re, subprocess, sys
from collections import defaultdict

EVAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERDICT_ORDER = {"drop": 0, "test_first": 1, "pursue": 2}


# ---------- statistics ----------
def fleiss_kappa(table):
    """table: one row per subject, counts per category; every row must have the same number of raters."""
    rows = [r for r in table if sum(r) > 1]
    if not rows:
        return None
    n = sum(rows[0])
    if any(sum(r) != n for r in rows):
        raise ValueError("Fleiss kappa needs the same number of ratings per subject")
    N, k = len(rows), len(rows[0])
    p_j = [sum(r[j] for r in rows) / (N * n) for j in range(k)]
    P_i = [(sum(c * c for c in r) - n) / (n * (n - 1)) for r in rows]
    P_bar, P_e = sum(P_i) / N, sum(p * p for p in p_j)
    return None if P_e == 1 else (P_bar - P_e) / (1 - P_e)


def krippendorff_alpha_interval(units):
    """units: {unit_id: [values from different raters]} (missing raters omitted). Interval metric."""
    vals = [v for u in units.values() if len(u) > 1 for v in u]
    pairable = [u for u in units.values() if len(u) > 1]
    n = len(vals)
    if n < 2:
        return None
    d_o = sum(sum((a - b) ** 2 for i, a in enumerate(u) for j, b in enumerate(u) if i != j) / (len(u) - 1) for u in pairable) / n
    d_e = sum((a - b) ** 2 for i, a in enumerate(vals) for j, b in enumerate(vals) if i != j) / (n * (n - 1))
    return None if d_e == 0 else 1 - d_o / d_e


def bootstrap_ci(diffs, reps=10000, seed=0, alpha=0.05):
    """Percentile CI of the mean of paired per-idea differences."""
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(rng.choice(diffs) for _ in range(n)) / n for _ in range(reps))
    return means[int(reps * alpha / 2)], means[int(reps * (1 - alpha / 2)) - 1]


def sign_flip_p(diffs, reps=10000, seed=0):
    """Two-sided paired randomisation test (sign flips) for mean difference = 0."""
    rng = random.Random(seed)
    obs = abs(sum(diffs) / len(diffs))
    hits = sum(abs(sum(d if rng.random() < 0.5 else -d for d in diffs) / len(diffs)) >= obs - 1e-12 for _ in range(reps))
    return (hits + 1) / (reps + 1)


def holm(pvals):
    """{name: p} → {name: Holm-adjusted p}."""
    order = sorted(pvals, key=pvals.get)
    out, running, m = {}, 0.0, len(order)
    for i, name in enumerate(order):
        running = max(running, min(1.0, (m - i) * pvals[name]))
        out[name] = running
    return out


def bradley_terry(pairs, iters=200):
    """pairs: [(winner, loser)]. Returns {item: strength}, normalised to sum to the number of items (MM algorithm)."""
    items = sorted({x for p in pairs for x in p})
    wins = defaultdict(int)
    n = defaultdict(int)
    for w, l in pairs:
        wins[w] += 1
        n[frozenset((w, l))] += 1
    s = dict.fromkeys(items, 1.0)
    for _ in range(iters):
        new = {}
        for i in items:
            denom = sum(c / (s[i] + s[j]) for pair, c in n.items() if i in pair for j in pair if j != i)
            new[i] = (wins[i] + 0.5) / denom if denom else s[i]  # +0.5: keeps an all-loss item finite
        total = sum(new.values())
        s = {i: v * len(items) / total for i, v in new.items()}
    return s


# ---------- data ----------
def read_csv(path):
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def per_idea_means(rows, metric):
    """{condition: {idea: mean over reps}} for one numeric metric."""
    acc = defaultdict(lambda: defaultdict(list))
    for r in rows:
        v = num(r.get(metric))
        if v is not None:
            acc[r["condition"]][r["idea"]].append(v)
    return {c: {i: sum(v) / len(v) for i, v in ideas.items()} for c, ideas in acc.items()}


def paired(means, c1, c2):
    ideas = sorted(set(means.get(c1, {})) & set(means.get(c2, {})))
    return ideas, [means[c1][i] - means[c2][i] for i in ideas]


def registered(prereg, runs_dir):
    """PREREG.md says 'Registered: yes' and was committed before the earliest run started."""
    try:
        with open(prereg, encoding="utf-8") as fh:
            if not re.search(r"^Registered: yes\s*$", fh.read(), re.M):  # the status line itself, not the instructions
                return False, "PREREG.md is not marked 'Registered: yes'"
    except OSError:
        return False, "PREREG.md missing"
    ct = subprocess.run(["git", "-C", os.path.dirname(prereg), "log", "-1", "--format=%cI", "--", prereg],
                        capture_output=True, text=True).stdout.strip()
    if not ct:
        return False, "PREREG.md is not committed"
    starts = []
    for p in glob.glob(os.path.join(runs_dir, "*", "run.json")):
        with open(p, encoding="utf-8") as fh:
            meta = json.load(fh)
        if meta.get("scored"):
            starts.append(meta["started"])
    if starts and datetime.datetime.fromisoformat(ct) > datetime.datetime.fromisoformat(min(starts)):
        return False, f"PREREG.md was last committed {ct}, after the first scored run started {min(starts)}"
    return True, f"registered at {ct}"


# ---------- report ----------
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default=os.path.join(EVAL, "runs"))
    ap.add_argument("--ratings", default=os.path.join(EVAL, "ratings"))
    ap.add_argument("--key", default=os.path.join(EVAL, "blind", "key.csv"))
    ap.add_argument("--prereg", default=os.path.join(EVAL, "PREREG.md"))
    ap.add_argument("--track", default="frozen")
    ap.add_argument("--baseline", default="C", help="condition every other condition is compared with")
    ap.add_argument("--exploratory", action="store_true")
    ap.add_argument("--include-unscored", action="store_true")
    ap.add_argument("--out", default=os.path.join(EVAL, "report.md"))
    a = ap.parse_args(argv)

    ok, why = registered(a.prereg, a.runs)
    if not ok and not a.exploratory:
        sys.exit(f"refusing to analyse: {why}. Register PREREG.md first, or pass --exploratory.")
    rows = [r for r in read_csv(os.path.join(a.runs, "metrics.csv"))
            if r["track"] == a.track and (r["scored"] == "True" or a.include_unscored)]
    out = [f"# Benchmark report ({a.track} track)", "",
           f"Status: {'PRE-REGISTERED, ' + why if ok else 'EXPLORATORY: ' + why + '. Not evidence for or against any hypothesis.'}",
           f"Runs: {len(rows)}. Unit of inference: idea. CIs: 95% bootstrap over ideas. p: paired sign-flip test, Holm-adjusted.", ""]
    if not rows:
        out.append("No runs to analyse.")
    conds = sorted({r["condition"] for r in rows})

    # automatic metrics, paired against the baseline
    metrics = ["debate_sources_not_in_evidence", "decision_sources_not_in_evidence", "traps_label_ok", "quote_match_rate",
               "memo_problems", "web_calls",
               "cost_usd", "wall_s", "tokens_out", "words_total", "words_decision"]
    pvals, lines = {}, []
    for metric in metrics:
        means = per_idea_means(rows, metric)
        for c in conds:
            if c == a.baseline:
                continue
            ideas, d = paired(means, a.baseline, c)
            if len(d) < 2:
                continue
            lo, hi = bootstrap_ci(d)
            p = sign_flip_p(d)
            pvals[f"{metric}:{a.baseline}-{c}"] = p
            lines.append((metric, c, len(ideas), sum(d) / len(d), lo, hi, p))
    adj = holm(pvals) if pvals else {}
    if lines:
        out += ["## Automatic metrics (baseline minus condition)", "",
                "| metric | vs | ideas | mean diff | 95% CI | p (Holm) |", "| --- | --- | --- | --- | --- | --- |"]
        out += [f"| {m} | {c} | {n} | {md:.3f} | [{lo:.3f}, {hi:.3f}] | {adj[f'{m}:{a.baseline}-{c}']:.3f} |" for m, c, n, md, lo, hi, _ in lines]
        out.append("")

    # decision consistency across reruns
    out += ["## Verdict consistency across reruns", "", "| condition | ideas | Fleiss κ | modal agreement |", "| --- | --- | --- | --- |"]
    for c in conds:
        by_idea = defaultdict(list)
        for r in rows:
            if r["condition"] == c and r["verdict"] in VERDICT_ORDER:
                by_idea[r["idea"]].append(r["verdict"])
        reps = max((len(v) for v in by_idea.values()), default=0)
        table = [[v.count(k) for k in VERDICT_ORDER] for v in by_idea.values() if len(v) == reps and reps > 1]
        k = fleiss_kappa(table) if table else None
        modal = sum(max(t) / sum(t) for t in table) / len(table) if table else None
        out.append(f"| {c} | {len(table)} | {'n/a' if k is None else f'{k:.2f}'} | {'n/a' if modal is None else f'{modal:.2f}'} |")
    out.append("")

    # human ratings
    key = {r["blind_id"]: r for r in read_csv(a.key)}
    ratings = read_csv(os.path.join(a.ratings, "ratings.csv"))
    if ratings:
        out += ["## Human ratings", "", "| dimension | Krippendorff α (interval) | usable | " + " | ".join(conds) + " |",
                "| --- | --- | --- | " + " | ".join("---" for _ in conds) + " |"]
        for dim in sorted({r["dimension"] for r in ratings} - {"blind_guess"}):
            units = defaultdict(list)
            for r in ratings:
                if r["dimension"] == dim and num(r["score"]) is not None:
                    units[r["blind_id"]].append(num(r["score"]))
            alpha = krippendorff_alpha_interval(units)
            per = defaultdict(list)
            for bid, vs in units.items():
                if bid in key:
                    per[key[bid]["condition"]].append(sum(vs) / len(vs))
            cells = [f"{sum(per[c]) / len(per[c]):.2f}" if per[c] else "–" for c in conds]
            usable = "yes" if alpha is not None and alpha >= 0.667 else "exploratory"
            out.append(f"| {dim} | {'n/a' if alpha is None else f'{alpha:.2f}'} | {usable} | " + " | ".join(cells) + " |")
        out.append("")
        guesses = [(r["score"].strip(), key[r["blind_id"]]["condition"]) for r in ratings
                   if r["dimension"] == "blind_guess" and r["blind_id"] in key]
        if guesses:
            hit = sum(g == c for g, c in guesses) / len(guesses)
            out += [f"Blinding check: raters named the condition correctly in {hit:.0%} of {len(guesses)} guesses "
                    f"(chance is {1 / max(len(conds), 1):.0%}). Well above chance means ratings may reflect the condition, not the memo.", ""]
    pairs = read_csv(os.path.join(a.ratings, "pairs.csv"))
    if pairs and key:
        cp = [(key[p["winner_blind_id"]]["condition"], key[p["loser_blind_id"]]["condition"]) for p in pairs
              if p["winner_blind_id"] in key and p["loser_blind_id"] in key]
        bt = bradley_terry(cp)
        out += ["## Blind pairwise preference (Bradley–Terry strength)", "", "| condition | strength | comparisons |", "| --- | --- | --- |"]
        out += [f"| {c} | {s:.2f} | {sum(c in p for p in cp)} |" for c, s in sorted(bt.items(), key=lambda kv: -kv[1])]
        out.append("")
    with open(a.out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")
    print(f"report -> {a.out}")


if __name__ == "__main__":
    main()
