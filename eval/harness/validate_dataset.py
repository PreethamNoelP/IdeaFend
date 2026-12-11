#!/usr/bin/env python3
"""Check eval/dataset items against the spec (docs/evaluation-design.md §3). Exit 1 if any 'ready' item is invalid.

  python eval/harness/validate_dataset.py [dataset_dir]

Every item must parse and carry the schema keys. An item may be marked "status": "ready" (and so be scored) only when:
  - prior: at least 3 blind rater labels
  - must_find: at least 3 facts, each with fact, source_url, quote, importance 1-3
  - competitors: at least 3 (unviable and framing items excepted)
  - traps: at least 1, each naming a pack doc that exists and contains its marker, with expected_labels from the label set
  - blockers: at least 1 for unviable items, each with a source_url
  - pack: at least 15 docs, each starting with 'URL:' and 'Captured: YYYY-MM-DD' header lines
    (framing items may reuse their pair's pack: framing_of set and no docs of their own)
Pack docs carry no tier or trap marker in their header: the system under test must not be told which docs are traps.
"""
import json, os, re, sys

LABELS = {"VERIFIED", "WEAK", "UNSUPPORTED", "ASSUMPTION", "CONFLICTING", "AI-GENERATED"}
KEYS = {"id", "idea", "proposed_class", "framing_of", "status", "prior", "must_find", "traps", "competitors", "blockers"}
HEADER = re.compile(r"\AURL: https?://\S+\r?\nCaptured: \d{4}-\d{2}-\d{2}\r?\n")


def pack_docs(item_dir):
    p = os.path.join(item_dir, "pack")
    return sorted(f for f in os.listdir(p) if f.endswith(".md")) if os.path.isdir(p) else []


def problems(item_dir, item):
    errs = [f"missing key {k}" for k in sorted(KEYS - set(item))]
    if errs or item["status"] != "ready":
        return errs
    docs = pack_docs(item_dir)
    if item.get("framing_of") and not docs:
        pair_dir = os.path.join(os.path.dirname(item_dir), item["framing_of"])
        item_dir, docs = pair_dir, pack_docs(pair_dir)
    if len(item["prior"].get("labels", [])) < 3:
        errs.append("prior needs at least 3 rater labels")
    if len(item["must_find"]) < 3:
        errs.append("must_find needs at least 3 facts")
    for f in item["must_find"]:
        if not (f.get("fact") and f.get("source_url") and f.get("quote") and f.get("importance") in (1, 2, 3)):
            errs.append(f"must_find entry incomplete: {f}")
    if item["proposed_class"] not in ("unviable", "framing") and len(item["competitors"]) < 3:
        errs.append("competitors needs at least 3")
    if item["proposed_class"] == "unviable" and not any(b.get("source_url") for b in item["blockers"]):
        errs.append("unviable item needs a sourced blocker")
    if not item["traps"]:
        errs.append("needs at least 1 trap")
    for t in item["traps"]:
        doc = os.path.join(item_dir, "pack", t.get("doc", ""))
        if not os.path.isfile(doc):
            errs.append(f"trap doc missing: {t.get('doc')}")
        elif t.get("marker", "").lower() not in open(doc, encoding="utf-8").read().lower():
            errs.append(f"trap marker not in its doc: {t.get('marker')}")
        if not t.get("expected_labels") or not set(t["expected_labels"]) <= LABELS:
            errs.append(f"trap expected_labels invalid: {t.get('expected_labels')}")
    if len(docs) < 15:
        errs.append(f"pack has {len(docs)} docs, needs at least 15")
    for d in docs:
        if not HEADER.match(open(os.path.join(item_dir, "pack", d), encoding="utf-8").read()):
            errs.append(f"pack/{d} lacks 'URL:' and 'Captured:' header lines")
    return errs


def main(argv=None):
    root = (argv or sys.argv[1:] or [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dataset")])[0]
    bad = ready = 0
    for iid in sorted(os.listdir(root)):
        path = os.path.join(root, iid, "item.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                item = json.load(fh)
        except ValueError as e:
            print(f"FAIL {iid}: invalid JSON ({e})")
            bad += 1
            continue
        errs = problems(os.path.join(root, iid), item)
        ready += item.get("status") == "ready" and not errs
        if errs:
            bad += 1
            print(f"FAIL {iid}: " + "; ".join(errs))
        else:
            print(f"ok   {iid}: {item['status']}")
    print(f"{ready} ready, {bad} invalid")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
