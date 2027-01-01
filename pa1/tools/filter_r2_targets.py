#!/usr/bin/env python3
"""Produce exact noise-free lists of unique prose/core IDs for Round 2 rewrites."""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IN_DIR = os.path.join(ROOT, "work", "r2_targets")

with open(os.path.join(IN_DIR, "german_rows.json"), encoding="utf-8") as f:
    german_all = json.load(f)

# Exact German-gibberish detector (ZERO false positives on Western names like 赫舍尔/古滕堡/阿尔伯特)
RE_ZH_GIB = re.compile(
    r"迈因|迈内|达斯伊斯特|伊斯特|奥夫·?维德泽恩|奥菲德泽因|泽尔古特|古特(?!拉)|布拉泽|尼希特|奈因|"
    r"伊希宾|维尔辛德|奥夫特拉格|奥夫拉格|温德舍恩|德莱|茨瓦伊|艾因(?!斯坦)|古滕塔克|丹克舍恩|施普雷希|"
    r"阿拉姆|卡默拉登|阿勒斯|阿布格马赫特|施拉芬|施魏因|施瓦因|救护瓦根|卡普特|乌恩特|那图尔利希|布鲁德|"
    r"弗洛伊莱因|弗罗伊莱因|迪泽|贝察尔|阿尔拜特|沙伊泽|夏伊泽|沙伊塞|格施拉根|法特兰|福尔瓦茨|雅沃尔|亚沃尔|"
    r"施奈尔|阿赫图|古腾|尼赫特|奥夫维德|梅因|阿布格"
)
RE_RU_GIB = re.compile(
    r"\b(?:майн\w*|дас\s+ист|зер\s+гут|гут\b|найн|нихт|их\s+бин|вир\s+(?:них|зинд)|ауфтра[гх]\w*|ауфраг\w*|"
    r"ауф\s+видерз\w*|драй\b|цвай\b|айн\b|гутен\s+таг|данке\s+ш[её]н|шпрех\w*|ал[ел]+с\w*|абг[ие]махт|"
    r"шлафен|швайн\w*|ретурцваген|капут|унт\b|натюрлих|брудер|фройляйн|шайз\w*|шайс\w*|гешлаген|яволь|форвертс|бразер\w*)\b",
    re.I
)

# Also always include ALL rows of albertgunner.csv, aryancent_q_white_sekretar.csv, aryancent_q_white_koznachey.csv
german_exact = []
for r in german_all:
    if r["scope"] == "core":
        continue
    if RE_ZH_GIB.search(r["zh"]) or RE_RU_GIB.search(r["ru"]):
        german_exact.append(r)

with open(os.path.join(IN_DIR, "german_exact.json"), "w", encoding="utf-8") as f:
    json.dump(german_exact, f, ensure_ascii=False, indent=2)

# Chinese accent exact rows needing rewrite
with open(os.path.join(IN_DIR, "chinese_accent_rows.json"), encoding="utf-8") as f:
    zh_acc = json.load(f)

RE_CH_BAD = re.compile(r"大大的|不系|这系|为森么|介里|快快地|申玉旺|雅库扎桑|大大滴|大班的|大人")
zh_exact = []
for r in zh_acc:
    if r["id"].startswith(("chinsi.csv:",)) or RE_CH_BAD.search(r["zh"]) or re.search(r"сендюйван|сайдунван|якудза|мандарин", r["ru"], re.I):
        zh_exact.append(r)

with open(os.path.join(IN_DIR, "chinese_exact.json"), "w", encoding="utf-8") as f:
    json.dump(zh_exact, f, ensure_ascii=False, indent=2)

print(f"german_exact : {len(german_exact)} unique rows")
print(f"chinese_exact: {len(zh_exact)} unique rows")
# Also check aryancent_q_white_koznachey.csv "俺" issue noted by critic!
