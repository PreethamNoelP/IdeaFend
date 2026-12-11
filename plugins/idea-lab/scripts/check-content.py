#!/usr/bin/env python3
"""Content checks the evidence gate runs on top of its section checks (require-evidence.sh).

  check-content.py <file>...      exit 2 and list problems on stderr if any file fails

- decision.md: a verdict, at least one labelled Evidence-status row, a validation threshold (or "none identified"),
  and a Forecasts table with F1, probabilities strictly between 0 and 1, ISO resolve-by dates and resolution criteria.
  The empty template fails.
- audit*.md: the typed Counts: line must equal the labels actually in the table.
- other evidence/*.md: every claim with a web source must say Tier:, Opened: and Quote: (Quote may be "none" when Opened is snippet).
"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memo_parse as mp  # noqa: E402


def problems(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError as e:
        return [f"cannot read ({e})"]
    name = os.path.basename(path)
    if name == "decision.md":
        return mp.memo_problems(text)
    if name.startswith("audit"):
        table, stated = mp.audit_counts(text)
        if stated is None:
            return []  # the section gate reports a missing Counts: line
        return [f"Counts: says {l} {stated[l]} but the table has {table[l]}" for l in mp.LABELS if stated[l] != table[l]]
    errs = []
    for b in mp.claim_blocks(text):
        if not (b["source"] and "http" in b["source"]):
            continue
        label = b["id"] or b["claim"][:40]
        if not b["id"]:
            errs.append(f"claim '{label}' has no ID (write '- Claim D1: ...')")
        if (b["tier"] or "").lower().split(" ")[0] not in mp.TIERS:
            errs.append(f"{label}: Tier must be one of {', '.join(sorted(mp.TIERS))}")
        opened = (b["opened"] or "").lower()
        if not (opened.startswith("yes") or opened.startswith("snippet")):
            errs.append(f"{label}: Opened must be 'yes' or 'snippet'")
        if b["quote"] is None or (opened.startswith("yes") and not mp.quote_text(b["quote"])):
            errs.append(f"{label}: Quote must hold the exact words from the page (or 'none' for a snippet)")
    return errs


def main(argv):
    bad = False
    for path in argv:
        errs = problems(path)
        if errs:
            bad = True
            print(f" - {path}: " + "; ".join(errs), file=sys.stderr)
    return 2 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
