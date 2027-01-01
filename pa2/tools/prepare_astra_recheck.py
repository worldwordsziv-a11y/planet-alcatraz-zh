#!/usr/bin/env python3
"""
Collect ALL validated Gemini Neon High fixes + ALL layer2_arbitration items across ALL 31 shards,
attach UNTRUNCATED matching glossary & cross-table evidence (no terms[:120] cap!),
and pack into clean ~70-item batches in l10n/astra_recheck_batches/ for Codex `gpt-6.3-astra (high)`
adversarial verification.
"""
import collections
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from translate_worker import load_glossary, relevant_terms, validate_entry

ROOT = Path(r"d:\Gemini\PlanetAlcatraz2-ZH")
L10N = ROOT / "l10n"
WORK = ROOT / "work"
BASE17_DIR = L10N / "working_baseline_17"
BASE14_DIR = L10N / "working_baseline_14"
NEON17_DIR = L10N / "neon_reviews_17"
NEON14_DIR = L10N / "neon_reviews_14"
SHARD_DIR = L10N / "qa_shards"
OUT_BATCH_DIR = L10N / "astra_recheck_batches"

FORBIDDEN_TERMS = ["齐格海尔", "卡梅拉德", "施内尔", "阿赫通", "威慑力", "孔德拉特", "孔德拉季", "康德拉特", "戴洛斯", "公猪牛", "食人魔", "不多——给"]


