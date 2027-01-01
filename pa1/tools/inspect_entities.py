import os
import json
from collections import Counter

with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'l10n', 'extracted', 'core_tables.json'), encoding="utf-8") as f:
    core = json.load(f)

by_file = {}
for it in core:
    by_file.setdefault(it["file"], []).append(it)

print("=== CORE TABLE UNIQUE STRINGS ===")
tot_u = 0
for fn, items in by_file.items():
    uniq = sorted(set(it["ru"] for it in items))
    tot_u += len(uniq)
    print(f"  {fn:<20}: {len(items):>5} cells -> {len(uniq):>4} unique RU strings")
print("TOTAL UNIQUE CORE STRINGS:", tot_u)

for fn in ["skills.csv", "attacks.csv", "players.csv", "locations.csv"]:
    print(f"\n--- {fn} ---")
    for it in by_file[fn]:
        print(f"  {it['strid']:<28} | {it['en_ref']:<28} | {it['ru']}")

with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'l10n', 'extracted', 'dialogues.json'), encoding="utf-8") as f:
    dlgs = json.load(f)

# Save full unique core tables breakdown to work/unique_core_audit.json for translation
unique_tables = {}
for fn, items in by_file.items():
    if fn in ("humans.csv", "buildings.csv", "objects.csv", "static.csv", "monsters.csv"):
        # Deduplicate by (col, ru), keeping sample strids + en_ref
        mp = {}
        for it in items:
            key = (it["col"], it["ru"])
            if key not in mp:
                mp[key] = {"col": it["col"], "ru": it["ru"], "en_ref": it["en_ref"], "sample_strids": [it["strid"]], "count": 1}
            else:
                mp[key]["count"] += 1
                if len(mp[key]["sample_strids"]) < 3:
                    mp[key]["sample_strids"].append(it["strid"])
        unique_tables[fn] = list(mp.values())
    else:
        unique_tables[fn] = items

with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'l10n', 'extracted', 'core_dedup.json'), "w", encoding="utf-8") as f:
    json.dump(unique_tables, f, ensure_ascii=False, indent=1)

print("\n=== DEDUPED CORE WORKLOAD ===")
grand = 0
for fn, lst in unique_tables.items():
    grand += len(lst)
    print(f"  {fn:<20}: {len(lst):>4} entries to translate")
print("GRAND UNIQUE CORE ENTRIES:", grand)

print("\n--- Named Dialogue NPCs (first 90) ---")
named = []
seen = set()
for d in dlgs:
    if d["npc_name_ru"] and d["npc_name_ru"] not in seen:
        seen.add(d["npc_name_ru"])
        named.append((d["npc_id"], d["npc_name_ru"], d["npc_sex"], d["count"]))
named.sort(key=lambda x: -x[3])
for nid, nru, sex, cnt in named[:90]:
    print(f"  [{cnt:>3} lines] {nid:<28} ({sex}) -> {nru}")
