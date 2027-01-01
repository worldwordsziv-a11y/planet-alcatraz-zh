#!/usr/bin/env python3
"""
Identify ALL remaining independent (non-clone) dialogue CSVs not deeply read in Rounds 2/3/4
(skipping dev test_emotion.csv), partition them into 4 balanced shards (~850 lines each),
and generate the 4 Codex gpt-6.3-astra (high) Round 5 prompts with the user's rhetoric rules.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILT = os.path.join(ROOT, "work", "built_files")
OUT_DIR = os.path.join(ROOT, "work", "r5_codex")
os.makedirs(OUT_DIR, exist_ok=True)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import pa_csv

dlgs = json.load(open(os.path.join(ROOT, "l10n", "extracted", "dialogues.json"), encoding="utf-8"))
clones = set(json.load(open(os.path.join(ROOT, "l10n", "extracted", "dialogue_clones.json"), encoding="utf-8")).keys())
r4 = json.load(open(os.path.join(ROOT, "work", "r4_codex", "shards.json"), encoding="utf-8"))

ALREADY_AUDITED = {
    # Round 2 deep-read dialogue files
    "guver.csv", "wolf.csv", "fofan.csv", "rusk.csv", "smoked.csv", "billybob.csv", "kurt.csv",
    "tcatckes.csv", "fur.csv", "hans.csv", "clausschultz.csv", "ottoguttenberg.csv", "fondenitc.csv",
    "aryancent_q_white_officer_outohr.csv", "aryancent_q_white_koznachey.csv", "albertgunner.csv",
    "aryancent_q_white_sekretar.csv", "blackskin.csv", "akibombo.csv", "fatherwindigo.csv",
    "legbajunior.csv", "blvill_q_black_spor2.csv", "jimbob.csv", "chinsi.csv", "chansingo.csv",
    "lucyliu.csv", "gibbous.csv", "norcity_q_yellow_killmaster.csv", "norcity_q_yellow_stealmaster.csv",
    "nor_a_croupier01.csv",
    # Round 3 audited dialogue files
    "sullen.csv", "demon.csv", "marta.csv", "mirza.csv", "rafi12_margaritka.csv", "rodent.csv",
    "lace.csv", "academic.csv", "herpes.csv", "sardanapal.csv", "toljan.csv", "yoke.csv",
    "ulrichbek.csv", "aryancent_q_white_officer_zagovor.csv", "test.csv", "aryan_a_walker03.csv",
    "yoganvayce.csv", "spicecake.csv",
    # Skip dev emotion test table per user instruction
    "test_emotion.csv",
}
for k in ("shard_a", "shard_b", "shard_c"):
    for fn, _ in r4[k]:
        ALREADY_AUDITED.add(fn)

remaining = []
for d in dlgs:
    fn = d["file"]
    if fn in clones or fn in ALREADY_AUDITED:
        continue
    p = os.path.join(BUILT, fn)
    if not os.path.exists(p):
        continue
    raw = open(p, "rb").read().decode("utf-8-sig")
    rows = pa_csv.parse_pa_csv_text(raw, ",")
    n = max(0, len(rows) - 1)
    if n == 0:
        continue
    remaining.append((fn, n))

# Sort largest-first for greedy LPT (Longest Processing Time) 4-way load balancing, then sort alphabetically inside each shard
remaining.sort(key=lambda x: (-x[1], x[0]))
NUM_SHARDS = 4
buckets = [[] for _ in range(NUM_SHARDS)]
totals = [0] * NUM_SHARDS
for fn, n in remaining:
    idx = min(range(NUM_SHARDS), key=lambda i: totals[i])
    buckets[idx].append((fn, n))
    totals[idx] += n

for i in range(NUM_SHARDS):
    buckets[i].sort(key=lambda x: (-x[1], x[0]))

manifest = {
    f"shard_{i+1}": buckets[i] for i in range(NUM_SHARDS)
}
manifest["totals"] = totals
manifest["grand_total_files"] = sum(len(b) for b in buckets)
manifest["grand_total_lines"] = sum(totals)
json.dump(manifest, open(os.path.join(OUT_DIR, "shards.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

TEMPLATE = """你正在对《地牢清洁工》（Санитары подземелий / Planet Alcatraz，基于 Steam 俄语原版）最新封板版简体中文汉化补丁执行 **第五轮（剩余独立对话 100% 补全）深度精校（分片 {idx}/4，共 {nfiles} 份全新未深审对话文件 / {nlines} 物理行）**。

## 严格约束
1. **严格只读、只看翻译文本**：禁止修改任何文件，不要检查图片。
2. **定位格式**：统一使用 `文件名:物理行号(1-based，含表头):列号(1-based)`，每条问题必须附 `RU` 原文、`ZH` 现译与具体修改建议。
3. **文件路径**：
   - 俄语原版：`orig_ru\\files\\`（CP1251 编码；可用 `tools\\pa_csv.py` 的 `parse_pa_csv_text` 解析）
   - 最新译文：`work\\built_files\\`（UTF-8）
   - 核心术语基准表（对照跨表漂移时可查）：`work\\built_files\\items.csv`、`humans.csv`、`buildings.csv`、`quests.csv`、`locations.csv`、`objects.csv`、`static.csv`、`text.csv`

