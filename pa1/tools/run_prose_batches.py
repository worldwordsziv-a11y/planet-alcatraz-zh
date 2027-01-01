#!/usr/bin/env python3
"""
Stage B: Collaborative full-game prose translation (Dialogues, Cutscenes, Barks)
using canonical_entities.json (single source of truth) + .erd speaker/role context
+ 6 parallel Codex gpt-6.3-astra (low) workers with full checkpointing & validation.
"""
import concurrent.futures
import json
import os
import re
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import codex_worker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BATCH_DIR = os.path.join(ROOT, "l10n", "batches_prose")
os.makedirs(BATCH_DIR, exist_ok=True)

RE_INTERNAL_DIALOG = re.compile(r"^dialog\s+[A-Za-z0-9_]+$", re.IGNORECASE)

STOP_EVENT = threading.Event()


def load_entities():
    with open(os.path.join(ROOT, "l10n", "canonical_entities.json"), encoding="utf-8") as f:
        ents = json.load(f)
    with open(os.path.join(ROOT, "l10n", "glossary_anchors.json"), encoding="utf-8") as f:
        gloss = json.load(f)
    core_anchors = {}
    for cat in ("title", "world_and_factions", "locations", "main_characters"):
        core_anchors.update(gloss[cat])
    # Precompute Russian match stems (strip last 1-2 inflection chars for >=5 char words)
    stem_list = []
    for ru, zh in ents.items():
        r = ru.strip()
        if len(r) < 3:
            continue
        low = r.lower()
        stem = low[:-2] if len(low) >= 6 else (low[:-1] if len(low) >= 4 else low)
        stem_list.append((stem, r, zh))
    return core_anchors, stem_list


def match_relevant_terms(texts: list, core_anchors: dict, stem_list: list, limit: int = 80):
    blob = "\n".join(texts).lower()
    matched = {}
    # Always include core main world/squad anchors that appear or top 20 essential ones
    essential = [
        "Санитары подземелий", "Матросская Тишина", "Матросска", "РДГ «Упырь»",
        "Кабан", "Угрюмый", "Демон", "Крюгер", "Хартман", "Черныш", "Гувер",
        "Промзона", "Северный", "Кройцвайзбург", "Цзиньту", "Момбаса", "Пампасово",
        "арийцы", "полицаи", "унган"
    ]
    for k in essential:
        if k in core_anchors:
            matched[k] = core_anchors[k]
    for stem, ru, zh in stem_list:
        if stem in blob and ru not in matched:
            matched[ru] = zh
            if len(matched) >= limit:
                break
    return matched


