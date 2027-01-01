#!/usr/bin/env python3
"""
Inspect all cutscenes & combat reflectors (cut_u* entries), deduplicate identical (ru, zh) pairs
while preserving EVERY cut_u* ID, speaker/file context, and separating already-audited files.
Build clean balanced TSV/JSON shard files + Codex gpt-6.3-astra (high) prompts for Round 6!
"""
import glob
import json
import os
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "work", "r6_codex")
os.makedirs(OUT_DIR, exist_ok=True)

cuts = json.load(open(os.path.join(ROOT, "l10n", "extracted", "cutscenes.json"), encoding="utf-8"))
cut_dedup = json.load(open(os.path.join(ROOT, "l10n", "extracted", "cutscene_dedup_map.json"), encoding="utf-8"))

pz = {}
for p in sorted(glob.glob(os.path.join(ROOT, "l10n", "batches_prose", "*.json"))):
    if not p.endswith(".partial.json"):
        pz.update(json.load(open(p, encoding="utf-8")))
ov = json.load(open(os.path.join(ROOT, "l10n", "manual_overrides.json"), encoding="utf-8"))
pz.update(ov["prose"])

# Collect per cut_u* metadata (ru, zh, files, chars)
cut_meta = {}
for c in cuts:
    fn = c["file"]
    for e in c["entries"]:
        cid = cut_dedup.get(e["id"])
        if not cid:
            continue
        if cid not in cut_meta:
            cut_meta[cid] = {
                "cid": cid,
                "ru": e["ru"],
                "zh": pz.get(cid, ""),
                "files": [],
                "speakers": [],
            }
        if fn not in cut_meta[cid]["files"]:
            cut_meta[cid]["files"].append(fn)
        sp = e.get("char") or e.get("speaker") or ""
        if sp and sp not in cut_meta[cid]["speakers"]:
            cut_meta[cid]["speakers"].append(sp)

# Group by (ru, zh) so repeated identical combat barks across 200 reflectors are reviewed ONCE and fixed EVERYWHERE!
groups = defaultdict(list)
for cid, m in sorted(cut_meta.items()):
    groups[(m["ru"], m["zh"])].append(m)

# Build structured unique group records
uniq_records = []
for idx, ((ru, zh), items) in enumerate(sorted(groups.items(), key=lambda kv: (kv[1][0]["files"][0], kv[1][0]["cid"])), start=1):
    cids = [it["cid"] for it in items]
    files = sorted({fn for it in items for fn in it["files"]})
    speakers = sorted({sp for it in items for sp in it["speakers"] if sp})
    is_story = any("reflector" not in fn.lower() for fn in files)
    uniq_records.append({
        "gid": f"G{idx:04d}",
        "cids": cids,
        "count": len(cids),
        "is_story": is_story,
        "sample_files": files[:3],
        "speakers": speakers[:3],
        "ru": ru,
        "zh": zh,
    })

story_recs = [r for r in uniq_records if r["is_story"]]
refl_recs = [r for r in uniq_records if not r["is_story"]]

print(f"Total cutscene/reflector files : {len(cuts)}")
print(f"Total cut_u* entries           : {len(cut_meta)}")
print(f"Truly unique (ru, zh) pairs    : {len(uniq_records)}")
print(f"  Story / non-reflector unique : {len(story_recs)} (covering {sum(r['count'] for r in story_recs)} cut_u* IDs)")
print(f"  Combat reflector unique      : {len(refl_recs)} (covering {sum(r['count'] for r in refl_recs)} cut_u* IDs)")

# Partition cleanly into balanced shards (~650-800 unique lines each!)
# Put all story cutscenes first (sorted by filename so multi-line story scenes stay TOGETHER in the same shard!),
# then reflector unique barks sorted by filename!
ordered = sorted(story_recs, key=lambda r: (r["sample_files"][0], r["cids"][0])) + \
          sorted(refl_recs, key=lambda r: (r["sample_files"][0], r["cids"][0]))

NUM_SHARDS = max(3, min(6, round(len(ordered) / 680)))
chunk_sz = (len(ordered) + NUM_SHARDS - 1) // NUM_SHARDS
shards = [ordered[i * chunk_sz : (i + 1) * chunk_sz] for i in range(NUM_SHARDS)]

