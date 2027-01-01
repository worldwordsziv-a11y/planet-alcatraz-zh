import asyncio
import json
import os
import re
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BATCH_DIR = os.path.join(ROOT, "l10n", "batches_prose")
REM_PATH = os.path.join(ROOT, "l10n", "remaining_dlg_batches.json")

RE_ANGLE = re.compile(r"<[A-Za-z0-9_]+>")
RE_ATVAR = re.compile(r"@[A-Za-z0-9_]+")
RE_PCT   = re.compile(r"%(?:\d+\$)?[-+#0 ]*(?:\d+|\*)?(?:\.(?:\d+|\*))?[hlL]?[diuoxXfFeEgGaAcspn%]")

SCHEMA = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "id": {"type": "string"},
            "zh": {"type": "string"},
        },
        "required": ["id", "zh"],
    },
}


def validate_entry(ru: str, zh: str):
    errs = []
    if not zh or not zh.strip():
        return ["empty"]
    if Counter(RE_ANGLE.findall(ru)) != Counter(RE_ANGLE.findall(zh)):
        errs.append(f"angle_tags: ru={RE_ANGLE.findall(ru)} zh={RE_ANGLE.findall(zh)}")
    if Counter(RE_ATVAR.findall(ru)) != Counter(RE_ATVAR.findall(zh)):
        errs.append(f"atvar: ru={RE_ATVAR.findall(ru)} zh={RE_ATVAR.findall(zh)}")
    ru_pcts = [m for m in RE_PCT.findall(ru) if m != "%%"]
    if ru_pcts:
        zh_pcts = [m for m in RE_PCT.findall(zh) if m != "%%"]
        if Counter(ru_pcts) != Counter(zh_pcts):
            errs.append(f"printf: ru={ru_pcts} zh={zh_pcts}")
    if ru.count("{") != zh.count("{") or ru.count("}") != zh.count("}"):
        errs.append(f"braces: ru=({ru.count('{')},{ru.count('}')}) zh=({zh.count('{')},{zh.count('}')})")
    if "｛" in zh or "｝" in zh or "＜" in zh or "＞" in zh:
        errs.append("fullwidth_control_bracket")
    if "[censored]" in zh.lower():
        errs.append("residual_censored")
    cyr = [c for c in zh if "\u0400" <= c <= "\u04ff"]
    if cyr:
        errs.append(f"cyrillic({len(cyr)})")
    if "\n" in zh or "\r" in zh:
        errs.append("raw_newline")
    return errs


def build_prompt(b, items, retry_note=""):
    term_block = "\n".join(f"  {k} -> {v}" for k, v in b["terms"].items())
    p = (
        f"Translate Planet Alcatraz RU dialogue batch {b['batch_id']} ({len(items)} lines).\n"
        "你是资深俄语游戏本地化译者，正在将俄罗斯经典硬核RPG《地牢清洁工》（Санитары подземелий / Planet Alcatraz，哥布林 Goblin 监制剧本）从俄语原版翻译为简体中文。\n\n"
        f"批次背景：{b['hint']}\n\n"
        "翻译准则：\n"
        "1. 完全忠实还原俄语原版的粗犷监狱黑话、黑色幽默、脏话吐槽与各族口音，不删改、不和谐；若原文含 1C 俄版打码占位（如 ###ел 或 [censored]），直接按原句语气还原为地道粗犷中文脏话，不要保留 ### 或 [censored]。\n"
        "2. 译文必须符合中文母语表达，理顺俄语倒装与长句，严格把握说话人（role=NPC 为该角色发言，role=PLAYER 为主角“野猪”的选项或回复，role=UNKNOWN 多为任务日志第一人称“我”记录）的人称转换与句法逻辑，拒绝翻译腔。\n"
        "3. 严格保留全部引擎控制标记：尖括号表情标签（如 <crying> <discontent> <attention> 等）逐字原样保留；@hero/@NorthTown/@SouthTown/@date 等变量原样保留；花括号 {...} 内动作/旁白译为中文但外层半角 { 和 } 必须成对保留；字面量 \\n 换行符保持原样（不可输出真实换行符）；中文引号一律使用全角“...”而不要用半角双引号。\n"
        "4. 不要调用任何文件或命令工具，直接翻译全部条目并通过 finish 工具返回 JSON 数组 [{\"id\":\"...\",\"zh\":\"...\"}]。\n\n"
        "本批次权威实体与专有名词表（严格统一）：\n"
        + term_block + "\n\n"
    )
    if retry_note:
        p += retry_note + "\n\n"
    p += "待翻译条目 JSON：\n" + json.dumps(items, ensure_ascii=False, indent=1)
    return p


