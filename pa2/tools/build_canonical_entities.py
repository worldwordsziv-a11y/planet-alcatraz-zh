#!/usr/bin/env python3
"""
Build PA2 canonical_entities.json from Stage A zh_core translations + PA1 locked anchors.
Audits cross-table conflicts and forbidden drifts before Stage B prose translation begins.
"""
import collections
import json
import os
import re
from pathlib import Path

ROOT = Path(r"d:\Gemini\PlanetAlcatraz2-ZH")
BATCH_DIR = ROOT / "l10n" / "batches_core"
ZH_DIR = ROOT / "l10n" / "zh_core"
OUT_PATH = ROOT / "l10n" / "canonical_entities.json"

ENTITY_TABLES = {
    "humans.csv": {"NAME2"},
    "locations.csv": {"NAME2"},
    "gmzones.csv": {"NAME2", "NAME"},
    "monsters.csv": {"NAME2"},
    "items.csv": {"NAME2"},
    "attacks.csv": {"NAME2"},
    "perks.csv": {"NAME2", "NAME"},
    "objects.csv": {"NAME2"},
    "buildings.csv": {"NAME2"},
    "buildings_ext.csx": {"NAME2"},
    "players.csv": {"NAME2"},
    "quests.csv": {"NAME2"},
}


def load_json(p):
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def main():
    pa1_anchors = load_json(ROOT / "ref_pa1" / "glossary_anchors.json")
    pa1_canon = load_json(ROOT / "ref_pa1" / "canonical_entities.json")

    # Flatten PA1 anchors
    pa1_flat = {}
    def walk(d):
        if isinstance(d, dict):
            for k, v in d.items():
                if isinstance(v, str):
                    pa1_flat[k.strip()] = v.strip()
                elif isinstance(v, dict):
                    walk(v)
    walk(pa1_canon)
    walk(pa1_anchors)

    # Collect Stage A translations
    all_core = {}  # id -> (entry, zh)
    entity_votes = collections.defaultdict(collections.Counter)
    entity_sources = collections.defaultdict(set)
    by_table = collections.defaultdict(dict)

    batch_files = sorted(BATCH_DIR.glob("*.json"))
    for bf in batch_files:
        zf = ZH_DIR / bf.name
        if not zf.exists():
            raise FileNotFoundError(f"Missing translated batch: {zf}")
        src = load_json(bf)
        dst = load_json(zf)
        if isinstance(dst, dict):
            zh_map = dst.get("translations", dst)
        else:
            zh_map = {x["id"]: x["zh"] for x in dst}
        for e in src["entries"]:
            iid = e["id"]
            zh = zh_map[iid].strip()
            ru = e["ru_text"].strip()
            all_core[iid] = (e, zh)
            for ctx in e["contexts"]:
                fn = os.path.basename(ctx.get("file", "")).lower()
                col = ctx.get("column", "").upper()
                if fn in ENTITY_TABLES and col in ENTITY_TABLES[fn]:
                    if 2 <= len(ru) <= 60:
                        entity_votes[ru][zh] += 1
                        entity_sources[ru].add(fn)
                        by_table[fn][ru] = zh

    print(f"Loaded {len(all_core)} Stage A translated entries across {len(batch_files)} batches.")

    # Check conflicts within PA2 entities & vs PA1
    conflicts = []
    pa1_diffs = []
    reich_issues = []
    for ru, cnt in sorted(entity_votes.items()):
        if len(cnt) > 1:
            conflicts.append((ru, dict(cnt), sorted(entity_sources[ru])))
        top_zh = cnt.most_common(1)[0][0]
        if ru in pa1_flat and pa1_flat[ru] != top_zh:
            pa1_diffs.append((ru, pa1_flat[ru], top_zh, sorted(entity_sources[ru])))
        if re.search(r"рейх", ru, re.I) and ("第四帝国" not in top_zh):
            reich_issues.append((ru, top_zh, sorted(entity_sources[ru])))

    # Also check all_core for Reich naked "帝国" or "莱希"
    core_reich_issues = []
    for iid, (e, zh) in all_core.items():
        ru = e["ru_text"]
        if re.search(r"рейх", ru, re.I) and ("第四帝国" not in zh):
            core_reich_issues.append((iid, e["contexts"][0]["file"], ru[:60], zh[:60]))
        if "莱希" in zh:
            core_reich_issues.append((iid, e["contexts"][0]["file"], ru[:60], zh[:60]))

    print(f"Internal entity conflicts: {len(conflicts)}")
    for c in conflicts[:20]:
        print("  CONFLICT:", c)
    print(f"PA1 vs PA2 exact-match diffs: {len(pa1_diffs)}")
    for d in pa1_diffs[:30]:
        print("  PA1_DIFF:", d)
    print(f"Core Reich/莱希 issues: {len(core_reich_issues)}")
    for r in core_reich_issues[:20]:
        print("  REICH:", r)

    # Assemble canonical_entities.json (PA2 entities + PA1 anchors fallback)
    canonical = {
        "meta": {
            "game": "Planet Alcatraz 2 (Санитары подземелий 2: Охота за Чёрным квадратом)",
            "title_zh": "《地牢清洁工 2：猎捕黑方块》",
            "stage_a_entries": len(all_core),
            "entity_count": len(entity_votes),
        },
        "pa1_inherited": pa1_flat,
        "entities_by_table": {k: dict(sorted(v.items())) for k, v in sorted(by_table.items())},
        "entities_flat": {ru: cnt.most_common(1)[0][0] for ru, cnt in sorted(entity_votes.items())},
    }
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(canonical, f, ensure_ascii=False, indent=2)
    print(f"Wrote {OUT_PATH} ({len(canonical['entities_flat'])} PA2 entities + {len(pa1_flat)} PA1 anchors).")


if __name__ == "__main__":
    main()
