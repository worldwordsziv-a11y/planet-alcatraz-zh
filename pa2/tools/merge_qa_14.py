#!/usr/bin/env python3
"""
Merge Layer 0 deterministic cleanups + the remaining 14 Codex `gpt-6.3-astra (high)` QA reviews
(qa_dialogs_11..15 + qa_shouts_cs_01..08 + qa_media_ui_01) into:
  - l10n/working_baseline_14/<shard_id>.json
  - work/neon_sheets_14/<shard_id>.tsv
  - l10n/manual_overrides.json (appending all 13 text shards cleanly to existing QA-17 overrides)
"""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from translate_worker import validate_entry
from merge_qa_17 import GERMAN_4, apply_layer0_rules

ROOT = Path(r"d:\Gemini\PlanetAlcatraz2-ZH")
L10N = ROOT / "l10n"
WORK = ROOT / "work"
SHARD_DIR = L10N / "qa_shards"
REV_DIR = L10N / "qa_reviews"
BASE14_DIR = L10N / "working_baseline_14"
SHEET14_DIR = WORK / "neon_sheets_14"
OVERRIDES_PATH = L10N / "manual_overrides.json"

SHARDS_14 = (
    [f"qa_dialogs_{i:02d}" for i in range(11, 16)]
    + [f"qa_shouts_cs_{i:02d}" for i in range(1, 9)]
    + ["qa_media_ui_01"]
)


def main():
    BASE14_DIR.mkdir(parents=True, exist_ok=True)
    SHEET14_DIR.mkdir(parents=True, exist_ok=True)

    ovr_doc = json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))
    overrides = ovr_doc["overrides"]

    stats = {
        "shards": 0,
        "entries": 0,
        "astra_applied": 0,
        "layer0_only_fixed": 0,
        "layer0_post_astra_fixed": 0,
        "rejected_preserved": 0,
    }

    for sid in SHARDS_14:
        rev = json.loads((REV_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        shard = json.loads((SHARD_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        stats["shards"] += 1
        stats["rejected_preserved"] += len(rev.get("rejected_fixes", []))

        astra_map = {fx["id"]: fx for fx in rev.get("fixes", [])}
        merged_items = []
        tsv_lines = []

        for idx, it in enumerate(shard["items"], 1):
            iid = it["id"]
            ru = it["ru"]
            orig_zh = it["zh"]
            cur_zh = orig_zh
            source_tags = []
            reason_parts = []

            if iid in astra_map:
                fx = astra_map[iid]
                cur_zh = fx["new_zh"]
                source_tags.append(f"astra_high:{sid}:{fx.get('severity','P1')}")
                reason_parts.append(fx.get("reason", ""))
                stats["astra_applied"] += 1

            after_l0, l0_reasons = apply_layer0_rules(ru, cur_zh)
            if after_l0 != cur_zh:
                if source_tags:
                    stats["layer0_post_astra_fixed"] += 1
                else:
                    stats["layer0_only_fixed"] += 1
                cur_zh = after_l0
                source_tags.append("layer0:" + ",".join(sorted(set(l0_reasons))))
                reason_parts.append("Layer0清洗(" + ",".join(sorted(set(l0_reasons))) + ")")

            errs = validate_entry(ru, cur_zh)
            assert not errs, f"Validation failed on {sid}/{iid}: {errs}\nRU={ru}\nZH={cur_zh}"

            for w in GERMAN_4 + ["威慑力", "孔德拉特", "孔德拉季", "康德拉特", "戴洛斯", "公猪牛", "食人魔", "不多——给"]:
                assert w not in cur_zh, f"Residual forbidden term {w!r} in {sid}/{iid}: {cur_zh}"
            if re.search(r"\{выход\}", ru, re.I):
                assert "{退出}" not in cur_zh, f"Residual {{退出}} in {sid}/{iid}: {cur_zh}"

            if cur_zh != orig_zh and sid != "qa_media_ui_01":
                for aid in it["all_ids"]:
                    overrides[aid] = {
                        "shard": sid,
                        "ctx": it["ctx"],
                        "ru": ru,
                        "orig_zh": orig_zh,
                        "zh": cur_zh,
                        "source": " + ".join(source_tags),
                        "reason": "；".join(p for p in reason_parts if p),
                    }

            merged_items.append({
                "id": iid,
                "all_ids": it["all_ids"],
                "ctx": it["ctx"],
                "ru": ru,
                "orig_zh": orig_zh,
                "zh": cur_zh,
                "changed_by_astra_or_l0": (cur_zh != orig_zh),
                "source": " + ".join(source_tags) if source_tags else "first_pass",
            })

            ru_t = ru.replace("\t", " ").replace("\r", "").replace("\n", "\\n")
            zh_t = cur_zh.replace("\t", " ").replace("\r", "").replace("\n", "\\n")
            ctx_t = it["ctx"].replace("\t", " ")
            tsv_lines.append(f"{idx}\t{iid}\t{ctx_t}\t{ru_t}\t{zh_t}")
            stats["entries"] += 1

        (BASE14_DIR / f"{sid}.json").write_text(
            json.dumps({"shard_id": sid, "group": shard["group"], "items": merged_items}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        out_tsv = SHEET14_DIR / f"{sid}.tsv"
        out_tsv.write_text("\n".join(tsv_lines) + "\n", encoding="utf-8")
        print(f"  {out_tsv.name:24s}: {len(tsv_lines):3d} lines, {out_tsv.stat().st_size:7,d} B")

    ovr_doc["meta"]["stage"] = "all31_astra_and_l0_merged_pre_neon14"
    ovr_doc["meta"]["total_overrides"] = len(overrides)
    ovr_doc["meta"]["qa14_merge_stats"] = stats
    OVERRIDES_PATH.write_text(json.dumps(ovr_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("=== MERGE QA-14 COMPLETE (0 ERRORS, 0 RESIDUALS) ===")
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    print(f"Cumulative manual_overrides.json entries: {len(overrides)}")


if __name__ == "__main__":
    main()