async def translate_one_batch(b):
    bid = b["batch_id"]
    out_file = os.path.join(BATCH_DIR, f"{bid}.json")
    items = b["items"]
    ru_by_id = {it["id"]: it["ru"] for it in items}
    exp_ids = [it["id"] for it in items]

    if os.path.exists(out_file):
        with open(out_file, encoding="utf-8") as f:
            cached = json.load(f)
        if len(cached) == len(exp_ids):
            return (bid, True, len(cached), 0, "cached")

    try:
        arr = await agent(
            build_prompt(b, items),
            schema=SCHEMA,
            role=f"Translate {bid}",
            type_name="research",
            model="inherit",
        )
    except Exception as ex:
        return (bid, False, 0, len(exp_ids), f"agent_err: {ex}")

    res = {str(x["id"]): str(x["zh"]) for x in arr if isinstance(x, dict) and "id" in x and "zh" in x}
    errs = {}
    for iid in exp_ids:
        if iid not in res:
            errs[iid] = ["missing_id"]
        else:
            e = validate_entry(ru_by_id[iid], res[iid])
            if e:
                errs[iid] = e

    # Single targeted retry for only failed/missing entries
    if errs and len(errs) <= 30:
        retry_items = [it for it in items if it["id"] in errs]
        note = "请仅修正以下上次遗漏或控制标记/编码不匹配的条目，错误信息：" + json.dumps(errs, ensure_ascii=False)
        try:
            arr2 = await agent(
                build_prompt(b, retry_items, retry_note=note),
                schema=SCHEMA,
                role=f"Retry {bid}",
                type_name="research",
                model="inherit",
            )
            for x in arr2:
                if isinstance(x, dict) and "id" in x and "zh" in x:
                    res[str(x["id"])] = str(x["zh"])
        except Exception as ex:
            log(f"  retry failed for {bid}: {ex}")

        errs = {}
        for iid in exp_ids:
            if iid not in res:
                errs[iid] = ["missing_id"]
            else:
                e = validate_entry(ru_by_id[iid], res[iid])
                if e:
                    errs[iid] = e

    if not errs:
        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
        return (bid, True, len(res), 0, "ok")
    else:
        with open(os.path.join(BATCH_DIR, f"{bid}.partial.json"), "w", encoding="utf-8") as f:
            json.dump({"results": res, "errors": errs}, f, ensure_ascii=False, indent=1)
        return (bid, False, len(res), len(errs), f"errs={list(errs.items())[:2]}")


with open(REM_PATH, encoding="utf-8") as f:
    remaining = json.load(f)

# Filter out already completed on disk
todo = []
for b in remaining:
    p = os.path.join(BATCH_DIR, f"{b['batch_id']}.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            if len(json.load(f)) == len(b["items"]):
                continue
    todo.append(b)

log(f"Antigravity takeover: {len(todo)} dialogue batches ({sum(len(b['items']) for b in todo)} lines)")

WAVE_SIZE = 10
total_ok = 0
total_fail = 0
failed_list = []

for w_idx in range(0, len(todo), WAVE_SIZE):
    wave = todo[w_idx : w_idx + WAVE_SIZE]
    phase(f"Wave {w_idx//WAVE_SIZE + 1} ({wave[0]['batch_id']}..{wave[-1]['batch_id']})")
    wave_res = await parallel(wave, translate_one_batch)
    for bid, ok, n_ok, n_err, msg in wave_res:
        if ok:
            total_ok += 1
        else:
            total_fail += 1
            failed_list.append((bid, n_err, msg))
        log(f"  {bid}: ok={ok} ({n_ok} items, {n_err} err) {msg}")

print(f"TAKEOVER COMPLETE: ok={total_ok}/{len(todo)}, fail={total_fail}")
if failed_list:
    print("FAILED BATCHES:", failed_list)
