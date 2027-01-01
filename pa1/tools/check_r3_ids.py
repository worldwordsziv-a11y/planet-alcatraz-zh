#!/usr/bin/env python3
import os
import glob, json, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
cz = json.load(open(os.path.join(ROOT, "l10n", "core_zh", "all_core_flat.json"), encoding="utf-8"))
pz = {}
for p in sorted(glob.glob(os.path.join(ROOT, "l10n", "batches_prose", "*.json"))):
    if not p.endswith(".partial.json"):
        pz.update(json.load(open(p, encoding="utf-8")))
ov = json.load(open(os.path.join(ROOT, "l10n", "manual_overrides.json"), encoding="utf-8"))
cz.update(ov["core"])
pz.update(ov["prose"])

targets = [
    "中心楼", "“大中心”妓院", "骚货车", "元首的后宫", "忍者大师肯出大价钱",
    "再生仪", "再生舱", "陪我喝两杯，比特", "伊希可不晓得", "阿尔伯特又是弗劳",
    "丹克顺", "古滕塔格", "希尔费", "超级阿赫通", "雅！", "施内勒",
    "松懈屁眼儿", "脱了两层皮", "多得跟泥巴似的", "欠我一条人情",
    "一小瓶瓶", "真家伙火车头", "怀着莫大的快感", "然后反着来",
    "第一个NPC看到第三个NPC",
]
for w in targets:
    hits = [(k, v[:80]) for d in (cz, pz) for k, v in d.items() if w in v]
    print(f"[{w}] ({len(hits)}): {hits[:6]}")
