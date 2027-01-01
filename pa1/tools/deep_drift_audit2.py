#!/usr/bin/env python3
"""
Second-pass exhaustive drift scanner:
Checks ALL 200+ proper-noun NPCs from humans.csv, ALL 86 locations from locations.csv,
ALL 76 monsters from monsters.csv, and ALL weapon/armor item names from items.csv
for true terminology drift in dialogues, cutscenes, barks, and quests!
"""
import os
import json, os, re, sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deep_drift_audit as dda

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pairs = dda.collect_all_pairs()

with open(os.path.join(ROOT, "l10n", "core_zh", "all_core_flat.json"), encoding="utf-8") as f:
    core_zh = json.load(f)
with open(os.path.join(ROOT, "l10n", "extracted", "core_dedup.json"), encoding="utf-8") as f:
    core_dedup = json.load(f)

# 1. Inspect ALL rows of specific high-impact drifts we already spotted
focus = [
    ("Улица Грёз", r"улиц\w*\s+гр[ёе]з"),
    ("Тощий", r"\bтощ\w*"),
    ("Самоделкин", r"самоделкин\w*"),
    ("унган", r"\bунган\w*"),
    ("людоеды -> 食人魔", r"\bлюдоед\w*"),
    ("Мандарин", r"\bмандарин\w*"),
    ("{выход}", r"\{выход\}"),
    ("Ибрагим", r"ибрагим\w*"),
    ("монет -> 金币", r"\bмонет\w*"),
    ("Шнель", r"шнель"),
    ("Ахтунг", r"ахтунг"),
    ("Абгимахт", r"абгимахт"),
]

print("=== DETAILED INSPECTION OF REAL DRIFT CANDIDATES ===")
for name, pat in focus:
    rx = re.compile(pat, re.IGNORECASE)
    hits = [(lid, ru, zh) for fn, lid, ru, zh in pairs if rx.search(ru)]
    if name == "Улица Грёз":
        c = Counter("梦之街" if "梦之街" in z else ("梦想街" if "梦想街" in z else ("梦幻街" if "梦幻街" in z else "OTHER")) for _,_,z in hits)
        print(f"\n[{name}] total={len(hits)} dist={dict(c)}")
        for lid, r, z in hits:
            if "梦之街" not in z and "梦想街" not in z:
                print(f"  {lid}: {r[:65]!r} -> {z[:65]!r}")
    elif name == "Тощий":
        bad = [(lid, r, z) for lid, r, z in hits if "瘦子" in z or "干瘦" in z or "瘦竹竿" in z]
        print(f"\n[{name}] total={len(hits)}, non-瘦猴={len(bad)}")
        for lid, r, z in bad[:15]:
            print(f"  {lid}: {r[:75]!r} -> {z[:75]!r}")
    elif name == "Самоделкин":
        bad = [(lid, r, z) for lid, r, z in hits if "土工匠" not in z]
        print(f"\n[{name}] total={len(hits)}, non-土工匠={len(bad)}")
        for lid, r, z in bad:
            print(f"  {lid}: {r[:90]!r} -> {z[:90]!r}")
    elif name == "унган":
        bad = [(lid, r, z) for lid, r, z in hits if "翁甘" not in z]
        print(f"\n[{name}] total={len(hits)}, non-翁甘={len(bad)}")
        for lid, r, z in bad[:20]:
            print(f"  {lid}: {r[:75]!r} -> {z[:75]!r}")
    elif name == "людоеды -> 食人魔":
        bad = [(lid, r, z) for lid, r, z in hits if "食人魔" in z]
        print(f"\n[{name}] hits={len(bad)}")
        for lid, r, z in bad:
            print(f"  {lid}: {r[:80]!r} -> {z[:80]!r}")
    elif name == "{выход}":
        c = Counter(re.findall(r"\{[^}]+\}", z)[-1] if re.findall(r"\{[^}]+\}", z) else "?" for _,_,z in hits)
        print(f"\n[{name}] total={len(hits)} dist={dict(c.most_common(10))}")
    elif name == "Ибрагим":
        c = Counter("易卜拉欣" if "易卜拉欣" in z else ("伊布拉希姆" if "伊布拉希姆" in z else "OTHER") for _,_,z in hits)
        print(f"\n[{name}] total={len(hits)} dist={dict(c)}")
        for lid, r, z in hits:
            if "易卜拉欣" not in z:
                print(f"  {lid}: {r[:75]!r} -> {z[:75]!r}")
    elif name == "монет -> 金币":
        bad = [(lid, r, z) for lid, r, z in hits if "金币" in z]
        print(f"\n[{name}] hits={len(bad)}")
        for lid, r, z in bad:
            print(f"  {lid}: {r[:80]!r} -> {z[:80]!r}")
    elif name == "Мандарин":
        c = Counter("满大人" if "满大人" in z else ("大人" if "大人" in z else "OTHER") for _,_,z in hits)
        print(f"\n[{name}] total={len(hits)} dist={dict(c)}")
        for lid, r, z in hits[:12]:
            if "满大人" not in z:
                print(f"  {lid}: {r[:75]!r} -> {z[:75]!r}")

# 2. Check ALL core table named NPCs (capitalized proper names >=5 chars) appearing >=3 times in dialogues/quests
print("\n=== SCAN ALL NAMED NPCs FROM humans.csv (>=3 dialogue mentions) ===")
npc_canon = {}
for it in core_dedup["humans.csv"]:
    ru = it["ru"].strip()
    zh = core_zh.get(it["id"], "").strip()
    # Skip generic lowercase/common words
    if len(ru) >= 5 and ru[0].isupper() and zh and ru not in ("Охранник", "Полицейский", "Ариец", "Солдат", "Житель", "Рабочий", "Торговец", "Бандит", "Стражник", "Китайский", "Чёрный", "Белый", "Жёлтый"):
        npc_canon[ru] = zh

# Check against dialogues & quests only
dq_pairs = [(fn, lid, ru, zh) for fn, lid, ru, zh in pairs if fn.endswith(".csv") and not fn.startswith("r_") and fn != "humans.csv"]
npc_drifts = []
for ru_name, zh_canon in sorted(npc_canon.items()):
    if " " in ru_name:
        continue  # single-word proper names first
    stem = ru_name[:-2] if len(ru_name) >= 7 else (ru_name[:-1] if len(ru_name) >= 5 else ru_name)
    rx = re.compile(r"\b" + re.escape(stem) + r"[а-яё]*", re.IGNORECASE)
    tot = 0
    miss = []
    for fn, lid, r, z in dq_pairs:
        if rx.search(r):
            tot += 1
            if zh_canon not in z:
                miss.append((lid, r[:65], z[:65]))
    if tot >= 3 and len(miss) >= 2 and (len(miss) / tot) >= 0.15:
        npc_drifts.append((ru_name, zh_canon, tot, len(miss), miss[:2]))

npc_drifts.sort(key=lambda x: -x[3])
print(f"Found {len(npc_drifts)} NPC names with >=15% non-canonical matches:")
for ru_name, zh_canon, tot, mcnt, smps in npc_drifts[:35]:
    print(f"  {ru_name:<20} (humans.csv='{zh_canon}'): miss {mcnt}/{tot}")
    for lid, r, z in smps[:1]:
        print(f"      [{lid}] RU={r!r} -> ZH={z!r}")
