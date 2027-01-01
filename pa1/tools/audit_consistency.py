#!/usr/bin/env python3
"""
Read-only post-translation consistency & quality auditor (NO auto-retry blacklists!).
Checks:
  1. High-impact canonical entity back-references (Кабан, Угрюмый, Демон, Черныш, Кройцвайзбург, Матросская Тишина, etc.)
  2. Short-label UI width audit on text.csv / skills.csv / attacks.csv (flag overly long UI labels)
  3. Random + high-priority story spot-check samples for direct human/lead review.
"""
import glob
import json
import os
import random

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    with open(os.path.join(ROOT, "l10n", "core_zh", "all_core_flat.json"), encoding="utf-8") as f:
        core_zh = json.load(f)
    with open(os.path.join(ROOT, "l10n", "extracted", "core_dedup.json"), encoding="utf-8") as f:
        core_dedup = json.load(f)

    prose_zh = {}
    for p in sorted(glob.glob(os.path.join(ROOT, "l10n", "batches_prose", "*.json"))):
        if p.endswith(".partial.json"):
            continue
        with open(p, encoding="utf-8") as f:
            prose_zh.update(json.load(f))

    with open(os.path.join(ROOT, "l10n", "extracted", "dialogues.json"), encoding="utf-8") as f:
        dlgs = json.load(f)

    # 1. Check high-impact proper noun drift in dialogues
    watch_pairs = [
        ("Кабан", "野猪"),
        ("Угрюмый", "阴沉"),
        ("Черныш", "黑子"),
        ("Кройцвайзбург", "克罗伊茨堡"),
        ("Матросск", "水手"),
        ("Промзон", "工业区"),
        ("Цзиньту", "锦途"),
        ("Момбас", "蒙巴萨"),
        ("Пампасов", "潘帕索沃"),
        ("Гувер", "胡佛"),
        ("Крюгер", "克吕格尔"),
        ("Хартман", "哈特曼"),
    ]
    drift_hits = {ru_s: [] for ru_s, _ in watch_pairs}
    for d in dlgs:
        for e in d["entries"]:
            zh = prose_zh.get(e["id"])
            if not zh:
                continue
            ru_low = e["ru"].lower()
            for ru_s, zh_exp in watch_pairs:
                if ru_s.lower() in ru_low and zh_exp not in zh:
                    # Exclude cases like "дикий кабан" (wild boar monster)
                    if ru_s == "Кабан" and ("дикий кабан" in ru_low or "красный кабан" in ru_low or "седой кабан" in ru_low):
                        continue
                    drift_hits[ru_s].append((e["id"], e["ru"][:90], zh[:90]))

    print("=== HIGH-IMPACT ENTITY BACK-REFERENCE AUDIT ===")
    for ru_s, zh_exp in watch_pairs:
        hits = drift_hits[ru_s]
        print(f"  {ru_s:<15} (expected '{zh_exp}'): {len(hits)} potential drift rows")
        for iid, r, z in hits[:3]:
            print(f"     [{iid}] RU={r!r}")
            print(f"              ZH={z!r}")

    # 2. Short-label reverse-expansion audit in text.csv
    print("\n=== UI SHORT-LABEL EXPANSION CHECK (text.csv, ru<=12 chars, zh>=10 chars) ===")
    long_ui = []
    for it in core_dedup["text.csv"]:
        ru = it["ru"].strip()
        zh = core_zh.get(it["id"], "")
        if len(ru) <= 12 and len(zh) >= 10:
            long_ui.append((it["id"], it["strid"], ru, zh))
    print(f"  Flagged compact UI labels: {len(long_ui)}")
    for iid, sid, ru, zh in long_ui[:20]:
        print(f"    {sid:<24} RU={ru!r} -> ZH={zh!r}")

    # 3. Direct spot-check of 20 varied dialogue lines across major NPCs
    print("\n=== DIRECT EDITORIAL SPOT-CHECK (MAJOR NPCs) ===")
    rng = random.Random(2026)
    samples = []
    for d in dlgs:
        if d["npc_id"] in ("guver", "blackskin", "gibbous", "hans", "ulrichbek", "fatherwindigo", "lucyliu", "zvongendaba"):
            avail = [e for e in d["entries"] if e["id"] in prose_zh and len(e["ru"]) > 25]
            if avail:
                samples.extend(rng.sample(avail, min(3, len(avail))))
    for e in samples[:20]:
        print(f"  [{e['id']} | {e['role']}]")
        print(f"    RU: {e['ru'][:140]}")
        print(f"    ZH: {prose_zh[e['id']][:140]}")


if __name__ == "__main__":
    main()
