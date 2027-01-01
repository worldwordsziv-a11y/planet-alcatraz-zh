#!/usr/bin/env python3
"""
Apply ALL user rulings (A1-A5 + per-item 61 uncertain rulings) cleanly onto:
  1. l10n/manual_overrides.json (final locked overrides for all 30 text shards)
  2. l10n/video_subtitles.json (all 37 cues for 1c.ogm updated with final qa_media_ui_01 rulings)
  3. tools/localize_ui_dds.py (gui_char.dds Goblin note & Hartmann dossier updated with final rulings)
  4. work/qa_reports/report_<shard_id>.md for all 31 shards + qa_31_overview.md
Validates 100% of 21,107 entries with zero validation errors and zero forbidden-term leaks.
"""
import collections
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
ASTRA_DIR = L10N / "qa_reviews"
BASE17_DIR = L10N / "working_baseline_17"
BASE14_DIR = L10N / "working_baseline_14"
NEON17_DIR = L10N / "neon_reviews_17"
NEON14_DIR = L10N / "neon_reviews_14"
REPORT_DIR = WORK / "qa_reports"
OVERRIDES_PATH = L10N / "manual_overrides.json"
RECHECK_SUMMARY = L10N / "astra_recheck_summary.json"

FORBIDDEN_TERMS = ["齐格海尔", "卡梅拉德", "施内尔", "阿赫通", "威慑力", "孔德拉特", "孔德拉季", "康德拉特", "戴洛斯", "公猪牛", "食人魔", "不多——给"]

# Exact user rulings for the 20 distinct individual uncertain items (the other 37+ are dual-agreed unlocks!)
USER_UNCERTAIN_EXACT = {
    "core-190953599ad5cb05be41a715": ("astra", None),   # #01 蠢羊
    "core-0e3b681cb3fddf99438ddbc4": ("neon", None),    # #04 石头屌
    "core-3bb55baaf35302b3042412a2": ("neon", None),    # #07 生命值恢复速度极快
    "core-2955f21a610004d7987ffada": ("astra", None),   # #08 阴阳破玩意儿
    "dialogs-f68ff02300439be7abe988b5": ("astra", None),# #43 横着跑的马拉松，痛快干一回
    "dialogs-b413117d0fe24eaea33739e7": ("pre", None),  # #44 听福尔斯说
    "dialogs-f6e47583e519bf6d56ddd3da": ("pre", None),  # #45 据福尔斯说
    "dialogs-a82be3c42a75a93b35153ce1": ("astra", None),# #47 该讨的全跟他讨回来
    "dialogs-1dcd412f929298eb570d40f0": ("astra", None),# #48 该讨的全跟他讨回来
    "dialogs-912fca370ad3de12d7a16a36": ("astra", None),# #49 撬棍老爹
    "dialogs-1078ae31bd05ab1d220e5ea0": ("astra", None),# #50 “康德拉季”个底朝天
    "dialogs-3ce22551d00eea7d013bce93": ("neon", None), # #51 营房里
    "dialogs-8e2ce5abbdd33d74f1361259": ("astra", None),# #52 嗐，平头百姓的消遣
    "dialogs-5cc113befc93377f45da7346": ("astra", None),# #53 乐吧，神鸡排
    "dialogs-fb0420766cf90fc410ddefeb": ("neon", None), # #54 少一点，我可不卖
    "dialogs-b7218de258207ad024b110c8": ("neon", None), # #56 啊……
    "shouts-93e1d33fdcfa3b4af9c927f7": ("astra", None), # #57 连那张厚脸皮都给脱光了
    "shouts-815160641528201c09917748": ("neon", None),  # #58 完了！
    "shouts-3e8d96f6ac40ad3579ce989a": ("custom", "干掉狂吐菇！"), # #61 狂吐菇
}

# Pure Chinese translationese/dash categories where A4 routes disagree -> Neon
NEON_STYLE_CATS = {"translationese", "dash", "dash_or_punctuation", "punctuation", "prose_style", "collocation_naturalness", "style"}