json.dump({r["gid"]: r for r in ordered}, open(os.path.join(OUT_DIR, "gid_map.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

TEMPLATE = """你正在对《地牢清洁工》（Санитары подземелий / Planet Alcatraz，基于 Steam 俄语原版）最新封板版简体中文汉化补丁执行 **第六轮（全过场与战斗反射器 100% 补全）深度精校（分片 {idx}/{total}，共 {nuniq} 条去重独立台词，覆盖 {ncids} 条 `cut_u*` 节点）**。

## 严格约束
1. **严格只读、只看翻译文本**：禁止修改任何文件，不要检查图片。
2. **数据文件**：本分片全部待审俄中对照台词已提取至只读文件：
   `work\\r6_codex\\shard_{idx}.jsonl`
   每行是一个 JSON 对象，含字段：`gid`（本分片唯一编号如 `G0001`）、`cids`（关联的 `cut_u*` 节点列表）、`sample_files`（来源过场/反射器文件名）、`speakers`（说话人）、`ru`（俄语原文）、`zh`（当前最新译文）。
   **请务必完整逐条读完 `shard_{idx}.jsonl` 中的全部 {nuniq} 条记录，绝不抽样跳过！**
3. **定位格式**：每条发现的问题**必须**以 `gid` + 首个 `cid` + 来源文件名标注（如 `G0123 / cut_u0456 (file.csv)`），并附 `RU` 原文、`ZH` 现译与具体修改建议。
4. **核心术语基准表**（查跨表漂移时只读对照）：`work\\built_files\\items.csv`、`humans.csv`、`buildings.csv`、`quests.csv`、`locations.csv`、`objects.csv`、`static.csv`、`text.csv`。

## 已锁定的既定规范（请勿重复挑刺，仅当违反以下规范时才报）
- `Империя` = 帝国；`Рейх` = 第四帝国（绝不译“莱希”或裸“帝国”）。
- 雅利安德语有限白名单：`齐格海尔`、`阿赫通`、`施内尔`、`卡梅拉德` 允许保留；其余生僻音译（如 `迈因/比特/弗劳/希尔费/伊希/丹克顺/古滕塔格/阿勒斯/卡普特/那杜尔利希/艾内·克莱内/沙伊塞/阿布格马赫特/施拉芬/救护瓦根` 等）**必须判错**；特别核查 `Абгимахт!` 必须译为“搞定！”，绝不能译成“完蛋了！”。
- 已定双关与实体名：`“歇菜”伏特加`、`“幸运屁眼”赌场`、`“彻底完犊子”装甲服`、`“中心”妓院`、`“婊子专列”`、`“69”俱乐部`、`“金蟒”珠宝店`、`狂吐菇/花斑狂吐菇`、`酸溜菇`、`淤青菇`、`液态变速箱`、`再生器`、`神偷大师`、`杜什曼匪徒`、`小莱格巴`、`安娅`、`千斤顶瓦尔卡`、`毛茛`、`赫舍尔`、`丹道大师`、`“耗子”冲锋枪`、`“活剥皮”自动步枪`、`“傻逼”手枪`、`“狂风”冲锋枪`、`“魔鬼筒”火箭筒`、`偏心大锤`、`急救包`、`蒙特-K`、`猪牛`、`烟草卷烟`、`野生迷魂草叶`、`魅力`、`哑火`（`осечка`）vs `卡壳`（`заклинило`）、`刘柳`、`“陀螺”弗兰基`、`贾姆谢特`、`着陆舱`、`保险柜`。
- 脏话与哥布林粗俗黑话完整保留，不柔化、不和谐。
- 华人 NPC 统一“词汇正常、语法生硬、断句古怪”，禁止“俺/系/嗦/大大/滴”；雅利安 NPC 禁止自称“俺”或“滴/好伐”腔。
- 注意战斗反射器里俄文原稿偶尔附带 `# 注释`（如 `# Фраза...`）或内部开发占位文本，若存在请标出。

### 修辞保留与标点转换规则
1. **区分“翻译腔病句”与“刻意修辞”**：遇到原文非常规语序（如把全名劈开插脏话、故意打断抖包袱、反讽插入语、叠词/结巴节奏）时，先判断是否为原作刻意营造的喜剧/讽刺效果。若是刻意修辞，**禁止为了“中文通顺”将其展平为普通陈述句**。
2. **用中文标点承接外语插入语，不机械照搬逗号**：俄语/英语常用成对逗号隔开强插入语，转译中文时容易显得断句破碎；应改用**双破折号（`——……——`）**等中文标点还原插入停顿感，做到“既保留修辞结构，又符合中文阅读节奏”。
3. **正反例参考**：
   - 原文：`Слышь, Гюнтер, твою маму семь раз, Кляйн, ты чё мне тут впариваешь, а?`
   - 错（照搬逗号，翻译腔）：`我说，君特，操你妈七遍，克莱因，你他妈搁这儿忽悠谁呢？`
   - 错（强行拉直，丢掉劈开全名的笑点）：`君特·克莱因，老子操你妈七遍！你他妈搁这儿忽悠谁呢？`
   - 对（保留修辞+中文破折号）：`我说，君特——操你妈七遍——克莱因，你他妈搁这儿忽悠谁呢？`

## 重点排查目标
1. **P0（如有）**：严重误译、语义反转、整句漏译（含脏话漏译）、任务目标/数量/金额错漏、人称/性别错位、变量展开重字、原稿开发注释泄露。
2. **P1（核心重点）**：跨表术语/人名/武器/地标漂移、漏网的不可读德语/外语音译、明显错别字/多字/少字。
3. **P2（重点润色）**：明显翻译腔病句、俄语成语/俚语生硬直译、错误量词/叠字、口音串味，以及被展平或照搬逗号的刻意修辞（用双破折号等标点还原）。

## 输出格式
1. **核验统计**（确认实际精读的 `gid` 条数与覆盖的 `cut_u*` 节点数）。
2. **P0 清单**（若无写“无”）。
3. **P1 清单**（按问题归类，附精确 `gid / cid (file)`、`RU`、`ZH`、修改建议）。
4. **P2 清单**（附精确 `gid / cid (file)`、`RU`、`ZH`、地道中文改写）。
5. **本分片客观质量评分（满分 10 分）与简明总结**。
"""

for i, sh in enumerate(shards, start=1):
    jsonl_p = os.path.join(OUT_DIR, f"shard_{i}.jsonl")
    with open(jsonl_p, "w", encoding="utf-8") as f:
        for rec in sh:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    ncids = sum(r["count"] for r in sh)
    prompt_p = os.path.join(OUT_DIR, f"prompt_{i}.txt")
    with open(prompt_p, "w", encoding="utf-8") as f:
        f.write(TEMPLATE.format(idx=i, total=NUM_SHARDS, nuniq=len(sh), ncids=ncids))
    print(f"Shard {i}/{NUM_SHARDS}: {len(sh):>4} unique pairs (covering {ncids:>4} cut_u* IDs) -> {jsonl_p}")
