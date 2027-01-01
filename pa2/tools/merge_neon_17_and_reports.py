#!/usr/bin/env python3
"""
Validate & merge Strategy 2 Layer 1 (Gemini Neon High) cross-family fixes for the first 17 shards
onto l10n/manual_overrides.json, export l10n/layer2_arbitration_17.json, and generate
PA1-style detailed Markdown QA reports in work/qa_reports/report_<shard_id>.md + qa_17_overview.md.
"""
import collections
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from translate_worker import validate_entry

ROOT = Path(r"d:\Gemini\PlanetAlcatraz2-ZH")
L10N = ROOT / "l10n"
WORK = ROOT / "work"
SHARD_DIR = L10N / "qa_shards"
ASTRA_DIR = L10N / "qa_reviews"
BASE17_DIR = L10N / "working_baseline_17"
NEON_DIR = L10N / "neon_reviews_17"
REPORT_DIR = WORK / "qa_reports"
OVERRIDES_PATH = L10N / "manual_overrides.json"
ARB17_PATH = L10N / "layer2_arbitration_17.json"

FORBIDDEN_TERMS = ["齐格海尔", "卡梅拉德", "施内尔", "阿赫通", "威慑力", "孔德拉特", "孔德拉季", "康德拉特", "戴洛斯", "公猪牛", "食人魔", "不多——给"]


def norm_score(val) -> float:
    if val is None:
        return 0.0
    v = float(val)
    return round(v / 10.0, 2) if v > 10.0 else round(v, 2)


def esc_md(s: str) -> str:
    return s.replace("|", "\\|").replace("\r", "").replace("\n", "\\n")