## 已锁定的既定规范（请勿重复挑刺，仅当违反以下规范时才报）
- `Империя` = 帝国；`Рейх` = 第四帝国（绝不译“莱希”或裸“帝国”）。
- 雅利安德语有限白名单：`齐格海尔`、`阿赫通`、`施内尔`、`卡梅拉德`（以及 `sekretar.csv` 的 `奥夫特拉格` 桥段）允许保留；其余生僻音译（如 `迈因/比特/弗劳/希尔费/伊希/丹克顺/古滕塔格/阿勒斯/卡普特/那杜尔利希/艾内·克莱内` 等）**必须判错**。
- 已定双关与实体名：`“歇菜”伏特加`、`“幸运屁眼”赌场`、`“彻底完犊子”装甲服`、`“中心”妓院`、`“婊子专列”`、`“69”俱乐部`、`“金蟒”珠宝店`、`狂吐菇/花斑狂吐菇`、`酸溜菇`、`淤青菇`、`液态变速箱`、`再生器`、`神偷大师`、`杜什曼匪徒`、`小莱格巴`、`安娅`、`千斤顶瓦尔卡`、`毛茛`、`赫舍尔`、`丹道大师`、`“耗子”冲锋枪`、`“活剥皮”自动步枪`、`“傻逼”手枪`、`偏心大锤`、`急救包`、`蒙特-K`。
- 脏话与哥布林粗俗黑话完整保留，不柔化、不和谐。
- 华人 NPC 统一采用“词汇正常、语法生硬、断句古怪”，禁止“俺”腔、粤普“系/嗦”、天津腔、上海话或抗日神剧“滴/大大的”腔；雅利安 NPC 禁止自称“俺”或“滴”腔。
- `_Sheet` 节点为非显示 `.erd` 开发备注，如发现只需简述跳过，勿作为高危 P0 阻塞项。

### 修辞保留与标点转换规则
1. **区分“翻译腔病句”与“刻意修辞”**：遇到原文非常规语序（如把全名劈开插脏话、故意打断抖包袱、反讽插入语、叠词/结巴节奏）时，先判断是否为原作刻意营造的喜剧/讽刺效果。若是刻意修辞，**禁止为了“中文通顺”将其展平为普通陈述句**。
2. **用中文标点承接外语插入语，不机械照搬逗号**：俄语/英语常用成对逗号隔开强插入语，转译中文时容易显得断句破碎；应改用**双破折号（`——……——`）**等中文标点还原插入停顿感，做到“既保留修辞结构，又符合中文阅读节奏”。
3. **正反例参考**：
   - 原文：`Слышь, Гюнтер, твою маму семь раз, Кляйн, ты чё мне тут впариваешь, а?`
   - 错（照搬逗号，翻译腔）：`我说，君特，操你妈七遍，克莱因，你他妈搁这儿忽悠谁呢？`
   - 错（强行拉直，丢掉劈开全名的笑点）：`君特·克莱因，老子操你妈七遍！你他妈搁这儿忽悠谁呢？`
   - 对（保留修辞+中文破折号）：`我说，君特——操你妈七遍——克莱因，你他妈搁这儿忽悠谁呢？`

## 本分片必须逐行精读的文件清单（共 {nfiles} 份，{nlines} 行，请全部读完不要抽样跳过）
{file_list}

## 重点排查目标
1. **P0（如有）**：严重误译、语义反转、整句漏译（含脏话漏译）、金额/数量/任务条件错漏、人称/性别错位、变量展开重字（如 `@northtown城`）。
2. **P1（核心重点）**：跨表漂移（人物绰号、地标/建筑/商铺、武器/护甲/物品/任务道具、官职/帮派名与基准表不一致）、漏网的不可读德语/外语音译、明显错别字/多字/少字。
3. **P2（重点润色）**：明显翻译腔病句、俄语成语/俚语生硬直译、错误量词/叠字、口音串味（华人“俺/系/嗦/大大”、雅利安“滴/俺/好伐”），同时**严格遵守上述修辞保留规则，遇到被展平或照搬逗号的刻意修辞请指出并用双破折号等标点还原**。

## 输出格式
1. **核验统计**（确认实际精读的文件数与物理行数）。
2. **P0 清单**（若无写“无”）。
3. **P1 清单**（按问题归类，附精确 `file:line:col`、`RU`、`ZH`、修改建议）。
4. **P2 清单**（附精确 `file:line:col`、`RU`、`ZH`、地道中文改写）。
5. **本分片客观质量评分（满分 10 分）与简明总结**。
"""

for i, flist in enumerate(buckets):
    nlines = totals[i]
    lines_str = "\n".join(f"- `{fn}` ({n} 行)" for fn, n in flist)
    txt = TEMPLATE.format(idx=i+1, nfiles=len(flist), nlines=nlines, file_list=lines_str)
    out_p = os.path.join(OUT_DIR, f"prompt_{i+1}.txt")
    with open(out_p, "w", encoding="utf-8") as f:
        f.write(txt)
    print(f"Shard {i+1}: {len(flist):>2} files, {nlines:>4} lines -> {out_p}")

print(f"GRAND TOTAL REMAINING DIALOGUES: {manifest['grand_total_files']} files, {manifest['grand_total_lines']} lines")
