#!/usr/bin/env bash
# Evidence gate (Stop hook). Exits 2 (block + feedback) if an evidence file lacks a "Sources:",
# "Confidence:" or "Injection-flags:" line, an audit file lacks labelled rows, a decision.md lacks its
# evidence-status / customer-validation / stop-criteria sections, or a simulated-customer file lacks
# its AI-GENERATED label; then check-content.py checks content (claim ledger fields, audit counts against the
# table, scoreable forecasts in decision.md). Checks files written in the last 2 hours, plus, while a
# run is live, every file written since that run started (so long runs stay fully covered).
# Does nothing in projects without an idea-lab/ folder, or if this is a re-invocation of
# the same stop (stop_hook_active), to avoid looping forever on a file nobody is fixing.
input="$(cat)"
echo "$input" | grep -q '"stop_hook_active"[[:space:]]*:[[:space:]]*true' && exit 0
root="${CLAUDE_PROJECT_DIR:-$PWD}"
dir="$root/idea-lab"
[ -d "$dir" ] || exit 0
since_start=()
# Live run = marker exists and it or the heartbeat changed in the last 45 min (guard-files.py MAX_IDLE).
if [ -f "$dir/.active" ] && [ -n "$(find "$dir" -maxdepth 1 \( -name .active -o -name .heartbeat \) -mmin -45 2>/dev/null)" ]; then
  since_start=(-o -newer "$dir/.active")
fi
bad=""
while IFS= read -r f; do
  if ! grep -q -E '^Sources:' "$f" || ! grep -q -E '^Confidence:' "$f" || ! grep -q -E '^Injection-flags:' "$f"; then
    bad="$bad
 - $f"
  fi
done < <(find "$dir" -path '*/evidence/*.md' \( -mmin -120 "${since_start[@]}" \) 2>/dev/null)
if [ -n "$bad" ]; then
  echo "Idea-lab evidence gate: add 'Sources:' (URLs), 'Confidence:' (low/medium/high) and 'Injection-flags:' (none, or quoted instructions found in web content) lines to:$bad" >&2
  exit 2
fi
# Audit files need a labelled table row and a Counts: line.
labels='VERIFIED|WEAK|UNSUPPORTED|ASSUMPTION|CONFLICTING|AI-GENERATED'
while IFS= read -r f; do
  if ! grep -q -E "\|[[:space:]]*($labels)[[:space:]]*\|" "$f" || ! grep -q -E '^Counts:' "$f"; then
    bad="$bad
 - $f"
  fi
done < <(find "$dir" -path '*/evidence/audit*.md' \( -mmin -120 "${since_start[@]}" \) 2>/dev/null)
if [ -n "$bad" ]; then
  echo "Idea-lab audit gate: audit files need a table row labelled VERIFIED, WEAK, UNSUPPORTED, ASSUMPTION, CONFLICTING or AI-GENERATED, and a 'Counts:' line:$bad" >&2
  exit 2
fi
# Decision memos must carry the evidence-status, customer-validation and stop-criteria sections.
while IFS= read -r f; do
  for need in '^#+ .*Evidence status' '^#+ .*Customer validation' '^#+ .*Stop criteria' '^Deal-breakers:' '^Validation thresholds:' '^Abandonment evidence:'; do
    grep -q -i -E "$need" "$f" || bad="$bad
 - $f (missing: ${need#^})"
  done
done < <(find "$dir" -name decision.md \( -mmin -120 "${since_start[@]}" \) 2>/dev/null)
if [ -n "$bad" ]; then
  echo "Idea-lab decision gate: decision.md needs '## Evidence status', '## Customer validation' and '## Stop criteria' sections, with 'Deal-breakers:', 'Validation thresholds:' and 'Abandonment evidence:' lines:$bad" >&2
  exit 2
fi
# Simulated customer files must open with the AI-generated label.
while IFS= read -r f; do
  head -n 1 "$f" | grep -q 'AI-GENERATED' || bad="$bad
 - $f"
done < <(find "$dir" -path '*/customer-panel/*' \( -path '*/interviews/*.md' -o -name synthesis.md \) \( -mmin -120 "${since_start[@]}" \) 2>/dev/null)
if [ -n "$bad" ]; then
  echo "Idea-lab customer-panel gate: simulated interviews and synthesis must start with a line containing 'AI-GENERATED' (hypotheses, not customer feedback), missing from:$bad" >&2
  exit 2
fi
# Content: claim ledger fields, audit counts that match the table, and a memo with scoreable forecasts (check-content.py).
files=()
while IFS= read -r f; do files+=("$f"); done < <(find "$dir" \( -path '*/evidence/*.md' -o -name decision.md \) \( -mmin -120 "${since_start[@]}" \) 2>/dev/null)
if [ ${#files[@]} -gt 0 ]; then
  here="$(cd "$(dirname "$0")" && pwd)"
  msg="$(bash "$here/pyrun.sh" check-content.py "${files[@]}" 2>&1 >/dev/null)"
  if [ $? -eq 2 ]; then
    echo "Idea-lab content gate: fix these (claims need ID, Tier, Opened and Quote; audit Counts must match the table; decision.md needs labelled evidence rows, a validation threshold and a Forecasts table with F1, probabilities between 0 and 1 and YYYY-MM-DD dates):
$msg" >&2
    exit 2
  fi
fi
exit 0