def main():
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    ovr_doc = json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))
    overrides = ovr_doc["overrides"]

    shard_ids = [f"qa_core_{i:02d}" for i in range(1, 8)] + [f"qa_dialogs_{i:02d}" for i in range(1, 11)]

    all_arb = []
    overview_rows = []
    totals = collections.Counter()
    dash_added_log = []

    for sid in shard_ids:
        base_doc = json.loads((BASE17_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        astra_doc = json.loads((ASTRA_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        neon_doc = json.loads((NEON_DIR / f"{sid}.json").read_text(encoding="utf-8"))

        by_id = {it["id"]: it for it in base_doc["items"]}
        astra_by_id = {fx["id"]: fx for fx in astra_doc.get("fixes", [])}

        neon_applied = []
        neon_rejected = []
        neon_new_dashes = []

        for fx in neon_doc.get("fixes", []):
            fid = str(fx.get("id", ""))
            nzh = str(fx.get("zh", ""))
            if fid not in by_id:
                neon_rejected.append({"id": fid, "zh": nzh, "errs": ["unknown_id"], "reason": fx.get("reason", "")})
                continue
            it = by_id[fid]
            ru = it["ru"]
            cur_zh = it["zh"]
            if nzh.strip() == cur_zh.strip():
                continue
            errs = validate_entry(ru, nzh)
            # Also enforce Layer 0 forbidden terms
            for w in FORBIDDEN_TERMS:
                if w in nzh:
                    errs.append(f"forbidden_term:{w}")
            if re.search(r"\{выход\}", ru, re.I) and "{退出}" in nzh:
                errs.append("forbidden_exit_brace")
            if errs:
                neon_rejected.append({"id": fid, "ctx": it["ctx"], "ru": ru, "old_zh": cur_zh, "zh": nzh, "errs": errs, "reason": fx.get("reason", "")})
                continue

            if nzh.count("——") > cur_zh.count("——"):
                neon_new_dashes.append({"shard": sid, "id": fid, "ctx": it["ctx"], "ru": ru, "old_zh": cur_zh, "new_zh": nzh})

            # Apply into overrides
            prev_src = overrides[fid]["source"] if fid in overrides else "first_pass"
            prev_rsn = overrides[fid]["reason"] if fid in overrides else ""
            new_src = (prev_src + f" + neon_high_l1:{sid}:{fx.get('severity','P1')}") if prev_src != "first_pass" else f"neon_high_l1:{sid}:{fx.get('severity','P1')}"
            new_rsn = (prev_rsn + "；" + fx.get("reason", "")) if prev_rsn else fx.get("reason", "")
            for aid in it["all_ids"]:
                overrides[aid] = {
                    "shard": sid,
                    "ctx": it["ctx"],
                    "ru": ru,
                    "orig_zh": it["orig_zh"],
                    "zh": nzh,
                    "source": new_src,
                    "reason": new_rsn,
                }
            neon_applied.append({
                "id": fid,
                "ctx": it["ctx"],
                "severity": fx.get("severity", "P1"),
                "category": fx.get("category", "style"),
                "ru": ru,
                "pre_neon_zh": cur_zh,
                "new_zh": nzh,
                "reason": fx.get("reason", ""),
            })
            # Update in-memory current zh for arbitration context
            it["zh"] = nzh

        # Collect Layer 2 arbitration items
        shard_arb = []
        for ab in neon_doc.get("layer2_arbitration", []):
            aid = str(ab.get("id", ""))
            if aid not in by_id:
                continue
            it = by_id[aid]
            entry = {
                "shard_id": sid,
                "id": aid,
                "all_ids": it["all_ids"],
                "ctx": it["ctx"],
                "ru": it["ru"],
                "current_zh": it["zh"],
                "proposed_zh": ab.get("proposed_zh", ""),
                "reason": ab.get("reason", ""),
            }
            shard_arb.append(entry)
            all_arb.append(entry)

        dash_added_log.extend(neon_new_dashes)

        # Count stats for this shard
        astra_cnt = len(astra_doc.get("fixes", []))
        astra_rej = astra_doc.get("rejected_fixes", [])
        l0_cnt = sum(1 for it in base_doc["items"] if "layer0:" in it["source"] or "surgical_override" in it["source"])
        n_p0 = sum(1 for x in neon_applied if x["severity"] == "P0")
        n_p1 = sum(1 for x in neon_applied if x["severity"] != "P0")
        a_score = norm_score(astra_doc.get("score"))
        n_score = norm_score(neon_doc.get("score"))

        totals["entries"] += len(base_doc["items"])
        totals["astra_fixes"] += astra_cnt
        totals["astra_rej"] += len(astra_rej)
        totals["l0_fixes"] += l0_cnt
        totals["neon_applied"] += len(neon_applied)
        totals["neon_p0"] += n_p0
        totals["neon_p1"] += n_p1
        totals["neon_rej"] += len(neon_rejected)
        totals["arb"] += len(shard_arb)

        overview_rows.append({
            "shard_id": sid,
            "entries": len(base_doc["items"]),
            "astra_score": a_score,
            "astra_fixes": astra_cnt,
            "l0_fixes": l0_cnt,
            "neon_score": n_score,
            "neon_applied": len(neon_applied),
            "neon_p0": n_p0,
            "neon_p1": n_p1,
            "neon_rej": len(neon_rejected),
            "arb": len(shard_arb),
        })

        # Write PA1-style detailed Markdown report for this shard
        md = [
            f"# Phase 4 切法 2 跨家族盲审详报 · `{sid}`",
            "",
            f"**Astra High 初审评分：{a_score:.2f} / 10** ｜ **Gemini Neon High 跨家族复查评分：{n_score:.2f} / 10**",
            "",
            f"- **Astra High 摘要**：{astra_doc.get('summary', '')}",
            f"- **Gemini Neon High 跨家族摘要**：{neon_doc.get('summary', '')}",
            "",
            "## 一、核验统计",
            "",
            "| 核验项目 | 实际结果 |",
            "|---|---:|",
            f"| 分片条目数 | {len(base_doc['items'])} |",
            f"| Astra High 有效修订 | {astra_cnt} |",
            f"| Astra High 硬校验拦截（`[censored]` 保护） | {len(astra_rej)} |",
            f"| 第 0 层静态清洗 / 外科定案 | {l0_cnt} |",
            f"| 第 1 层 Neon High 跨家族有效修订 | {len(neon_applied)}（P0={n_p0}, P1={n_p1}） |",
            f"| 第 1 层 Neon High 校验拦截 | {len(neon_rejected)} |",
            f"| 移交第 2 层 `astra high` 仲裁条目 | {len(shard_arb)} |",
            "",
            "---",
            "",
            "## 二、第 1 层 Gemini Neon High 跨家族修订清单（P0 + P1）",
            "",
        ]
        if neon_applied:
            p0_list = [x for x in neon_applied if x["severity"] == "P0"]
            p1_list = [x for x in neon_applied if x["severity"] != "P0"]
            if p0_list:
                md.append(f"### P0 清单（{len(p0_list)} 条）\n")
                for idx, x in enumerate(p0_list, 1):
                    md.extend([
                        f"#### P0-{idx:02d}　`{x['ctx']}`（`{x['id']}` · {x['category']}）",
                        f"- **RU**：`{x['ru']}`",
                        f"- **复查前**：`{x['pre_neon_zh']}`",
                        f"- **修订后**：`{x['new_zh']}`",
                        f"- **说明**：{x['reason']}",
                        "",
                    ])
            if p1_list:
                md.append(f"### P1 清单（{len(p1_list)} 条）\n")
                md.append("| 定位 | 类别 | RU | 复查前 | 修订后 | 问题说明 |")
                md.append("|---|---|---|---|---|---|")
                for x in p1_list:
                    md.append(f"| `{esc_md(x['ctx'])}` | {esc_md(x['category'])} | {esc_md(x['ru'][:90])} | {esc_md(x['pre_neon_zh'][:90])} | {esc_md(x['new_zh'][:90])} | {esc_md(x['reason'])} |")
                md.append("")
        else:
            md.append("本分片跨家族复查无新增 P0/P1 修订。\n")

        md.extend([
            "---",
            "",
            f"## 三、移交第 2 层 `astra high` 仲裁清单（{len(shard_arb)} 条）",
            "",
        ])
        if shard_arb:
            md.append("| 定位 | ID | RU | 当前译文 | 拟议译文 | 仲裁原因 |")
            md.append("|---|---|---|---|---|---|")
            for x in shard_arb:
                md.append(f"| `{esc_md(x['ctx'])}` | `{x['id']}` | {esc_md(x['ru'][:100])} | {esc_md(x['current_zh'][:100])} | {esc_md(x['proposed_zh'][:100])} | {esc_md(x['reason'])} |")
            md.append("")
        else:
            md.append("本分片无移交第 2 层仲裁条目。\n")

        md.extend([
            "---",
            "",
            f"## 四、Astra High 历史修订与拦截明细（有效 {astra_cnt} 条 / 拦截 {len(astra_rej)} 条）",
            "",
        ])
        if astra_rej or neon_rejected:
            md.append("### 拦截与过滤项复核\n")
            for rj in astra_rej:
                md.append(f"- **[Astra 拦截]** `{rj.get('id')}` · 错误 `{rj.get('errs')}` · 原因：{rj.get('reason')}")
            for rj in neon_rejected:
                md.append(f"- **[Neon 拦截]** `{rj.get('id')}` (`{rj.get('ctx','')}`) · 错误 `{rj.get('errs')}` · 原因：{rj.get('reason')}")
            md.append("")
        if astra_doc.get("fixes"):
            md.append("<details><summary>展开本分片 Astra High 全部修订明细</summary>\n")
            md.append("| 级别 | 定位 | ID | 原初译 | Astra 建议修订 | 说明 |")
            md.append("|---|---|---|---|---|---|")
            for fx in astra_doc["fixes"]:
                ctx = by_id[fx["id"]]["ctx"] if fx["id"] in by_id else ""
                md.append(f"| {fx.get('severity','P1')} | `{esc_md(ctx)}` | `{fx['id']}` | {esc_md(fx['old_zh'][:80])} | {esc_md(fx['new_zh'][:80])} | {esc_md(fx.get('reason',''))} |")
            md.append("\n</details>\n")

        (REPORT_DIR / f"report_{sid}.md").write_text("\n".join(md), encoding="utf-8")

    # Save updated manual_overrides.json & layer2_arbitration_17.json
    ovr_doc["meta"] = {
        "stage": "strategy2_qa17_closed_with_neon_l1",
        "total_overrides": len(overrides),
        "totals": dict(totals),
        "neon_new_dashes_count": len(dash_added_log),
    }
    OVERRIDES_PATH.write_text(json.dumps(ovr_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ARB17_PATH.write_text(json.dumps({"count": len(all_arb), "items": all_arb}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Write overview report
    avg_a = sum(r["astra_score"] for r in overview_rows) / len(overview_rows)
    avg_n = sum(r["neon_score"] for r in overview_rows) / len(overview_rows)
    ov = [
        "# 《地牢清洁工 2：猎捕黑方块》Phase 4 切法 2 前 17 片盲审总览报告",
        "",
        f"> **覆盖范围**：`qa_core_01..07` + `qa_dialogs_01..10`（共 **17 片 / {totals['entries']:,} 条**）  ",
        f"> **双家族评分**：Astra High 均分 **`{avg_a:.2f} / 10`** ｜ Gemini Neon High 跨家族复查均分 **`{avg_n:.2f} / 10`**  ",
        f"> **累计安全合入覆写**：**{len(overrides):,} 条**（落盘至 `l10n/manual_overrides.json`）  ",
        f"> **移交第 2 层 `astra high` 仲裁池**：**{len(all_arb)} 条**（落盘至 `l10n/layer2_arbitration_17.json`）",
        "",
        "## 分片汇总表",
        "",
        "| 分片 | 条目数 | Astra 评分 | Astra 修订 | 第0层/外科 | Neon 评分 | Neon 有效修订 (P0/P1) | Neon 拦截 | 第2层仲裁 | 详报 |",
        "|---|---:|---:|---:|---:|---:|---|---:|---:|---|",
    ]
    for r in overview_rows:
        ov.append(
            f"| `{r['shard_id']}` | {r['entries']} | {r['astra_score']:.2f} | {r['astra_fixes']} | {r['l0_fixes']} | {r['neon_score']:.2f} | {r['neon_applied']} ({r['neon_p0']}/{r['neon_p1']}) | {r['neon_rej']} | {r['arb']} | [report_{r['shard_id']}.md](report_{r['shard_id']}.md) |"
        )
    ov.extend([
        f"| **合计 / 均值** | **{totals['entries']}** | **{avg_a:.2f}** | **{totals['astra_fixes']}** | **{totals['l0_fixes']}** | **{avg_n:.2f}** | **{totals['neon_applied']} ({totals['neon_p0']}/{totals['neon_p1']})** | **{totals['neon_rej']}** | **{totals['arb']}** | — |",
        "",
        "## 破折号（`——`）新增回扫审计",
        "",
        f"本轮 Neon High 修订中共新增 `——` 的条目：**{len(dash_added_log)} 条**。",
    ])
    for d in dash_added_log[:25]:
        ov.append(f"- `{d['shard']}` `{d['ctx']}`：`{d['new_zh'][:90]}`")
    (REPORT_DIR / "qa_17_overview.md").write_text("\n".join(ov) + "\n", encoding="utf-8")

    print("=== STRATEGY 2 QA-17 MERGE & REPORTS COMPLETE ===")
    print(json.dumps(dict(totals), ensure_ascii=False, indent=2))
    print(f"Total manual_overrides.json entries: {len(overrides)}")
    print(f"Layer 2 arbitration queue (17 shards): {len(all_arb)} items -> {ARB17_PATH}")
    print(f"Neon fixes adding '——': {len(dash_added_log)}")
    for d in dash_added_log:
        print(f"  [NEW_DASH] {d['shard']} {d['ctx']}: {d['new_zh'][:90]}")


if __name__ == "__main__":
    main()