def is_style_only_disagree(rec: dict) -> bool:
    cat = (rec.get("category") or "").lower()
    arsn = rec.get("astra_reason") or ""
    # If Astra explicitly cites Russian meaning/slang/pun/locked-term/entity error, keep Astra!
    if any(k in arsn for k in ["原意", "黑话", "俚语", "双关", "锁定", "专名", "人名", "地名", "武器", "误改", "遗漏", "丢失", "削弱", "改变", "数量", "性别", "人称", "词条", "属格", "宾格"]):
        return False
    if cat in NEON_STYLE_CATS or any(k in cat for k in ["翻译腔", "破折号", "标点", "搭配"]):
        return True
    return False


def choose_final_zh(rec: dict) -> tuple[str, str]:
    """Return (chosen_zh, decision_tag) honoring A1-A5."""
    iid = rec["id"]
    verdict = rec["verdict"]
    ru = rec["ru"]
    pre = rec["pre_neon_zh"]
    neon = rec["neon_zh"]
    astra = rec["astra_zh"] or pre

    # 1. Exact user rulings on the 20 distinct uncertain items
    if iid in USER_UNCERTAIN_EXACT:
        mode, custom = USER_UNCERTAIN_EXACT[iid]
        if mode == "custom":
            return custom, "user_ruling_exact"
        if mode == "neon":
            return neon, "user_ruling_neon"
        if mode == "astra":
            return astra, "user_ruling_astra"
        return pre, "user_ruling_pre"

    # 2. Agreed by both models
    if verdict == "agree":
        return neon, "consensus_agree"

    # 3. A3: qa_media_ui_01 2 disagreements -> Astra
    if rec["shard_id"] == "qa_media_ui_01":
        return astra, "user_A3_astra"

    # 4. A1: Водка «Облом» -> 歇菜
    if "облом" in ru.lower() or "奥勃洛" in pre or ("扫兴" in astra and ("没戏" in neon or "伏特加" in ru.lower() or "jin_roh" in rec["ctx"])):
        # Use Astra's structure (which already aligned with task/grammar) and replace 扫兴/没戏/奥勃洛摩夫 -> 歇菜
        cand = astra
        for old in ["扫兴", "没戏", "奥勃洛摩夫"]:
            if old in cand and ("伏特加" in cand or "“" + old + "”" in cand or "jin_roh" in rec["ctx"] or "VODKA_OBLOM" in rec["ctx"]):
                cand = cand.replace(old, "歇菜")
        return cand, "user_A1_vodka_xiecai"

    # 5. A2: Hybrid core-table cluster rulings
    if rec["ctx"].startswith("locations.csv"):
        return neon, "user_A2_locations_neon"
    if "KEY_UNGAN_HOUSE" in rec["ctx"] or ("翁甘" in astra and "翁甘" not in neon):
        return neon, "user_A2_ungan_no_wenggan"
    if any(k in ru.lower() for k in ["бугор", "бугра", "бугре", "кондратоман", "верхнедорож", "верхняя дорога", "мутный глаз", "мутного глаза", "потолстин"]):
        return astra, "user_A2_core_astra"

    # 6. Remaining 37+ dual-agreed uncertain unlocks (A5 Q1 approved!)
    if verdict == "uncertain":
        # If Neon and Astra wrote the exact same string OR Astra explicitly recommends Neon's unified display name
        if neon.strip() == astra.strip():
            return neon, "user_A5_unlock_agreed"
        if any(k in rec["astra_reason"] for k in ["建议全局统一", "建议采用", "建议统一", "建议按角色显示名", "建议解锁后统一", "暂推荐"]):
            # Use Astra's text if it already has the unified name, else Neon's
            if astra.strip() != pre.strip():
                return astra, "user_A5_unlock_astra"
            return neon, "user_A5_unlock_neon"
        return astra, "user_A5_uncertain_astra"

    # 7. A4: Remaining disagree split by category
    if is_style_only_disagree(rec):
        return neon, "user_A4_style_neon"
    return astra, "user_A4_meaning_astra"