def build_all_prose_batches():
    with open(os.path.join(ROOT, "l10n", "extracted", "dialogues.json"), encoding="utf-8") as f:
        dlgs = json.load(f)
    with open(os.path.join(ROOT, "l10n", "extracted", "cutscenes.json"), encoding="utf-8") as f:
        cuts = json.load(f)
    with open(os.path.join(ROOT, "l10n", "extracted", "barks.json"), encoding="utf-8") as f:
        barks = json.load(f)

    batches = []

    # --- 1. Dialogues: deduplicate identical clone files (e.g. walker03..18) and chunk cleanly ---
    seen_file_sig = {}
    clone_map = {}  # clone_file -> canonical_file
    unique_dlgs = []
    for d in dlgs:
        # Filter out internal "dialog N" terminator rows
        real_entries = [e for e in d["entries"] if not RE_INTERNAL_DIALOG.match(e["ru"].strip())]
        if not real_entries:
            continue
        sig = tuple((e["strid"], e["ru"]) for e in real_entries)
        if sig in seen_file_sig:
            clone_map[d["file"]] = seen_file_sig[sig]
        else:
            seen_file_sig[sig] = d["file"]
            d_copy = dict(d)
            d_copy["entries"] = real_entries
            unique_dlgs.append(d_copy)

    with open(os.path.join(ROOT, "l10n", "extracted", "dialogue_clones.json"), "w", encoding="utf-8") as f:
        json.dump(clone_map, f, ensure_ascii=False, indent=1)

    # Sort unique dialogues by file name (groups same district/questlines together!)
    unique_dlgs.sort(key=lambda x: x["file"].lower())

    CHUNK_MAX = 85
    cur_payload = []
    cur_npcs = []
    dlg_batch_idx = 0

    def flush_dlg():
        nonlocal cur_payload, cur_npcs, dlg_batch_idx
        if not cur_payload:
            return
        bid = f"dlg_{dlg_batch_idx:03d}"
        hint = (
            f"这是游戏 NPC 对话批次（涉及角色：{', '.join(cur_npcs[:6])}）。"
            "注意 role=NPC 为该角色发言，role=PLAYER 为主角“野猪”的对话选项或回复，role=UNKNOWN 多为任务日志/系统记录（通常以主角“我”第一人称叙述）。"
            "{выход} 统一译为 {离开}。"
        )
        batches.append((bid, "dialogue", hint, cur_payload))
        dlg_batch_idx += 1
        cur_payload = []
        cur_npcs = []

    for d in unique_dlgs:
        ents = d["entries"]
        npc_label = f"{d['npc_name_ru'] or d['npc_id']}({d['npc_sex'] or '?'})"
        if len(ents) > CHUNK_MAX:
            flush_dlg()
            for i in range(0, len(ents), CHUNK_MAX):
                sub = ents[i : i + CHUNK_MAX]
                payload = [{
                    "id": e["id"],
                    "npc": npc_label,
                    "role": e["role"],
                    "ru": e["ru"],
                } for e in sub]
                bid = f"dlg_{dlg_batch_idx:03d}"
                hint = (
                    f"这是大型核心 NPC 对话（{npc_label}，文件 {d['file']} 第 {i//CHUNK_MAX+1} 部分）。"
                    "注意 role=NPC 为该 NPC 发言，role=PLAYER 为主角“野猪”的选项或回复，role=UNKNOWN 多为任务日志记录。"
                    "{выход} 统一译为 {离开}。"
                )
                batches.append((bid, "dialogue", hint, payload))
                dlg_batch_idx += 1
        else:
            if len(cur_payload) + len(ents) > CHUNK_MAX:
                flush_dlg()
            cur_npcs.append(npc_label)
            for e in ents:
                cur_payload.append({
                    "id": e["id"],
                    "npc": npc_label,
                    "role": e["role"],
                    "ru": e["ru"],
                })
    flush_dlg()

    # --- 2. Cutscenes: deduplicate identical (char, ru) across 441 cutscene files ---
    cut_uniq_items = []
    cut_seen = {}
    cut_id_to_canon = {}
    for c in sorted(cuts, key=lambda x: x["file"].lower()):
        for e in c["entries"]:
            key = (e["char"].lower(), e["ru"])
            if key not in cut_seen:
                cid = f"cut_u{len(cut_uniq_items):04d}"
                cut_seen[key] = cid
                cut_uniq_items.append({
                    "id": cid,
                    "scene": c["file"],
                    "speaker": f"{e['char_ru'] or e['char']}({e['char_sex'] or '?'})",
                    "ru": e["ru"],
                })
            cut_id_to_canon[e["id"]] = cut_seen[key]

    with open(os.path.join(ROOT, "l10n", "extracted", "cutscene_dedup_map.json"), "w", encoding="utf-8") as f:
        json.dump(cut_id_to_canon, f, ensure_ascii=False)

    for i in range(0, len(cut_uniq_items), 95):
        sub = cut_uniq_items[i : i + 95]
        bid = f"cut_{i//95:03d}"
        hint = "这是过场动画与脚本演出字幕（CHAR;PHRASE;TEXT），根据 speaker 性别与身份准确把握语气，简洁有力适合实时字幕阅读。"
        batches.append((bid, "cutscene", hint, sub))

    # --- 3. Barks (r_*.csv): deduplicate identical (file, ru) within each faction ---
    bark_faction_hints = {
        "r_aryan.csv": "克罗伊茨堡雅利安人环境台词（狂热排外、夹杂德语词汇如 Фройляйн/Камрад，保留其讽刺喜剧风味）。",
        "r_cannibals.csv": "食人族村环境与战斗喊话（野蛮、嗜血、粗俗黑色幽默）。",
        "r_crashsite.csv": "坠机点黑人/奴隶武装喊话（蹩脚语法口音，如“我的/你的”颠倒，保留其喜剧口音感）。",
        "r_forest_willage.csv": "森林村/潘帕索沃村民台词（粗犷直白、带俄式底层乡土与监狱黑话）。",
        "r_n_black.csv": "北城黑人区台词（带蹩脚俄语口音特征，忠实还原其诙谐口音与俚语）。",
        "r_s_black.csv": "蒙巴萨/南部黑人区台词（带蹩脚俄语口音特征，忠实还原其诙谐口音与俚语）。",
        "r_n_yellow.csv": "北城黄人区台词（俄语原文刻意模仿大舌头/蹩脚口音，中文自然体现其腔调与市井气，不生硬拗口）。",
        "r_s_yellow.csv": "锦途村/南部黄人区台词（同上，自然流畅保留幽默市井口吻）。",
        "r_white.csv": "北城白人区居民/流氓/警察环境台词（纯正俄式监狱黑话与市井粗口）。",
        "r_prodzone.csv": "工业区劳改犯与守卫台词（硬核监狱黑话与挖苦）。",
        "r_npc.csv": "具名队友与核心 NPC 随行/环境台词。",
    }
    bark_id_to_canon = {}
    bark_batch_idx = 0
    for b in sorted(barks, key=lambda x: x["file"].lower()):
        fn = b["file"]
        seen_b = {}
        uniq_b = []
        for e in b["entries"]:
            k = e["ru"]
            if k not in seen_b:
                bid_item = f"bark_{os.path.splitext(fn)[0]}_{len(uniq_b):04d}"
                seen_b[k] = bid_item
                uniq_b.append({
                    "id": bid_item,
                    "conds": ",".join(e["conds"]) if e["conds"] else "default",
                    "ru": e["ru"],
                })
            bark_id_to_canon[e["id"]] = seen_b[k]
        fhint = bark_faction_hints.get(fn.lower(), f"NPC 环境喊话与战斗台词（{fn}），保留粗犷黑话与黑色幽默。")
        for i in range(0, len(uniq_b), 100):
            sub = uniq_b[i : i + 100]
            batches.append((f"bark_{bark_batch_idx:03d}_{os.path.splitext(fn)[0]}", "bark", fhint, sub))
            bark_batch_idx += 1

    with open(os.path.join(ROOT, "l10n", "extracted", "bark_dedup_map.json"), "w", encoding="utf-8") as f:
        json.dump(bark_id_to_canon, f, ensure_ascii=False)

    return batches


