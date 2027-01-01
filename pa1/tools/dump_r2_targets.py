#!/usr/bin/env python3
"""
Dump exact core_zh / prose_zh IDs + RU + current ZH for:
  1. All Рейх / рейх occurrences across the corpus
  2. All German-Russian gibberish occurrences (30 files / ~140 rows)
  3. All Chinese-accent NPC rows needing cleanup (chansingo, chinsi, stealmaster, etc.)
  4. All exact P0/P1/P2 rows to verify IDs before applying Round 2 overrides
"""
import glob
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "work", "r2_targets")
os.makedirs(OUT_DIR, exist_ok=True)

with open(os.path.join(ROOT, "l10n", "core_zh", "all_core_flat.json"), encoding="utf-8") as f:
    core_zh = json.load(f)
with open(os.path.join(ROOT, "l10n", "extracted", "core_dedup.json"), encoding="utf-8") as f:
    core_dedup = json.load(f)
with open(os.path.join(ROOT, "l10n", "manual_overrides.json"), encoding="utf-8") as f:
    prev_ov = json.load(f)

prose_zh = {}
for p in sorted(glob.glob(os.path.join(ROOT, "l10n", "batches_prose", "*.json"))):
    if p.endswith(".partial.json"):
        continue
    with open(p, encoding="utf-8") as f:
        prose_zh.update(json.load(f))

# Apply previous overrides in-memory so we inspect CURRENT built ZH!
curr_core = dict(core_zh)
curr_core.update(prev_ov.get("core", {}))
curr_prose = dict(prose_zh)
curr_prose.update(prev_ov.get("prose", {}))

core_ru = {}
for fn, items in core_dedup.items():
    for it in items:
        core_ru[it["id"]] = it["ru"]

prose_ru = {}
with open(os.path.join(ROOT, "l10n", "extracted", "dialogues.json"), encoding="utf-8") as f:
    for d in json.load(f):
        for e in d["entries"]:
            prose_ru[e["id"]] = e["ru"]

with open(os.path.join(ROOT, "l10n", "extracted", "cutscenes.json"), encoding="utf-8") as f:
    cuts = json.load(f)
with open(os.path.join(ROOT, "l10n", "extracted", "cutscene_dedup_map.json"), encoding="utf-8") as f:
    cut_dedup = json.load(f)
for c in cuts:
    for e in c["entries"]:
        cid = cut_dedup.get(e["id"])
        if cid and cid not in prose_ru:
            prose_ru[cid] = e["ru"]

with open(os.path.join(ROOT, "l10n", "extracted", "barks.json"), encoding="utf-8") as f:
    barks = json.load(f)
with open(os.path.join(ROOT, "l10n", "extracted", "bark_dedup_map.json"), encoding="utf-8") as f:
    bark_dedup = json.load(f)
for b in barks:
    for e in b["entries"]:
        bid = bark_dedup.get(e["id"])
        if bid and bid not in prose_ru:
            prose_ru[bid] = e["ru"]

# 1. All Рейх occurrences
RE_REICH = re.compile(r"рейх", re.I)
reich_rows = []
for scope, ru_map, zh_map in [("core", core_ru, curr_core), ("prose", prose_ru, curr_prose)]:
    for iid, ru in sorted(ru_map.items()):
        if RE_REICH.search(ru):
            reich_rows.append({"scope": scope, "id": iid, "ru": ru, "zh": zh_map.get(iid, "")})
with open(os.path.join(OUT_DIR, "reich_rows.json"), "w", encoding="utf-8") as f:
    json.dump(reich_rows, f, ensure_ascii=False, indent=2)

# 2. All German gibberish rows (both by ZH transliteration markers and RU German markers in Aryan files)
RE_ZH_GERMAN_GIB = re.compile(
    r"迈因|迈内|达斯伊斯特|伊斯特|奥夫·?维德泽恩|奥菲德泽因|泽尔古特|古特|布拉泽|尼希特|奈因|伊希宾|维尔辛德|"
    r"奥夫特拉格|奥夫拉格|温德舍恩|德莱|茨瓦伊|艾因|古滕塔克|丹克舍恩|施普雷希|迈内·克莱内|阿拉姆|卡默拉登|"
    r"阿勒斯|阿布格马赫特|施拉芬|施魏因|施瓦因|救护瓦根|卡普特|乌恩特|那图尔利希|布鲁德|盖特|弗洛伊莱因|弗罗伊莱因|"
    r"维尔|迪泽|贝察尔|阿尔拜特|赫尔|格尔|海尔(?!茨)|沙伊泽|夏伊泽|沙伊塞|格施拉根|法特兰|福尔瓦茨|雅沃尔|亚沃尔"
)
RE_RU_GERMAN_MARKER = re.compile(
    r"\b(?:майн\w*|дас\s+ист|ист|зер\s+гут|гут|найн|нихт?|их\s+бин|вир\s+|ауфтраг\w*|ауфраг\w*|ауф\s+видерз\w*|"
    r"драй|цвай|айн|гутен\s+таг|данке\s+ш[её]н|шпрех\w*|ал[ел]+с\w*|абг[ие]махт|шлафен|швайн\w*|ретурцваген|"
    r"капут|унт\b|натюрлих|брудер|фройляйн|шайз\w*|шайс\w*|гешлаген|яволь|форвертс|бразер\w*|майне)\b",
    re.I
)
german_rows = []
for scope, ru_map, zh_map in [("core", core_ru, curr_core), ("prose", prose_ru, curr_prose)]:
    for iid, ru in sorted(ru_map.items()):
        zh = zh_map.get(iid, "")
        if RE_ZH_GERMAN_GIB.search(zh) or RE_RU_GERMAN_MARKER.search(ru):
            german_rows.append({"scope": scope, "id": iid, "ru": ru, "zh": zh})
