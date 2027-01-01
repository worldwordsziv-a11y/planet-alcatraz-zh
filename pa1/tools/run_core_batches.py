#!/usr/bin/env python3
"""
Stage A (Entity-First): Translate all 13 core entity & UI tables + credits.txt
with Antigravity's canonical glossary anchors + 6 parallel Codex gpt-6.3-astra (low) workers.
Saves per-batch checkpoints in l10n/batches_core/ and merges into l10n/canonical_entities.json.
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
BATCH_DIR = os.path.join(ROOT, "l10n", "batches_core")
os.makedirs(BATCH_DIR, exist_ok=True)

with open(os.path.join(ROOT, "l10n", "glossary_anchors.json"), encoding="utf-8") as f:
    GLOSS = json.load(f)

with open(os.path.join(ROOT, "l10n", "extracted", "core_dedup.json"), encoding="utf-8") as f:
    CORE_DEDUP = json.load(f)

with open(os.path.join(ROOT, "l10n", "core_zh", "small_tables.json"), encoding="utf-8") as f:
    HAND_SMALL = json.load(f)

ALL_ANCHORS = {}
for cat in ("title", "world_and_factions", "locations", "main_characters", "skills_and_combat"):
    ALL_ANCHORS.update(GLOSS[cat])

ANCHOR_TEXT = "\n".join(f"  {k} -> {v}" for k, v in ALL_ANCHORS.items())

STOP_EVENT = threading.Event()


def build_core_batches():
    batches = []

    def add_chunks(fn, items, chunk_size, extra_hint):
        # For items.csv, keep NAME2 and DESC2 of same row together
        if fn == "items.csv":
            by_row = {}
            for it in items:
                by_row.setdefault(it["row"], []).append(it)
            grouped = []
            for r in sorted(by_row):
                grouped.extend(by_row[r])
            items = grouped
        for i in range(0, len(items), chunk_size):
            sub = items[i : i + chunk_size]
            bid = f"core_{os.path.splitext(fn)[0]}_{i//chunk_size:02d}"
            payload = []
            for it in sub:
                entry = {"id": it["id"], "ru": it["ru"]}
                if it.get("strid"):
                    entry["key"] = it["strid"]
                elif it.get("sample_strids"):
                    entry["key"] = it["sample_strids"][0]
                if it.get("col"):
                    entry["col"] = it["col"]
                payload.append(entry)
            batches.append((bid, fn, extra_hint, payload))

    add_chunks("locations.csv", CORE_DEDUP["locations.csv"], 96,
               "这是游戏大地图与子区域地名表，要求简洁准确、前后缀统一（如“兵工厂，入口 / 兵工厂，北侧”）。")
    add_chunks("monsters.csv", CORE_DEDUP["monsters.csv"], 90,
               "这是怪物/动物名称表，同类变体词根请保持统一（如幼年/成年/老练/变种等级前缀统一）。")
    add_chunks("humans.csv", CORE_DEDUP["humans.csv"], 110,
               "这是全游戏 NPC 与角色名字/头衔表。俄语绰号（кличка）优先意译（如 野猪/阴沉/恶魔/黑子/驼背/疙瘩），普通人名音译，泛用职业/兵种统一简洁（如 守卫、条子、雅利安士兵、黑帮分子）。严格遵循锚点表！")
    add_chunks("items.csv", CORE_DEDUP["items.csv"], 95,
               "这是武器、防具、消耗品、任务道具名称（NAME2）及物品描述（DESC2）。物品名简练硬派，描述忠实还原哥布林黑色幽默与枪械/监狱黑话。")
    add_chunks("quests.csv", CORE_DEDUP["quests.csv"], 100,
               "这是任务日志条目（quests.csv），语言干练清晰，严格保持人名、地名与物品名和锚点表一致。")
    add_chunks("text.csv", CORE_DEDUP["text.csv"], 95,
               "这是游戏主界面、HUD、属性栏、按钮、战斗提示、系统弹窗文本（text.csv）。按钮和属性标签务必简短防爆框（2-6字优先），严禁改动 %s/%d/%f/@hero 等占位符，战斗与系统提示保持硬派流畅中文。")
    add_chunks("buildings.csv", CORE_DEDUP["buildings.csv"], 95,
               "这是场景建筑与设施名称表，简练自然、同类统一。")
    add_chunks("objects.csv", CORE_DEDUP["objects.csv"], 80,
               "这是可交互物件名称表（门、箱子、开关、尸体等），简练自然。")
    add_chunks("static.csv", CORE_DEDUP["static.csv"], 110,
               "这是场景静态物体名称表（植物、废铁、家具、残骸等），简练自然。")
    add_chunks("tag_to_phrase.csv", CORE_DEDUP["tag_to_phrase.csv"], 100,
               "这是角色触发台词/战斗怒吼/状态吐槽（tag_to_phrase.csv），完全忠实还原哥布林俄语原版的粗犷监狱黑话、脏话与黑色幽默，地道中文口语，不和谐不删改！")

    # credits.txt
    with open(os.path.join(ROOT, "orig_ru", "files", "credits.txt"), "rb") as f:
        clines = f.read().decode("cp1251").splitlines()
    c_payload = []
    for idx, ln in enumerate(clines):
        if ln.strip():
            c_payload.append({"id": f"credits.txt:{idx}", "ru": ln})
    batches.append(("core_credits_00", "credits.txt",
                    "这是游戏制作人员表（credits.txt）。若行首有 h: 或 b: 样式前缀，必须原样保留前缀（如 h:制作人员、b:原创剧情与游戏构想），人名译为规范俄语人名音译，\"Ст. о/у Гоблин\" 译为“高级侦查员‘哥布林’”。",
                    c_payload))
    return batches


def process_one(batch):
    bid, fn, extra_hint, payload = batch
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

    def make_prompt(sub_payload):
        return (
            "你是资深俄语游戏本地化译者，正在将俄罗斯经典硬核RPG《地牢清洁工》（Санитары подземелий / Planet Alcatraz，哥布林 Goblin 监制）从俄语原版译为简体中文。\n\n"
            f"当前表说明：{extra_hint}\n\n"
            "通用要求：\n"
            "1. 忠实还原俄语原版粗犷监狱黑话与黑色幽默，不删改不和谐；若原版含 ### 或 [censored] 打码占位，按俄语语气还原为自然粗犷中文，不保留 ### 或 [censored]。\n"
            "2. 符合中文母语习惯，注意人称逻辑与简洁度，拒绝翻译腔。\n"
            "3. 严禁修改任何引擎占位符或标记（%s/%d/%f/@hero/@NorthTown/<TAG>/\\n/h:/b:），外层半角 {} 若出现必须成对保留；译文内引号统一用中文全角“...”而不用半角双引号。\n\n"
            "权威锚点词典（严格统一）：\n"
            + ANCHOR_TEXT + "\n\n"
            "请翻译下面 JSON 数组中每条的 ru，仅输出合法 JSON 数组 [{\"id\":\"...\",\"zh\":\"...\"}]，不要任何额外解释：\n"
            + json.dumps(sub_payload, ensure_ascii=False, indent=1)
        )

    ok, res, errs, meta = codex_worker.run_codex_batch(bid, make_prompt(payload), exp_ids, ru_by_id, timeout_sec=240)
    if meta.get("quota"):
        STOP_EVENT.set()
        return bid, False, len(res), len(errs), meta["elapsed"], "QUOTA_HIT"

    # Targeted single retry for only failed/missing entries (if any)
    if not ok and not meta.get("quota") and len(errs) <= 25 and "__batch__" not in errs:
        retry_ids = [i for i in exp_ids if i in errs]
        retry_payload = [it for it in payload if it["id"] in retry_ids]
        retry_prompt = make_prompt(retry_payload) + "\n\n注意修正上次遗漏或格式/标签不匹配的条目：" + json.dumps({k: errs[k] for k in retry_ids}, ensure_ascii=False)
        ok2, res2, errs2, meta2 = codex_worker.run_codex_batch(
            bid + "_retry", retry_prompt, retry_ids, {k: ru_by_id[k] for k in retry_ids}, timeout_sec=180
        )
        if meta2.get("quota"):
            STOP_EVENT.set()
            return bid, False, len(res), len(errs), meta["elapsed"] + meta2["elapsed"], "QUOTA_HIT"
        res.update(res2)
        errs = {k: v for k, v in errs2.items()}
        ok = (len(errs) == 0)
        meta["elapsed"] += meta2["elapsed"]
    elif not ok and "__batch__" in errs and not meta.get("quota"):
        # Retry whole batch once on transient error / JSON parse glitch
        ok2, res2, errs2, meta2 = codex_worker.run_codex_batch(bid + "_r1", make_prompt(payload), exp_ids, ru_by_id, timeout_sec=240)
        if meta2.get("quota"):
            STOP_EVENT.set()
            return bid, False, len(res2), len(errs2), meta["elapsed"] + meta2["elapsed"], "QUOTA_HIT"
        ok, res, errs = ok2, res2, errs2
        meta["elapsed"] += meta2["elapsed"]

    if ok:
        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
        return bid, True, len(res), 0, meta["elapsed"], "ok"
    else:
        # Save partial for inspection/repair
        with open(os.path.join(BATCH_DIR, f"{bid}.partial.json"), "w", encoding="utf-8") as f:
            json.dump({"results": res, "errors": errs}, f, ensure_ascii=False, indent=1)
        return bid, False, len(res), len(errs), meta["elapsed"], f"errs={list(errs.items())[:3]}"


def main():
    batches = build_core_batches()
    print(f"Total Stage A Core batches: {len(batches)} (total entries: {sum(len(b[3]) for b in batches)})")
    t0 = time.time()
    done_ok = 0
    done_fail = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(process_one, b) for b in batches]
        for fut in concurrent.futures.as_completed(futs):
            bid, ok, n_ok, n_err, el, msg = fut.result()
            if ok:
                done_ok += 1
            else:
                done_fail += 1
            print(f"  [{done_ok+done_fail:>2}/{len(batches)}] {bid:<24} ok={ok} ({n_ok} items, {n_err} err, {el:.1f}s) {msg}", flush=True)
    print(f"Stage A finished in {time.time()-t0:.1f}s: ok={done_ok}/{len(batches)}, fail={done_fail}, quota_stop={STOP_EVENT.is_set()}")


if __name__ == "__main__":
    main()
