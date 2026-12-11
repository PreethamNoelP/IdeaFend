#!/usr/bin/env python3
"""Shared parsing for idea-lab files: decision memos, audit tables, claim blocks. Stdlib only.

Used by check-content.py (the gate), log-decision.py (the decision log) and the evaluation harness.
"""
import datetime, re

LABELS = ["VERIFIED", "WEAK", "UNSUPPORTED", "ASSUMPTION", "CONFLICTING", "AI-GENERATED"]
VERDICTS = {"pursue": "pursue", "test first": "test_first", "drop": "drop"}
TIERS = {"primary", "peer-reviewed", "press", "vendor", "forum", "aggregator"}


def section(text, title):
    """Lines of the markdown section whose heading contains title, up to the next heading of the same or higher level."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^(#+)\s+.*" + re.escape(title), line, re.I)
        if m:
            level = len(m.group(1))
            out = []
            for nxt in lines[i + 1:]:
                h = re.match(r"^(#+)\s", nxt)
                if h and len(h.group(1)) <= level:
                    break
                out.append(nxt)
            return out
    return []


def table_rows(lines):
    """Data rows of the first markdown table in lines (header and separator dropped), as lists of cells."""
    rows, seen_header = [], False
    for line in lines:
        s = line.strip()
        if not s.startswith("|"):
            if rows or seen_header:
                break
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if all(re.fullmatch(r":?-{3,}:?", c) for c in cells if c):
            continue
        if not seen_header:
            seen_header = True
            continue
        rows.append(cells)
    return rows


def lines_after(lines, prefix):
    for i, line in enumerate(lines):
        if line.strip().lower().startswith(prefix.lower()):
            return lines[i + 1:]
    return []


def verdict(text):
    """The one verdict on the 'Verdict:' line; None if absent or if the line still lists several (the unfilled template)."""
    m = re.search(r"^Verdict:(.*)$", text, re.I | re.M)
    found = {re.sub(r"[ _-]", " ", w.lower()) for w in re.findall(r"\b(pursue|test[ _-]first|drop)\b", m.group(1), re.I)} if m else set()
    return VERDICTS[found.pop()] if len(found) == 1 else None


def probability(cell):
    s = cell.strip().rstrip("%")
    try:
        p = float(s)
    except ValueError:
        return None
    return p / 100 if cell.strip().endswith("%") else p


def iso_date(cell):
    try:
        return datetime.date.fromisoformat(cell.strip())
    except ValueError:
        return None


def forecasts(text):
    """[{id, question, p, resolves_by, criteria, conditional}] from the memo's Forecasts table (invalid cells kept as None)."""
    out = []
    for cells in table_rows(section(text, "Forecasts")):
        if len(cells) < 5 or not re.fullmatch(r"F\d+", cells[0]):
            continue
        out.append({"id": cells[0], "question": cells[1], "p": probability(cells[2]),
                    "resolves_by": cells[3].strip(), "criteria": cells[4],
                    "conditional": "conditional" in " ".join(cells[1:]).lower()})
    return out


def memo_problems(text, today=None):
    """Content problems that make a decision memo unusable for logging and calibration. [] if none."""
    errs = []
    if not verdict(text):
        errs.append("no 'Verdict: pursue | test first | drop' line")
    ev_rows = [r for r in table_rows(section(text, "Evidence status")) if any(c in LABELS for c in r)]
    if not ev_rows:
        errs.append("Evidence status table has no labelled row")
    stop = section(text, "Stop criteria")
    if not table_rows(lines_after(stop, "Validation thresholds:")) and "none identified" not in "\n".join(stop).lower():
        errs.append("Validation thresholds table has no row (or write 'none identified' with the reason)")
    fc = forecasts(text)
    if not fc:
        errs.append("Forecasts table has no F# row")
    elif not any(f["id"] == "F1" for f in fc):
        errs.append("Forecasts must include F1 (the cheapest test meets its pass bar)")
    for f in fc:
        if f["p"] is None or not 0 < f["p"] < 1:
            errs.append(f"{f['id']}: probability must be strictly between 0 and 1")
        if not iso_date(f["resolves_by"]):
            errs.append(f"{f['id']}: 'Resolves by' must be a YYYY-MM-DD date")
        if not f["criteria"] or f["criteria"].startswith("<"):
            errs.append(f"{f['id']}: say how it resolves")
    return errs


def audit_counts(text):
    """(counts from the table's label cells, counts typed on the 'Counts:' line or None if there is none)."""
    table = dict.fromkeys(LABELS, 0)
    for line in text.splitlines():
        if line.lstrip().startswith("|"):
            for cell in (c.strip().strip("*") for c in line.split("|")):
                if cell in table:
                    table[cell] += 1
                    break
    m = re.search(r"^Counts:(.*)$", text, re.M)
    if not m:
        return table, None
    stated = {}
    for label in LABELS:
        n = re.search(re.escape(label) + r"\s*:?\s*(\d+)", m.group(1))
        stated[label] = int(n.group(1)) if n else 0
    return table, stated


def claim_blocks(text):
    """Claim blocks of an evidence file: [{id, claim, source, tier, opened, quote}] (missing fields are None)."""
    blocks, cur = [], None
    for line in text.splitlines():
        m = re.match(r"^\s*-\s*Claim(?:\s+([A-Z]{1,2}\d+))?\s*:\s*(.*)", line)
        if m:
            cur = {"id": m.group(1), "claim": m.group(2).strip(), "source": None, "tier": None, "opened": None, "quote": None}
            blocks.append(cur)
            continue
        if cur is None:
            continue
        f = re.match(r"^\s*-\s*(Source|Tier|Opened|Quote)\s*:\s*(.*)", line)
        if f:
            cur[f.group(1).lower()] = f.group(2).strip()
        elif re.match(r"^\s*#", line):
            cur = None
    return blocks


def quote_text(field):
    """The quoted words of a Quote: field, or None for 'none' or an empty field."""
    if not field:
        return None
    m = re.search(r"[\"“](.+?)[\"”]", field)
    q = (m.group(1) if m else field).strip()
    return None if q.lower() in ("none", "n/a", "") else q


def normalise(s):
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", re.sub(r"[*_`]", "", s)).strip().lower()