def norm_score(val) -> float:
    if val is None:
        return 0.0
    v = float(val)
    return round(v / 10.0, 2) if v > 10.0 else round(v, 2)


def esc_md(s: str) -> str:
    return (s or "").replace("|", "\\|").replace("\r", "").replace("\n", "\\n")


def main():
    recheck = json.loads(RECHECK_SUMMARY.read_text(encoding="utf-8"))
    all_rec = {x["id"]: x for x in (recheck["agreed"] + recheck["disagreed"] + recheck["uncertain"])}

    ovr_doc = json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))
    overrides = ovr_doc["overrides"]

    # First, load all 31 shards baseline (pre-Neon) to rebuild overrides cleanly & deterministically
    manifest = json.loads((SHARD_DIR / "manifest.json").read_text(encoding="utf-8"))
    dec_counts = collections.Counter()
    media_ui_final = {}  # id -> zh
    all_final_entries = {}  # id -> (ru, zh, ctx, all_ids)
    overview_rows = []
    totals = collections.Counter()

    # Rebuild overrides cleanly from working_baseline_17 + working_baseline_14 + final decisions
    final_overrides = {}

    for s in manifest["shards"]:
        sid = s["shard_id"]
        if (BASE17_DIR / f"{sid}.json").exists():
            base = json.loads((BASE17_DIR / f"{sid}.json").read_text(encoding="utf-8"))
            neon = json.loads((NEON17_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        else:
            base = json.loads((BASE14_DIR / f"{sid}.json").read_text(encoding="utf-8"))
            neon = json.loads((NEON14_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        astra = json.loads((ASTRA_DIR / f"{sid}.json").read_text(encoding="utf-8"))

        neon_fx_by_id = {fx["id"]: fx for fx in neon.get("fixes", [])}
        shard_final_changes = []

        for it in base["items"]:
            iid = it["id"]
            ru = it["ru"]
            orig_zh = it["orig_zh"]
            cur_zh = it["zh"]  # post-Astra + Layer0
            src_tag = it["source"]
            reason = ""

            if iid in all_rec:
                rec = all_rec[iid]
                chosen, dtag = choose_final_zh(rec)
                # Ensure chosen passes hard validator; fallback safely if Astra had a rare validator warning
                errs = validate_entry(ru, chosen)
                if errs:
                    # Fallback to neon if valid, else pre
                    if not validate_entry(ru, rec["neon_zh"]):
                        chosen, dtag = rec["neon_zh"], dtag + "_val_fb_neon"
                    else:
                        chosen, dtag = rec["pre_neon_zh"], dtag + "_val_fb_pre"
                # Re-run Layer 0 guard on chosen (prevent any forbidden term re-entry!)
                chosen2, l0r = apply_layer0_rules(ru, chosen)
                if chosen2 != chosen:
                    chosen = chosen2
                    dtag += "+l0guard"
                dec_counts[dtag] += 1
                if chosen != cur_zh:
                    shard_final_changes.append((iid, it["ctx"], ru, cur_zh, chosen, dtag, rec.get("astra_reason") or rec.get("neon_reason", "")))
                cur_zh = chosen
                src_tag = (src_tag + " + " + dtag) if src_tag != "first_pass" else dtag
                reason = rec.get("astra_reason") or rec.get("neon_reason", "")

            # Global user A1 & A5#61 unifications across ALL entries (even untouched by Neon):
            # 1) Водка «Облом» -> 歇菜 (where RU mentions Облом vodka/bottle/case, NOT colloquial "такой облом"=真扫兴!)
            if re.search(r'["«]?облом', ru, re.I) and any(k in ru.lower() for k in ["водк", "ящик", "бутыл", "обломов", "бар"]) and "扫兴" in cur_zh:
                cur_zh = cur_zh.replace("扫兴", "歇菜")
                src_tag += "+global_A1_xiecai"
                dec_counts["global_A1_xiecai"] += 1
            if "VODKA_OBLOM" in it["ctx"] and "扫兴" in cur_zh:
                cur_zh = cur_zh.replace("扫兴", "歇菜")
                src_tag += "+global_A1_xiecai"
                dec_counts["global_A1_xiecai"] += 1
            # 2) Блевантон -> 狂吐菇 (user A5#61 locked PA1 term across all items/monsters/shouts/dialogs!)
            if "блевантон" in ru.lower() and "呕吐菇" in cur_zh:
                cur_zh = cur_zh.replace("呕吐菇", "狂吐菇")
                src_tag += "+global_A5_kuangtugu"
                dec_counts["global_A5_kuangtugu"] += 1
            # 3) Remove any stray "巫毒祭司翁甘" -> "巫毒祭司" (user A2)
            if "巫毒祭司翁甘" in cur_zh:
                cur_zh = cur_zh.replace("巫毒祭司翁甘", "巫毒祭司")
                src_tag += "+global_A2_ungan"
                dec_counts["global_A2_ungan"] += 1

            # Final strict validation assertion
            errs = validate_entry(ru, cur_zh)
            assert not errs, f"FINAL VALIDATION FAIL on {sid}/{iid}: {errs}\nRU={ru}\nZH={cur_zh}"
            for w in FORBIDDEN_TERMS:
                assert w not in cur_zh, f"FORBIDDEN TERM {w} in {sid}/{iid}: {cur_zh}"
            if re.search(r"\{выход\}", ru, re.I):
                assert "{退出}" not in cur_zh, f"FORBIDDEN {{退出}} in {sid}/{iid}: {cur_zh}"

            if sid == "qa_media_ui_01":
                media_ui_final[iid] = cur_zh
            elif cur_zh != orig_zh:
                for aid in it["all_ids"]:
                    final_overrides[aid] = {
                        "shard": sid,
                        "ctx": it["ctx"],
                        "ru": ru,
                        "orig_zh": orig_zh,
                        "zh": cur_zh,
                        "source": src_tag,
                        "reason": reason,
                    }
            all_final_entries[iid] = (ru, cur_zh, it["ctx"], it["all_ids"])

        # Stats & report for shards 18..31 (and refresh overview for ALL 31 shards!)
        a_score = norm_score(astra.get("score"))
        n_score = norm_score(neon.get("score"))
        a_cnt = len(astra.get("fixes", []))
        n_cnt = len(neon.get("fixes", []))
        f_cnt = len(shard_final_changes)
        overview_rows.append({
            "shard_id": sid, "entries": len(base["items"]),
            "astra_score": a_score, "astra_fixes": a_cnt,
            "neon_score": n_score, "neon_fixes": n_cnt,
            "post_recheck_changes": f_cnt,
        })
        totals["entries"] += len(base["items"])
        totals["astra_fixes"] += a_cnt
        totals["neon_fixes"] += n_cnt
        totals["post_recheck_changes"] += f_cnt

        # Write detailed PA1-style report for shards not yet written (or refresh shards 18..31)
        rep_path = REPORT_DIR / f"report_{sid}.md"
        if not rep_path.exists() or sid not in ([f"qa_core_{i:02d}" for i in range(1,8)] + [f"qa_dialogs_{i:02d}" for i in range(1,11)]):
            md = [
                f"# Phase 4 双轮异构盲审与对抗终审详报 · `{sid}`",
                "",
                f"**Astra High 初审评分：{a_score:.2f} / 10** ｜ **Gemini Neon High 复查评分：{n_score:.2f} / 10**",
                "",
                f"- **Astra High 摘要**：{astra.get('summary', '')}",
                f"- **Gemini Neon High 摘要**：{neon.get('summary', '')}",
                "",
                "## 一、核验统计",
                "",
                "| 核验项目 | 实际结果 |",
                "|---|---:|",
                f"| 分片条目数 | {len(base['items'])} |",
                f"| Astra High 初审有效修订 | {a_cnt}（拦截 {len(astra.get('rejected_fixes', []))}） |",
                f"| Neon High 跨家族修订 | {n_cnt}（移交仲裁 {len(neon.get('layer2_arbitration', []))}） |",
                f"| 经对抗复核与用户拍板后最终采纳变动 | {f_cnt} |",
                "",
                "---",
                "",
                f"## 二、最终采纳修订明细（{f_cnt} 条）",
                "",
            ]
            if shard_final_changes:
                md.append("| 定位 | 裁决来源 | RU | 复查前 | 最终定案 | 依据 |")
                md.append("|---|---|---|---|---|---|")
                for iid, ctx, ru, pre_z, fin_z, dtag, rsn in shard_final_changes:
                    md.append(f"| `{esc_md(ctx)}` | `{dtag}` | {esc_md(ru[:80])} | {esc_md(pre_z[:80])} | {esc_md(fin_z[:80])} | {esc_md(rsn[:90])} |")
                md.append("")
            else:
                md.append("本分片复核后无额外变动。\n")
            if astra.get("fixes"):
                md.append("---\n\n<details><summary>展开本分片 Astra High 初审全部修订明细</summary>\n")
                md.append("| 级别 | 定位 | ID | 原初译 | Astra 建议修订 | 说明 |")
                md.append("|---|---|---|---|---|---|")
                by_id_b = {it["id"]: it for it in base["items"]}
                for fx in astra["fixes"]:
                    ctx = by_id_b[fx["id"]]["ctx"] if fx["id"] in by_id_b else ""
                    md.append(f"| {fx.get('severity','P1')} | `{esc_md(ctx)}` | `{fx['id']}` | {esc_md(fx['old_zh'][:80])} | {esc_md(fx['new_zh'][:80])} | {esc_md(fx.get('reason',''))} |")
                md.append("\n</details>\n")
            rep_path.write_text("\n".join(md), encoding="utf-8")

    # Save final manual_overrides.json
    final_ovr_doc = {
        "meta": {
            "stage": "phase4_final_locked_all31",
            "total_overrides": len(final_overrides),
            "decision_breakdown": dict(dec_counts),
            "totals": dict(totals),
        },
        "overrides": final_overrides,
    }
    OVERRIDES_PATH.write_text(json.dumps(final_ovr_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Sync qa_media_ui_01 final rulings into l10n/video_subtitles.json!
    vsub_path = L10N / "video_subtitles.json"
    vsub = json.loads(vsub_path.read_text(encoding="utf-8"))
    v_changed = 0
    for i, cue in enumerate(vsub["videos"][0]["cues"], 1):
        vid = f"video-1c-{i:02d}"
        if vid in media_ui_final:
            new_zh = media_ui_final[vid].replace("\\n", "\n")
            if new_zh != cue["zh"]:
                cue["zh"] = new_zh
                v_changed += 1
    vsub_path.write_text(json.dumps(vsub, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Sync qa_media_ui_01 final rulings into tools/localize_ui_dds.py (gui_char.dds Goblin letter & Hartmann dossier)!
    ui_script_path = ROOT / "tools" / "localize_ui_dds.py"
    ui_code = ui_script_path.read_text(encoding="utf-8")
    # Update paras[0..4] and d_paras[0] in gui_char.dds
    old_paras_block = '''    paras = [
        "相比第一部，本作的游戏机制进行了彻底革新，如今终于完全按我开发之初的设想来运转了。",
        "主角是一名几十次直面死神的职业军人。这意味着哪怕在游戏伊始，哈特曼中士也不是可怜的病秧子，而是能够解决任何难题的老练破坏战专家。",
        "换句话说，他极为强悍、精明、果断，精通多项特种技能，历经艰苦的军旅历练，带出过无数新兵，绝不会任由旁人来教他打仗。",
        "中士的“生命值”不会凭空增长，监狱冒险途中也不会冒出什么“升级”。这一次，你扮演的是一个早已成熟定型的成年硬汉。",
        "不过，如果你更偏爱练级养成而非硬核写实，大可放心选择游戏中的“替代模式”，它正是专为你准备的，顺带一提，做得同样扎实。",
    ]'''
    new_paras = [
        media_ui_final["ui-guichar-goblin-p1"],
        media_ui_final["ui-guichar-goblin-p2"],
        media_ui_final["ui-guichar-goblin-p3"],
        media_ui_final["ui-guichar-goblin-p4"],
        media_ui_final["ui-guichar-goblin-p5"],
    ]
    new_paras_block = "    paras = [\n" + "\n".join(f'        "{p}",' for p in new_paras) + "\n    ]"
    assert old_paras_block in ui_code, "Could not locate Goblin paras block in localize_ui_dds.py"
    ui_code = ui_code.replace(old_paras_block, new_paras_block, 1)

    old_dp1 = '"欧洲人面孔。灰色双眼。薄唇，唇形寻常。鼻梁挺直，不宽。右颊有一道刀疤。下巴轮廓分明，略微前突。咬合端正。肤色白皙，但非白化病。眉毛平直，眉形寻常。额头饱满，不后倾，较宽。双耳健全。颈部粗壮结实。神情专注。体格魁梧。",'
    new_dp1 = f'"{media_ui_final["ui-guichar-dossier-p1"]}",'
    assert old_dp1 in ui_code, "Could not locate Hartmann dossier p1 in localize_ui_dds.py"
    ui_code = ui_code.replace(old_dp1, new_dp1, 1)
    ui_script_path.write_text(ui_code, encoding="utf-8")

    # Write full 31-shard executive overview report
    avg_a = sum(r["astra_score"] for r in overview_rows) / len(overview_rows)
    avg_n = sum(r["neon_score"] for r in overview_rows) / len(overview_rows)
    ov = [
        "# 《地牢清洁工 2：猎捕黑方块》Phase 4 全量 31 分片双轮盲审与终审总览报告",
        "",
        f"> **覆盖范围**：全游戏 100% 文本 + `1c.ogm` 37 条视频字幕 + 27 条烘焙 UI 文案（共 **31 片 / {totals['entries']:,} 条**）  ",
        f"> **双模型评分**：Astra High 均分 **`{avg_a:.2f} / 10`** ｜ Gemini Neon High 复查均分 **`{avg_n:.2f} / 10`**  ",
        f"> **最终定案覆写总量**：**{len(final_overrides):,} 条**（`l10n/manual_overrides.json`，0 校验错误、0 禁用词残留）  ",
        f"> **视频与 UI 同步精修**：`1c.ogm` 字幕更新 **{v_changed} 条**，`gui_char.dds` 哥布林信与哈特曼档案同步重渲染",
        "",
        "## 分片总览表（全部 31 片）",
        "",
        "| 分片 | 条目数 | Astra 评分 | Astra 修订 | Neon 评分 | Neon 修订 | 终审采纳变动 | 详报 |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in overview_rows:
        ov.append(
            f"| `{r['shard_id']}` | {r['entries']} | {r['astra_score']:.2f} | {r['astra_fixes']} | {r['neon_score']:.2f} | {r['neon_fixes']} | {r['post_recheck_changes']} | [report_{r['shard_id']}.md](report_{r['shard_id']}.md) |"
        )
    ov.append(f"| **合计 / 均值** | **{totals['entries']}** | **{avg_a:.2f}** | **{totals['astra_fixes']}** | **{avg_n:.2f}** | **{totals['neon_fixes']}** | **{totals['post_recheck_changes']}** | — |")
    (REPORT_DIR / "qa_31_overview.md").write_text("\n".join(ov) + "\n", encoding="utf-8")

    print("=== PHASE 4 FINAL LOCK COMPLETE (0 ERRORS, 0 FORBIDDEN LEAKS) ===")
    print(f"Final manual_overrides.json entries: {len(final_overrides)}")
    print(f"Decision breakdown: {json.dumps(dict(dec_counts), ensure_ascii=False, indent=2)}")
    print(f"Updated 1c.ogm cues: {v_changed}, updated gui_char.dds texts: OK")
    print(f"Generated 31 shard reports + {REPORT_DIR / 'qa_31_overview.md'}")


if __name__ == "__main__":
    main()
