#!/usr/bin/env python3
"""
Full-corpus translationese (翻译腔) & stiff Russian-to-Chinese idiom scanner.
Distinguishes intentional broken-Russian faction accents (r_n_black / r_s_black / r_n_yellow / r_s_yellow / broken-accent NPCs)
from genuine awkward translationese in normal Russian dialogue, quests, items, and UI.
"""
import os, re, random, sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deep_drift_audit as dda

pairs = dda.collect_all_pairs()
print(f"Scanning {len(pairs)} translated entries for translationese...\n")

# 1. Pattern-based translationese detectors
patterns = [
    ("被动/书面'被…所/由…所'",    r"(?:被|由)[^，。！？]{1,12}所"),
    ("西式'以…的方式'",            r"以[^，。！？]{1,10}的方式"),
    ("西式'这让我感到/我感到'",    r"(?:这让我感到|我感到非常|我感到很|感到一种)"),
    ("过长'的'字链(>=4个'的')",    r"[^，。！？；]{0,12}的[^，。！？；]{1,8}的[^，。！？；]{1,8}的[^，。！？；]{1,8}的"),
    ("直译'撕成热水袋'",           r"热水袋"),
    ("直译'耳朵上挂面条'",         r"挂面条|面条挂"),
    ("直译'狗埋在'",               r"狗埋"),
    ("直译'坐进水坑'",             r"水坑"),
    ("直译'不在自己的盘子'",       r"盘子里"),
    ("直译'用手指解释'",           r"用手指"),
    ("过书面'你能否/您能否/请你务必'", r"(?:你能否|您能否|请你务必|我请求你)"),
    ("欧式'这是一个/那是一个'",    r"(?:这是一个|那是一个)[^，。！？]{2,12}的"),
    ("重复代词'你的…你的'",        r"你的[^，。！？]{1,8}你的"),
    ("机械'进行+动词'(进行交谈/进行工作)", r"进行(?:交谈|对话|工作|战斗|搜索|行动|讨论|移动|攻击)"),
    ("生硬'关于…的问题/的事情'",   r"关于[^，。！？]{1,12}的(?:问题|事情)"),
    ("中英夹杂残余(排除标签/变量/型号)", r"(?<![<@A-Za-z0-9_])[A-Za-z]{4,}(?![>@A-Za-z0-9_])"),
]

print("=== 1. TRANSLATIONESE PATTERN SCAN ===")
for name, pat in patterns:
    rx = re.compile(pat)
    hits = []
    for fn, lid, ru, zh in pairs:
        # For English-residue check, strip <TAG>, @var, printf, h:/b:, credits.txt
        if "中英夹杂" in name:
            cleaned = re.sub(r"<[^>]+>|@[A-Za-z0-9_]+|%[0-9.\-]*[a-zA-Z]", "", zh)
            m = rx.search(cleaned)
            if m:
                hits.append((lid, m.group(0), ru[:60], zh[:80]))
        else:
            m = rx.search(zh)
            if m:
                hits.append((lid, m.group(0), ru[:60], zh[:85]))
    print(f"  {name:<30}: {len(hits):>4} hits")
    for lid, seg, r, z in hits[:4]:
        print(f"      [{lid}] '{seg}' | RU={r!r}")
        print(f"        ZH={z!r}")

# 2. Sample 15 long dialogues (>140 chars), 10 items.csv DESC2, 10 quests.csv, 10 text.csv for direct editorial reading
rng = random.Random(202612)
long_dlgs = [(lid, ru, zh) for fn, lid, ru, zh in pairs if fn not in ("items.csv","quests.csv","text.csv","humans.csv") and not fn.startswith("r_") and len(zh) >= 120]
print(f"\n=== 2. RANDOM SPOT-CHECK: 12 LONG DIALOGUES (out of {len(long_dlgs)}) ===")
for lid, ru, zh in rng.sample(long_dlgs, min(12, len(long_dlgs))):
    print(f"  [{lid}]")
    print(f"    RU: {ru[:160]}")
    print(f"    ZH: {zh[:180]}")

item_descs = [(lid, ru, zh) for fn, lid, ru, zh in pairs if fn == "items.csv" and ":DESC2" in lid and len(zh) >= 25]
print(f"\n=== 3. RANDOM SPOT-CHECK: 10 ITEM DESCRIPTIONS (out of {len(item_descs)}) ===")
for lid, ru, zh in rng.sample(item_descs, min(10, len(item_descs))):
    print(f"  [{lid}] RU={ru[:100]}")
    print(f"           ZH={zh[:120]}")

quest_rows = [(lid, ru, zh) for fn, lid, ru, zh in pairs if fn == "quests.csv" and len(zh) >= 20]
print(f"\n=== 4. RANDOM SPOT-CHECK: 10 QUEST LOGS (out of {len(quest_rows)}) ===")
for lid, ru, zh in rng.sample(quest_rows, min(10, len(quest_rows))):
    print(f"  [{lid}] RU={ru[:100]}")
    print(f"           ZH={zh[:120]}")
