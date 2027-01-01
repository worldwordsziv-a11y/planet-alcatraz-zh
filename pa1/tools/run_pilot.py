#!/usr/bin/env python3
"""
Pilot Batch 1: test Codex gpt-6.3-astra (low) on authentic Goblin Russian dialogues
(abubakar.csv + first 45 lines of blackskin.csv + pimple.csv sample) and save the exact
assembled prompt + side-by-side RU/ZH output for direct editorial review by Antigravity.
"""
import os
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import codex_worker

with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'l10n', 'glossary_anchors.json'), encoding="utf-8") as f:
    GLOSS = json.load(f)

with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'l10n', 'extracted', 'dialogues.json'), encoding="utf-8") as f:
    DLGS = {d["file"]: d for d in json.load(f)}

# Build pilot items: abubakar (16 lines) + pimple first 25 lines + blackskin first 25 lines
pilot_items = []
for fn, limit in [("abubakar.csv", 50), ("pimple.csv", 25), ("blackskin.csv", 25)]:
    d = DLGS[fn]
    for e in d["entries"][:limit]:
        pilot_items.append({
            "id": e["id"],
            "file": fn,
            "npc": f"{d['npc_name_ru']} ({d['npc_sex'] or '?'})",
            "role": e["role"],
            "ru": e["ru"],
        })

# Assemble concise, calm prompt
term_lines = []
for cat in ("title", "world_and_factions", "locations", "main_characters"):
    for k, v in GLOSS[cat].items():
        term_lines.append(f"  {k} -> {v}")

prompt = (
    "你是资深俄语游戏本地化译者，正在将俄罗斯经典硬核RPG《地牢清洁工》（Санитары подземелий / Planet Alcatraz，哥布林 Goblin 监制剧本）从俄语原版翻译为简体中文。\n\n"
    "翻译要求：\n"
    "1. 完全忠实还原俄语原版的粗犷监狱黑话、黑色幽默、辛辣吐槽与角色口音特色（如高加索/中亚商贩口音、粗鄙脏话），不删改、不和谐；原版中若出现 1C 打码占位（如 ###ел 或 [censored]），请按俄语原句语气直接还原为自然粗犷的中文脏话，不要保留 ### 或 [censored]。\n"
    "2. 译文必须符合中文母语习惯，流畅自然，根据对话角色（role=NPC 为该 NPC 发言，role=PLAYER 为主角“野猪”的选项或回复）注意第一/第二/第三人称转换与中文句法逻辑，拒绝俄式倒装翻译腔。\n"
    "3. 严格保留所有引擎标记：尖括号表情标签（如 <crying> <discontent> <rage2>）逐字原样保留；@hero @NorthTown @SouthTown @date 等变量原样保留；花括号 {...} 内的动作/旁白需要翻译，但外层半角 { 和 } 必须成对保留；字面量 \\n 换行符保持原样；中文引号请使用全角“...”而不要用半角双引号。\n\n"
    "权威专有名词表（请严格统一）：\n"
    + "\n".join(term_lines[:55]) + "\n\n"
    "请翻译以下 JSON 数组中的每一条 ru 文本，仅输出一个合法的 JSON 数组，格式为 [{\"id\": \"...\", \"zh\": \"...\"}]，不要输出任何额外说明或 Markdown 以外的内容：\n"
    + json.dumps(pilot_items, ensure_ascii=False, indent=1)
)

exp_ids = [it["id"] for it in pilot_items]
ru_map  = {it["id"]: it["ru"] for it in pilot_items}

ok, res, errs, meta = codex_worker.run_codex_batch("pilot_batch_1", prompt, exp_ids, ru_map, save_prompt=True)
print(f"PILOT OK={ok}, count={len(res)}/{len(exp_ids)}, errs={len(errs)}, elapsed={meta['elapsed']:.1f}s")
if errs:
    print("ERRORS:", json.dumps(errs, ensure_ascii=False, indent=2))

# Save side-by-side review file
review = []
for it in pilot_items:
    review.append({
        "id": it["id"],
        "npc": it["npc"],
        "role": it["role"],
        "ru": it["ru"],
        "zh": res.get(it["id"], "<MISSING>"),
        "errs": errs.get(it["id"], []),
    })
with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'work', 'pilot_review.json'), "w", encoding="utf-8") as f:
    json.dump(review, f, ensure_ascii=False, indent=2)
print("Saved pilot_review.json!")
