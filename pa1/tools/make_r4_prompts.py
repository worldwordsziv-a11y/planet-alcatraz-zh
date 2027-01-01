#!/usr/bin/env python3
"""Generate 3 shard prompts for parallel Codex gpt-6.3-astra (high) Round 4 P1/P2 sweep."""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(ROOT, "work", "r4_codex")
shards = json.load(open(os.path.join(DIR, "shards.json"), encoding="utf-8"))

TEMPLATE = """你正在对《地牢清洁工》（Санитары подземелий / Planet Alcatraz，基于 Steam 俄语原版）最新封板版简体中文汉化补丁执行 **第四轮大规模 P1/P2 深度扫雷（{shard_label}，共 {nfiles} 份全新未深审文件 / {nlines} 物理行）**。

## 严格约束
1. **严格只读、只看翻译文本**：禁止修改任何文件，不要检查图片。
2. **定位格式**：统一使用 `文件名:物理行号(1-based，含表头):列号(1-based)`，每条问题必须附 `RU` 原文、`ZH` 现译与具体修改建议。
3. **文件路径**：
   - 俄语原版：`orig_ru\\files\\`（CP1251 编码；可用 `tools\\pa_csv.py` 的 `parse_pa_csv_text` 解析）
   - 最新译文：`work\\built_files\\`（UTF-8）
   - 核心术语基准表（对照跨表漂移时可查）：`work\\built_files\\items.csv`、`humans.csv`、`buildings.csv`、`quests.csv`、`locations.csv`、`objects.csv`、`static.csv`、`text.csv`

## 已锁定的既定规范（请勿重复挑刺，仅当违反以下规范时才报）
- `Империя` = 帝国；`Рейх` = 第四帝国（绝不译“莱希”或裸“帝国”）。
- 雅利安德语有限白名单：`齐格海尔`、`阿赫通`、`施内尔`、`卡梅拉德`（以及 `sekretar.csv` 的 `奥夫特拉格` 桥段）允许保留；其余生僻音译（如 `迈因/比特/弗劳/希尔费/伊希/丹克顺/古滕塔格/阿勒斯/卡普特` 等）**必须判错**。
- 已定双关名：`“歇菜”伏特加`、`“幸运屁眼”赌场`、`“彻底完犊子”装甲服`、`“中心”妓院`、`“婊子专列”`、`狂吐菇/花斑狂吐菇`、`酸溜菇`、`淤青菇`、`液态变速箱`、`再生器`、`神偷大师`、`杜什曼匪徒`。
- 脏话与哥布林粗俗黑话完整保留，不柔化、不和谐。

## 本分片必须逐行精读的文件清单（共 {nfiles} 份，{nlines} 行，请全部读完不要抽样跳过）
{file_list}

## 重点排查目标（聚焦与第三轮同类的 P0/P1/P2 问题）
1. **P0（如有）**：严重误译、语义反转、金额/数量/任务条件错漏、人称/性别错位、漏译或开发注释泄露。
2. **P1（核心重点）**：跨表漂移（对话中的人物绰号、地标/建筑/酒吧/妓院/商铺、武器/护甲/物品/任务道具、官职/帮派名与 `humans.csv`/`buildings.csv`/`items.csv`/`quests.csv` 不一致）、漏网的不可读德语/外语音译、明显的错别字/多字/少字。
3. **P2（重点润色）**：明显翻译腔、俄语成语/俚语生硬直译、错误量词/病句/叠字、口音突然串味（如华人突然变东北/天津/抗日神剧腔、雅利安人自称“俺”）。

## 输出格式
1. **核验统计**（确认实际精读的文件数与物理行数）。
2. **P0 清单**（若无写“无”）。
3. **P1 清单**（按问题归类，附精确 `file:line:col`、`RU`、`ZH`、修改建议）。
4. **P2 清单**（附精确 `file:line:col`、`RU`、`ZH`、地道中文改写）。
5. **本分片客观质量评分（满分 10 分）与简明总结**。
"""

for key, label in [("shard_a", "分片 A：工业区/监狱/北城支线"), ("shard_b", "分片 B：雅利安/黑人/巫毒/改装与训练支线"), ("shard_c", "分片 C：华人/北港/主线过场与随机喊话")]:
    flist = shards[key]
    nlines = sum(n for _, n in flist)
    lines_str = "\n".join(f"- `{fn}` ({n} 行)" for fn, n in flist)
    txt = TEMPLATE.format(shard_label=label, nfiles=len(flist), nlines=nlines, file_list=lines_str)
    out_p = os.path.join(DIR, f"prompt_{key[-1]}.txt")
    with open(out_p, "w", encoding="utf-8") as f:
        f.write(txt)
    print(f"Wrote {out_p} ({len(flist)} files, {nlines} lines)")
