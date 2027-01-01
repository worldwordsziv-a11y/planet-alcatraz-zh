#!/usr/bin/env python3
"""
Clean empty Codex-out-of-credits .partial.json files and export the exact remaining
dialogue batches (with matched canonical entities & context) for Antigravity takeover.
"""
import os
import glob, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_prose_batches as rpb

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BATCH_DIR = os.path.join(ROOT, "l10n", "batches_prose")

# Remove .partial.json files (from out-of-credits runs) so directory stays clean
removed = 0
for p in glob.glob(os.path.join(BATCH_DIR, "dlg_*.partial.json")):
    os.remove(p)
    removed += 1

core_anchors, stem_list = rpb.load_entities()
all_batches = [b for b in rpb.build_all_prose_batches() if b[1] == "dialogue"]

remaining = []
done_count = 0
for bid, kind, hint, payload in all_batches:
    out_file = os.path.join(BATCH_DIR, f"{bid}.json")
    if os.path.exists(out_file):
        with open(out_file, encoding="utf-8") as f:
            cached = json.load(f)
        if len(cached) == len(payload):
            done_count += 1
            continue
    rel_terms = rpb.match_relevant_terms([it["ru"] for it in payload], core_anchors, stem_list, limit=85)
    remaining.append({
        "batch_id": bid,
        "hint": hint,
        "terms": rel_terms,
        "items": payload,
    })

out_path = os.path.join(ROOT, "l10n", "remaining_dlg_batches.json")
with open(out_path, "w", encoding="utf-8") as f:
    json.dump(remaining, f, ensure_ascii=False, indent=1)

tot_lines = sum(len(b["items"]) for b in remaining)
print(f"Cleaned {removed} empty partial files.")
print(f"Dialogues done by Codex: {done_count}/{len(all_batches)}")
print(f"Remaining for Antigravity takeover: {len(remaining)} batches ({tot_lines} lines) -> {out_path}")