def load_base_and_neon(sid: str):
    if (BASE17_DIR / f"{sid}.json").exists():
        base = json.loads((BASE17_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        neon = json.loads((NEON17_DIR / f"{sid}.json").read_text(encoding="utf-8"))
    else:
        base = json.loads((BASE14_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        neon = json.loads((NEON14_DIR / f"{sid}.json").read_text(encoding="utf-8"))
    shard = json.loads((SHARD_DIR / f"{sid}.json").read_text(encoding="utf-8"))
    return base, neon, shard


def main():
    OUT_BATCH_DIR.mkdir(parents=True, exist_ok=True)
    for old in OUT_BATCH_DIR.glob("*.json"):
        old.unlink()

    manifest = json.loads((SHARD_DIR / "manifest.json").read_text(encoding="utf-8"))
    glossary = load_glossary(L10N / "canonical_entities.json")
    # Also load canonical_entities.json flat table for extra cross-table lookups
    canon = json.loads((L10N / "canonical_entities.json").read_text(encoding="utf-8"))

    all_items = collections.OrderedDict()  # id -> record
    rejected_neon14 = []
    stats = collections.Counter()

    for s in manifest["shards"]:
        sid = s["shard_id"]
        base, neon, shard = load_base_and_neon(sid)
        by_id = {it["id"]: it for it in base["items"]}
        sh_by_id = {it["id"]: it for it in shard["items"]}

        for fx in neon.get("fixes", []):
            fid = str(fx.get("id", ""))
            nzh = str(fx.get("zh", ""))
            if fid not in by_id:
                rejected_neon14.append({"shard": sid, "id": fid, "errs": ["unknown_id"]})
                continue
            it = by_id[fid]
            ru = it["ru"]
            pre_zh = it["zh"]
            if nzh.strip() == pre_zh.strip():
                continue
            errs = validate_entry(ru, nzh)
            for w in FORBIDDEN_TERMS:
                if w in nzh:
                    errs.append(f"forbidden_term:{w}")
            if re.search(r"\{выход\}", ru, re.I) and "{退出}" in nzh:
                errs.append("forbidden_exit_brace")
            if sid == "qa_media_ui_01" and fid.startswith("video-1c-"):
                for ln in nzh.split("\\n"):
                    if len(ln) > 28:
                        errs.append(f"sub_line_too_long:{len(ln)}")
            if errs:
                rejected_neon14.append({"shard": sid, "id": fid, "ctx": it["ctx"], "errs": errs, "zh": nzh, "reason": fx.get("reason", "")})
                continue

            stats["neon_fixes_valid"] += 1
            all_items[fid] = {
                "id": fid,
                "all_ids": it["all_ids"],
                "shard_id": sid,
                "ctx": it["ctx"],
                "kind": "neon_fix",
                "severity": fx.get("severity", "P1"),
                "category": fx.get("category", "style"),
                "ru": ru,
                "orig_zh": it["orig_zh"],
                "pre_neon_zh": pre_zh,
                "neon_zh": nzh,
                "neon_reason": fx.get("reason", ""),
                "contexts": sh_by_id[fid].get("contexts", [])[:2],
            }

        for ab in neon.get("layer2_arbitration", []):
            aid = str(ab.get("id", ""))
            if aid not in by_id:
                continue
            it = by_id[aid]
            prop = str(ab.get("proposed_zh", "")).strip()
            stats["arb_total"] += 1
            if aid in all_items:
                all_items[aid]["kind"] = "neon_fix+arbitration"
                all_items[aid]["arb_proposed_zh"] = prop
                all_items[aid]["arb_reason"] = ab.get("reason", "")
                stats["arb_overlap_with_fix"] += 1
            else:
                all_items[aid] = {
                    "id": aid,
                    "all_ids": it["all_ids"],
                    "shard_id": sid,
                    "ctx": it["ctx"],
                    "kind": "arbitration_only",
                    "severity": "P0_ARB",
                    "category": "arbitration",
                    "ru": it["ru"],
                    "orig_zh": it["orig_zh"],
                    "pre_neon_zh": it["zh"],
                    "neon_zh": prop or it["zh"],
                    "neon_reason": ab.get("reason", ""),
                    "contexts": sh_by_id[aid].get("contexts", [])[:2],
                }
                stats["arb_only"] += 1

    # Pack into ~70-item batches, keeping shard order and attaching FULL untruncated glossary matches!
    items_list = list(all_items.values())
    BATCH_SIZE = 68
    batches = []
    for i in range(0, len(items_list), BATCH_SIZE):
        chunk = items_list[i:i + BATCH_SIZE]
        bid = f"recheck_{len(batches)+1:02d}"
        pseudo = [{"ru_text": x["ru"], "contexts": x["contexts"]} for x in chunk]
        full_terms = relevant_terms(pseudo, glossary)
        # Also include any exact core-table entity hits whose Russian key appears in any RU of this batch
        ru_blob = "\n".join(x["ru"].lower() for x in chunk)
        seen_ru = {t["ru"].lower() for t in full_terms}
        for table_name, tmap in canon.get("entities_by_table", {}).items():
            for ru_k, zh_v in tmap.items():
                rk = ru_k.strip()
                if len(rk) >= 3 and rk.lower() not in seen_ru and rk.lower() in ru_blob:
                    full_terms.append({"ru": rk, "zh": zh_v, "table": table_name})
                    seen_ru.add(rk.lower())

        bdoc = {
            "batch_id": bid,
            "count": len(chunk),
            "terms_count": len(full_terms),
            "terms": full_terms,  # UNTRUNCATED!
            "items": chunk,
        }
        (OUT_BATCH_DIR / f"{bid}.json").write_text(json.dumps(bdoc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        batches.append({"batch_id": bid, "count": len(chunk), "terms_count": len(full_terms)})

    summary = {
        "total_unique_items": len(items_list),
        "batches": batches,
        "stats": dict(stats),
        "rejected_neon": rejected_neon14,
    }
    (OUT_BATCH_DIR / "manifest.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"=== PREPARED {len(batches)} ASTRA RECHECK BATCHES ({len(items_list)} unique items) ===")
    print(json.dumps(dict(stats), ensure_ascii=False, indent=2))
    print(f"Rejected Neon fixes across all 31 shards: {len(rejected_neon14)}")
    for r in rejected_neon14:
        print("  REJ:", r)
    for b in batches:
        print(f"  {b['batch_id']}: {b['count']} items, {b['terms_count']} UNTRUNCATED terms")


if __name__ == "__main__":
    main()