with open(os.path.join(OUT_DIR, "german_rows.json"), "w", encoding="utf-8") as f:
    json.dump(german_rows, f, ensure_ascii=False, indent=2)

# 3. All Chinese-accent cleanup rows (chansingo, chinsi, stealmaster, plus any 大大的/不系/为森么/介里/快快地)
RE_ZH_CHINESE_ACCENT_BAD = re.compile(r"大大的|不系|这系|为森么|介里|快快地|申玉旺|雅库扎桑")
chinese_rows = []
for scope, ru_map, zh_map in [("core", core_ru, curr_core), ("prose", prose_ru, curr_prose)]:
    for iid, ru in sorted(ru_map.items()):
        zh = zh_map.get(iid, "")
        if (
            iid.startswith(("chansingo.csv:", "chinsi.csv:", "norcity_q_yellow_stealmaster.csv:"))
            or RE_ZH_CHINESE_ACCENT_BAD.search(zh)
        ):
            chinese_rows.append({"scope": scope, "id": iid, "ru": ru, "zh": zh})
with open(os.path.join(OUT_DIR, "chinese_accent_rows.json"), "w", encoding="utf-8") as f:
    json.dump(chinese_rows, f, ensure_ascii=False, indent=2)

# 4. Also inspect exact matches for all P0/P1/P2 special targets
SPECIAL_PROBES = {
    "electromagnetic_dup": lambda iid, ru, zh: "电磁电磁" in zh,
    "brace_profanity": lambda iid, ru, zh: "{他妈的}" in zh or ("}" in zh and zh.count("{") != zh.count("}")),
    "blevanton": lambda iid, ru, zh: bool(re.search(r"блеван?тон", ru, re.I)),
    "kislyak": lambda iid, ru, zh: bool(re.search(r"кисляк", ru, re.I)),
    "sinyak": lambda iid, ru, zh: bool(re.search(r"синяк", ru, re.I)),
    "oblom_vodka": lambda iid, ru, zh: bool(re.search(r"облом", ru, re.I)),
    "transmission": lambda iid, ru, zh: bool(re.search(r"трансмисс", ru, re.I)),
    "dushman": lambda iid, ru, zh: bool(re.search(r"душман", ru, re.I)),
    "sendyuvan": lambda iid, ru, zh: bool(re.search(r"сендюйван|сайдунван", ru, re.I)),
    "mandarin_chansingo": lambda iid, ru, zh: iid.startswith("chansingo.csv:") and "мандарин" in ru.lower(),
    "trener": lambda iid, ru, zh: iid.startswith("humans.csv|") and "тренер" in ru.lower(),
    "rafi14": lambda iid, ru, zh: "rafi14" in zh.lower() or "rafi14" in ru.lower(),
}
special = {k: [] for k in SPECIAL_PROBES}
for scope, ru_map, zh_map in [("core", core_ru, curr_core), ("prose", prose_ru, curr_prose)]:
    for iid, ru in sorted(ru_map.items()):
        zh = zh_map.get(iid, "")
        for k, fn in SPECIAL_PROBES.items():
            if fn(iid, ru, zh):
                special[k].append({"scope": scope, "id": iid, "ru": ru, "zh": zh})
with open(os.path.join(OUT_DIR, "special_probes.json"), "w", encoding="utf-8") as f:
    json.dump(special, f, ensure_ascii=False, indent=2)

print(f"Reich rows        : {len(reich_rows)}")
print(f"German rows       : {len(german_rows)}")
print(f"Chinese accent    : {len(chinese_rows)}")
for k, v in special.items():
    print(f"  probe {k:<22}: {len(v)}")
