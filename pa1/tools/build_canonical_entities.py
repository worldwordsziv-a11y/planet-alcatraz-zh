#!/usr/bin/env python3
"""
Merge all Stage A core translations (small_tables.json + batches_core/*.json)
into ONE single canonical entity source-of-truth: l10n/canonical_entities.json
and l10n/core_zh/all_core_flat.json, with direct spot-check report.
"""
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BATCH_DIR = os.path.join(ROOT, "l10n", "batches_core")

with open(os.path.join(ROOT, "l10n", "glossary_anchors.json"), encoding="utf-8") as f:
    GLOSS = json.load(f)
with open(os.path.join(ROOT, "l10n", "extracted", "core_dedup.json"), encoding="utf-8") as f:
    CORE_DEDUP = json.load(f)
with open(os.path.join(ROOT, "l10n", "core_zh", "small_tables.json"), encoding="utf-8") as f:
    ALL_ZH = json.load(f)

partials = sorted(glob.glob(os.path.join(BATCH_DIR, "*.partial.json")))
for p in sorted(glob.glob(os.path.join(BATCH_DIR, "core_*.json"))):
    if p.endswith(".partial.json"):
        continue
    with open(p, encoding="utf-8") as f:
        ALL_ZH.update(json.load(f))

# Also report missing/partial batches
missing = []
for fn, items in CORE_DEDUP.items():
    for it in items:
        if it["id"] not in ALL_ZH:
            missing.append((fn, it["id"], it["ru"]))

# Build single canonical entity dictionary (RU -> ZH) from finalized tables + anchors
entities = {}
# Priority 1: Core entity tables (locations, humans, monsters, items NAME2, skills, attacks)
for fn in ("locations.csv", "monsters.csv", "humans.csv", "skills.csv", "attacks.csv"):
    for it in CORE_DEDUP[fn]:
        zh = ALL_ZH.get(it["id"])
        if zh and len(it["ru"].strip()) >= 3:
            entities[it["ru"].strip()] = zh.strip()

for it in CORE_DEDUP["items.csv"]:
    if it.get("col") == "NAME2":
        zh = ALL_ZH.get(it["id"])
        if zh and len(it["ru"].strip()) >= 3:
            entities[it["ru"].strip()] = zh.strip()

# Priority 2: Explicit canonical anchors override anything to guarantee 100% consistency
for cat in ("title", "world_and_factions", "locations", "main_characters", "skills_and_combat"):
    for k, v in GLOSS[cat].items():
        entities[k] = v

# Also enforce anchor overrides inside ALL_ZH for exact-match core rows (humans/locations/skills)
overrides_applied = 0
for fn in ("humans.csv", "locations.csv", "skills.csv", "monsters.csv"):
    for it in CORE_DEDUP[fn]:
        ru = it["ru"].strip()
        if ru in GLOSS.get("main_characters", {}) and ALL_ZH.get(it["id"]) != GLOSS["main_characters"][ru]:
            ALL_ZH[it["id"]] = GLOSS["main_characters"][ru]
            overrides_applied += 1
        elif ru in GLOSS.get("locations", {}) and ALL_ZH.get(it["id"]) != GLOSS["locations"][ru]:
            ALL_ZH[it["id"]] = GLOSS["locations"][ru]
            overrides_applied += 1

with open(os.path.join(ROOT, "l10n", "core_zh", "all_core_flat.json"), "w", encoding="utf-8") as f:
    json.dump(ALL_ZH, f, ensure_ascii=False, indent=1)

with open(os.path.join(ROOT, "l10n", "canonical_entities.json"), "w", encoding="utf-8") as f:
    json.dump(entities, f, ensure_ascii=False, indent=1)

print(f"Merged core translations: {len(ALL_ZH)} entries, missing={len(missing)}, partials={len(partials)}, anchor_overrides={overrides_applied}")
print(f"Canonical entity dictionary size: {len(entities)} RU->ZH terms")
if partials:
    print("PARTIAL FILES NEEDING REPAIR:", [os.path.basename(x) for x in partials])
if missing:
    print("Sample missing:", missing[:10])

# Print spot-check samples from key tables for direct editorial review
for fn in ("locations.csv", "monsters.csv", "humans.csv", "items.csv", "text.csv", "tag_to_phrase.csv"):
    print(f"\n--- SPOT CHECK: {fn} (first 8) ---")
    for it in CORE_DEDUP[fn][:8]:
        print(f"  {it['ru'][:45]:<45} => {ALL_ZH.get(it['id'], '<MISSING>')[:50]}")