def process_batch(batch, core_anchors, stem_list):
    bid, kind, hint, payload = batch
    out_file = os.path.join(BATCH_DIR, f"{bid}.json")
    if os.path.exists(out_file):
        with open(out_file, encoding="utf-8") as f:
            cached = json.load(f)
        if len(cached) == len(payload):
            return bid, True, len(cached), 0, 0.0, "cached"

    if STOP_EVENT.is_set():
        return bid, False, 0, len(payload), 0.0, "stopped_quota"

    ru_by_id = {it["id"]: it["ru"] for it in payload}
    exp_ids = [it["id"] for it in payload]
    rel_terms = match_relevant_terms([it["ru"] for it in payload], core_anchors, stem_list, limit=85)
    term_block = "\n".join(f"  {k} -> {v}" for k, v in rel_terms.items())

    def make_prompt(sub_payload):
        return (
            "你是资深俄语游戏本地化译者，正在将俄罗斯经典硬核RPG《地牢清洁工》（Санитары подземелий / Planet Alcatraz，哥布林 Goblin 监制）从俄语原版译为简体中文。\n\n"
            f"批次背景：{hint}\n\n"
            "翻译要求：\n"
            "1. 完全忠实还原俄语原版的粗犷监狱黑话、黑色幽默、脏话吐槽与各族口音，不删改不和谐；若原文出现 1C 俄版打码（如 ###ел 或 [censored]），直接按原句语气还原为地道粗犷中文脏话，绝不保留 ### 或 [censored]。\n"
            "2. 译文符合中文母语习惯，理顺俄语倒装和长句，准确把握说话人/听话人的人称转换与语境逻辑，杜绝翻译腔。\n"
            "3. 严格保留全部引擎控制标记：尖括号表情标签（<crying> <attention> 等）逐字原样保留；@hero/@NorthTown/@SouthTown/@date 等变量原样保留；花括号 {...} 内动作/旁白译成中文但外层半角 { 和 } 必须成对保留；字面量 \\n 换行符保持原样；中文引号一律用全角“...”而不用半角双引号。\n\n"
            "本批次权威实体与专有名词表（严格统一）：\n"
            + term_block + "\n\n"
            "请翻译以下 JSON 数组中每条的 ru，仅输出合法 JSON 数组 [{\"id\":\"...\",\"zh\":\"...\"}]，不要输出任何额外说明：\n"
            + json.dumps(sub_payload, ensure_ascii=False, indent=1)
        )

    ok, res, errs, meta = codex_worker.run_codex_batch(bid, make_prompt(payload), exp_ids, ru_by_id, timeout_sec=260)
    if meta.get("quota"):
        STOP_EVENT.set()
        return bid, False, len(res), len(errs), meta["elapsed"], "QUOTA_HIT"

    # Single targeted retry for only failed rows (or whole batch on transient parse error)
    if not ok and not meta.get("quota"):
        if "__batch__" in errs:
            ok2, res2, errs2, meta2 = codex_worker.run_codex_batch(bid + "_r1", make_prompt(payload), exp_ids, ru_by_id, timeout_sec=260)
            if meta2.get("quota"):
                STOP_EVENT.set()
                return bid, False, len(res2), len(errs2), meta["elapsed"] + meta2["elapsed"], "QUOTA_HIT"
            ok, res, errs = ok2, res2, errs2
            meta["elapsed"] += meta2["elapsed"]
        elif len(errs) <= 25:
            retry_ids = [i for i in exp_ids if i in errs]
            retry_payload = [it for it in payload if it["id"] in retry_ids]
            rp = make_prompt(retry_payload) + "\n\n请重点修正以下条目的格式/标签/遗漏问题：" + json.dumps({k: errs[k] for k in retry_ids}, ensure_ascii=False)
            ok2, res2, errs2, meta2 = codex_worker.run_codex_batch(bid + "_retry", rp, retry_ids, {k: ru_by_id[k] for k in retry_ids}, timeout_sec=180)
            if meta2.get("quota"):
                STOP_EVENT.set()
                return bid, False, len(res), len(errs), meta["elapsed"] + meta2["elapsed"], "QUOTA_HIT"
            res.update(res2)
            errs = {k: v for k, v in errs2.items()}
            ok = (len(errs) == 0)
            meta["elapsed"] += meta2["elapsed"]

    if ok:
        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
        return bid, True, len(res), 0, meta["elapsed"], "ok"
    else:
        with open(os.path.join(BATCH_DIR, f"{bid}.partial.json"), "w", encoding="utf-8") as f:
            json.dump({"results": res, "errors": errs}, f, ensure_ascii=False, indent=1)
        return bid, False, len(res), len(errs), meta["elapsed"], f"errs={list(errs.items())[:3]}"


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--kind", default="all", choices=["all", "dialogue", "cutscene", "bark"])
    args = ap.parse_args()

    core_anchors, stem_list = load_entities()
    batches = build_all_prose_batches()
    if args.kind != "all":
        batches = [b for b in batches if b[1] == args.kind]

    tot_items = sum(len(b[3]) for b in batches)
    print(f"Stage B [{args.kind}]: {len(batches)} batches, {tot_items} unique prose lines, workers={args.workers}", flush=True)

    t0 = time.time()
    done_ok = 0
    done_fail = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(process_batch, b, core_anchors, stem_list) for b in batches]
        for fut in concurrent.futures.as_completed(futs):
            bid, ok, n_ok, n_err, el, msg = fut.result()
            if ok:
                done_ok += 1
            else:
                done_fail += 1
            print(f"  [{done_ok+done_fail:>3}/{len(batches)}] {bid:<28} ok={ok} ({n_ok} items, {n_err} err, {el:.1f}s) {msg}", flush=True)

    print(f"Stage B [{args.kind}] finished in {time.time()-t0:.1f}s: ok={done_ok}/{len(batches)}, fail={done_fail}, quota_stop={STOP_EVENT.is_set()}", flush=True)


if __name__ == "__main__":
    main()
