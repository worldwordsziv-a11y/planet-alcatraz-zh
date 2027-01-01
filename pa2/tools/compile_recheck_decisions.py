#!/usr/bin/env python3
"""
Compile all 12 Astra High adversarial recheck batches into:
  - l10n/astra_recheck_summary.json (full structured verdicts)
  - work/qa_reports/user_decision_list.md (complete itemized disagree + uncertain list for user decision)
Also prints a thematic cluster analysis so the user can decide both systemic rules and individual edge cases cleanly.
"""
import collections
import json
import re
from pathlib import Path

ROOT = Path(r"d:\Gemini\PlanetAlcatraz2-ZH")
L10N = ROOT / "l10n"
WORK = ROOT / "work"
BDIR = L10N / "astra_recheck_batches"
ODIR = L10N / "astra_recheck_out"
RDIR = WORK / "qa_reports"
RDIR.mkdir(parents=True, exist_ok=True)


def esc(s: str) -> str:
    return (s or "").replace("|", "\\|").replace("\r", "").replace("\n", "\\n")


def main():
    manifest = json.loads((BDIR / "manifest.json").read_text(encoding="utf-8"))
    agreed = []
    disagreed = []
    uncertain = []

    for b in manifest["batches"]:
        bid = b["batch_id"]
        bdoc = json.loads((BDIR / f"{bid}.json").read_text(encoding="utf-8"))
        odoc = json.loads((ODIR / f"{bid}.json").read_text(encoding="utf-8"))
        by_id = {it["id"]: it for it in bdoc["items"]}
        for v in odoc["verdicts"]:
            iid = v["id"]
            orig = by_id[iid]
            rec = {
                "batch_id": bid,
                "shard_id": orig["shard_id"],
                "id": iid,
                "all_ids": orig["all_ids"],
                "ctx": orig["ctx"],
                "kind": orig["kind"],
                "category": orig.get("category", ""),
                "ru": orig["ru"],
                "pre_neon_zh": orig["pre_neon_zh"],
                "neon_zh": orig["neon_zh"],
                "neon_reason": orig.get("neon_reason", ""),
                "verdict": v["verdict"],
                "astra_zh": v.get("astra_zh", ""),
                "astra_reason": v.get("astra_reason", ""),
            }
            if v["verdict"] == "agree":
                agreed.append(rec)
            elif v["verdict"] == "disagree":
                disagreed.append(rec)
            else:
                uncertain.append(rec)

    summary = {
        "total": len(agreed) + len(disagreed) + len(uncertain),
        "agree_count": len(agreed),
        "disagree_count": len(disagreed),
        "uncertain_count": len(uncertain),
        "agreed": agreed,
        "disagreed": disagreed,
        "uncertain": uncertain,
    }
    (L10N / "astra_recheck_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Classify disagreements/uncertains into quick thematic clusters for overview
    all_open = disagreed + uncertain
    by_shard = collections.Counter(x["shard_id"] for x in all_open)
    by_kind = collections.Counter(x["kind"] for x in all_open)
    by_file = collections.Counter(x["ctx"].split(":")[0].split("(")[0] for x in all_open)

    # Detect recurring reason keywords
    cluster_rules = [
        ("健康 vs 体质 (Здоровье / HP 语境区分)", lambda x: "健康" in x["astra_reason"] or "体质" in x["astra_reason"] or "生命值" in x["astra_reason"]),
        ("破折号/省略号/标点与拖音节奏", lambda x: any(k in x["astra_reason"] for k in ["破折号", "拖音", "结巴", "省略号", "标点"])),
        ("专名/武器/NPC译名分歧（含跨表对照）", lambda x: any(k in x["astra_reason"] for k in ["锁定", "译名", "名称", "专名", "人名", "地名", "枪", "盔", "药"])),
        ("俄语黑话/双关/粗口/口音尺度", lambda x: any(k in x["astra_reason"] for k in ["黑话", "俚语", "双关", "粗口", "脏话", "口音", "讽刺", "幽默", "反讽", "谐音"])),
        ("视频字幕与烘焙 UI 文案 (qa_media_ui_01)", lambda x: x["shard_id"] == "qa_media_ui_01"),
    ]
    clusters = collections.defaultdict(list)
    assigned = set()
    # Check media_ui first
    for x in all_open:
        if x["shard_id"] == "qa_media_ui_01":
            clusters["视频字幕与烘焙 UI 文案 (qa_media_ui_01)"].append(x)
            assigned.add(x["id"])
    for name, fn in cluster_rules[:-1]:
        for x in all_open:
            if x["id"] not in assigned and fn(x):
                clusters[name].append(x)
                assigned.add(x["id"])
    for x in all_open:
        if x["id"] not in assigned:
            clusters["其他语感/语义细微取舍"].append(x)

    # Write full Markdown user decision document
    md = [
        "# 《地牢清洁工 2：猎捕黑方块》Neon vs Astra 对抗复核分歧与待决清单",
        "",
        f"> **复核总数**：**{summary['total']} 条**（全部 31 片 Neon 修订 + 仲裁项，均附完整未截断词典证据）  ",
        f"> **双方共识赞同（`agree`）**：**{len(agreed)} 条**（{len(agreed)*100/summary['total']:.1f}%）  ",
        f"> **Astra 反对（`disagree`）**：**{len(disagreed)} 条**（{len(disagreed)*100/summary['total']:.1f}%）  ",
        f"> **双方存疑 / 待定夺（`uncertain`）**：**{len(uncertain)} 条**（{len(uncertain)*100/summary['total']:.1f}%）",
        "",
        "## 一、分歧主题聚类统计",
        "",
        "| 主题分类 | 条数 | 说明 |",
        "|---|---:|---|",
    ]
    for cname, lst in sorted(clusters.items(), key=lambda kv: -len(kv[1])):
        d_c = sum(1 for x in lst if x["verdict"] == "disagree")
        u_c = sum(1 for x in lst if x["verdict"] == "uncertain")
        md.append(f"| {cname} | {len(lst)}（反对 {d_c} / 存疑 {u_c}） | 见下方对应章节逐条明细 |")

    md.extend(["", "## 二、高频文件分布（Top 15）", "", "| 文件 | 待决条数 |", "|---|---:|"])
    for fn, cnt in by_file.most_common(15):
        md.append(f"| `{fn}` | {cnt} |")

    # Detail sections by cluster
    md.append("")
    item_no = 0
    for cname, lst in sorted(clusters.items(), key=lambda kv: -len(kv[1])):
        md.append(f"---\n\n## 主题：{cname}（共 {len(lst)} 条）\n")
        for x in lst:
            item_no += 1
            tag = "反对(disagree)" if x["verdict"] == "disagree" else "存疑(uncertain)"
            md.extend([
                f"### #{item_no:03d} [{tag}] `{x['shard_id']}` · `{x['ctx']}`（`{x['id']}` · {x['kind']}）",
                f"- **俄文 RU**：`{x['ru']}`",
                f"- **修改前（Astra 基线）**：`{x['pre_neon_zh']}`",
                f"- **Neon 方案**：`{x['neon_zh']}`",
                f"  - *Neon 理由*：{x['neon_reason']}",
                f"- **Astra 方案**：`{x['astra_zh'] or '(建议保留修改前基线)'}`",
                f"  - *Astra 理由*：{x['astra_reason']}",
                "",
            ])

    out_md = RDIR / "user_decision_list.md"
    out_md.write_text("\n".join(md), encoding="utf-8")

    print(f"=== ASTRA RECHECK SUMMARY ===")
    print(f"Total: {summary['total']} | Agree: {len(agreed)} ({len(agreed)*100/summary['total']:.1f}%) | Disagree: {len(disagreed)} | Uncertain: {len(uncertain)}")
    print(f"By kind (open): {dict(by_kind)}")
    print("=== CLUSTERS ===")
    for cname, lst in sorted(clusters.items(), key=lambda kv: -len(kv[1])):
        d_c = sum(1 for x in lst if x["verdict"] == "disagree")
        u_c = sum(1 for x in lst if x["verdict"] == "uncertain")
        print(f"  {cname}: {len(lst)} (disagree={d_c}, uncertain={u_c})")
    print("=== TOP FILES (open) ===")
    for fn, cnt in by_file.most_common(12):
        print(f"  {fn:34s}: {cnt}")
    print(f"Full decision list written to: {out_md}")


if __name__ == "__main__":
    main()
