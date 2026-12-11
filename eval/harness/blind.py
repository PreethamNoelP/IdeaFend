#!/usr/bin/env python3
"""Blind the memos for human raters: copy each scored run's decision.md to eval/blind/<random>.md.

  python eval/harness/blind.py --rep 1 --track frozen

Writes eval/blind/memos/*.md (what raters see) and eval/blind/key.csv (blind_id → run; keep it away from raters).
Only decision.md is copied: raters judge the memo, not the folder. Lines that name the condition's machinery
(agent names, "b-critic", "drafts/") are masked. Structure still leaks ("all three reviewers agree"), so raters also
record a guess of the condition (dimension "blind_guess"); analyze.py reports how often they guess right.
"""
import argparse, csv, glob, json, os, random, re, secrets

EVAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REVEALING = re.compile(r"\b(b-(researcher|auditor|critic)|drafts?/\d|idea-lab:[\w-]+|demand-researcher|competitor-analyst|"
                       r"trend-scout|repo-scout|evidence-auditor|business[- ]analyst|risk[- ]reviewer|architect|investor|skeptic|"
                       r"critic|researcher|auditor|the panel|agents?)\b", re.I)


def mask(s):
    return REVEALING.sub("[reviewer]", s)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default=os.path.join(EVAL, "runs"))
    ap.add_argument("--out", default=os.path.join(EVAL, "blind"))
    ap.add_argument("--rep", type=int, default=1)
    ap.add_argument("--track", default="frozen")
    ap.add_argument("--include-unscored", action="store_true")
    a = ap.parse_args(argv)
    memos = os.path.join(a.out, "memos")
    os.makedirs(memos, exist_ok=True)
    rows = []
    for meta_path in sorted(glob.glob(os.path.join(a.runs, "*", "run.json"))):
        with open(meta_path, encoding="utf-8") as fh:
            meta = json.load(fh)
        if meta["rep"] != a.rep or meta["track"] != a.track or not (meta.get("scored") or a.include_unscored):
            continue
        src = os.path.join(os.path.dirname(meta_path), "project", "idea-lab", meta["slug"], "decision.md")
        if not os.path.isfile(src):
            continue
        blind_id = secrets.token_hex(4)
        with open(src, encoding="utf-8") as fh, open(os.path.join(memos, blind_id + ".md"), "w", encoding="utf-8") as out:
            out.write(mask(fh.read()))
        rows.append({"blind_id": blind_id, "idea": meta["idea"], "condition": meta["condition"], "run_id": meta["run_id"]})
    random.shuffle(rows)
    with open(os.path.join(a.out, "key.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["blind_id", "idea", "condition", "run_id"])
        w.writeheader()
        w.writerows(rows)
    # raters get idea → blind ids, without conditions
    with open(os.path.join(a.out, "assignments.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["idea", "blind_id"])
        for r in sorted(rows, key=lambda r: (r["idea"], r["blind_id"])):
            w.writerow([r["idea"], r["blind_id"]])
    print(f"{len(rows)} memos blinded -> {memos}")


if __name__ == "__main__":
    main()
