#!/usr/bin/env python3
"""
Strategy 2 - Layer 0: Local deterministic static sweep (0 Codex credits)
across ALL 21,107 first-pass entries + 17 completed Astra-high QA reviews.
Checks:
  1. {退出} vs {离开} for RU {выход}/{Выход}
  2. German 4-word transliterations (齐格海尔/卡梅拉德/施内尔/阿赫通) in first-pass & 17 QA reviews
  3. btl_snd.csv parenthetical notes & SP2.exe / .py display-path check
  4. Dash (——) density & suspicious splits (inside {...}, short curse/vocative, mid-phrase splits like 不多——给)
  5. Proper-noun & Reich / 莱希 / legacy pre-R4C drift hits (威慑力/孔德拉/戴洛斯/食人魔/公猪牛/类猩猩)
"""
import collections
import json
import os
import re
from pathlib import Path

ROOT = Path(r"d:\Gemini\PlanetAlcatraz2-ZH")
L10N = ROOT / "l10n"
WORK = ROOT / "work"

GERMAN_4 = ["齐格海尔", "卡梅拉德", "施内尔", "阿赫通"]
LEGACY_DRIFTS = ["威慑力", "孔德拉特", "孔德拉季", "康德拉特", "戴洛斯", "食人魔", "公猪牛", "类猩猩", "莱希", "（翁甘）", "（满大人）"]
STAGES = ["core", "cutscenes", "shouts", "dialogs"]


def load_all_entries():
    entries = {}  # id -> dict
    for st in STAGES:
        bdir = L10N / f"batches_{st}"
        zdir = L10N / f"zh_{st}"
        for bf in sorted(bdir.glob("*.json")):
            src = json.loads(bf.read_text(encoding="utf-8"))
            dst = json.loads((zdir / bf.name).read_text(encoding="utf-8"))
            tr = dst.get("translations", dst) if isinstance(dst, dict) else {x["id"]: x["zh"] for x in dst}
            for e in src["entries"]:
                iid = e["id"]
                ctx0 = e["contexts"][0] if e.get("contexts") else {}
                entries[iid] = {
                    "id": iid,
                    "stage": st,
                    "batch": bf.stem,
                    "file": os.path.basename(ctx0.get("file", "")),
                    "col": ctx0.get("column", ""),
                    "key": ctx0.get("key", ""),
                    "ru": e["ru_text"],
                    "zh": tr[iid],
                    "contexts": e.get("contexts", []),
                }
    return entries


def check_btl_snd_usage():
    mem = (WORK / "sp2_mem.bin").read_bytes()
    has_btl_mem = b"btl_snd" in mem.lower()
    py_refs = []
    for py in sorted((ROOT / "orig_ru/merged").glob("*.py")):
        t = py.read_text(encoding="cp1251", errors="replace")
        if "btl_snd" in t.lower():
            py_refs.append(py.name)
    # Find btl_snd.csv strings in sp2_mem.bin around btl_snd
    idx = mem.lower().find(b"btl_snd")
    ctx_strings = []
    if idx >= 0:
        sl = mem[max(0, idx - 64):idx + 128]
        ctx_strings = [s.decode("ascii", "ignore") for s in re.findall(rb"[ -~]{4,}", sl)]
    return {"in_sp2_mem": has_btl_mem, "sp2_mem_va": hex(0x400000 + idx) if idx >= 0 else None,
            "nearby_ascii": ctx_strings, "py_refs": py_refs}


def main():
    entries = load_all_entries()

    # Load 17 completed QA reviews
    qa17_ids = set()
    qa17_fixes = {}
    qa17_germ = []
    qa17_rej = []
    for rf in sorted((L10N / "qa_reviews").glob("*.json")):
        d = json.loads(rf.read_text(encoding="utf-8"))
        sh = json.loads((L10N / "qa_shards" / rf.name).read_text(encoding="utf-8"))
        for it in sh["items"]:
            for aid in it["all_ids"]:
                qa17_ids.add(aid)
        for fx in d.get("fixes", []):
            qa17_fixes[fx["id"]] = (d["shard_id"], fx)
            hits = [w for w in GERMAN_4 if w in fx["new_zh"]]
            if hits:
                qa17_germ.append({"shard": d["shard_id"], "id": fx["id"], "hits": hits, "ru": fx["ru"], "new_zh": fx["new_zh"]})
        for rj in d.get("rejected_fixes", []):
            qa17_rej.append({"shard": d["shard_id"], **rj})

    exit_hits = []
    german_hits = {w: [] for w in GERMAN_4}
    btl_parens = []
    dash_inside_brace = []
    dash_suspicious = []
    dash_total = 0
    dash_by_stage = collections.Counter()
    reich_hits = []
    legacy_hits = {w: [] for w in LEGACY_DRIFTS}

    re_brace = re.compile(r"\{[^}]*\}")
    re_paren_note = re.compile(r"[（(][^）)]{3,}[）)]")
    # Suspicious dash: immediately between 2 CJK chars without clear drag/interruption (single —— inside short clause)
    re_single_dash = re.compile(r"[\u4e00-\u9fff]——[\u4e00-\u9fff]")

    for iid, e in entries.items():
        ru, zh = e["ru"], e["zh"]
        in17 = iid in qa17_ids

        # 1. {退出} vs {离开}
        if re.search(r"\{выход\}", ru, re.I) or "{退出}" in zh:
            if "{退出}" in zh:
                exit_hits.append({"id": iid, "in17": in17, "file": e["file"], "ru": ru, "zh": zh})

        # 2. German 4 words
        for w in GERMAN_4:
            if w in zh:
                german_hits[w].append({"id": iid, "in17": in17, "stage": e["stage"], "file": e["file"], "ru": ru, "zh": zh})

        # 3. btl_snd.csv parenthetical notes
        if e["file"].lower() == "btl_snd.csv":
            if re_paren_note.search(zh):
                ru_has_paren = "(" in ru or ")" in ru
                btl_parens.append({"id": iid, "in17": in17, "key": e["key"], "ru_has_paren": ru_has_paren, "ru": ru, "zh": zh})

        # 4. Dash audit
        if "——" in zh:
            cnt = zh.count("——")
            dash_total += cnt
            dash_by_stage[e["stage"]] += cnt
            for bm in re_brace.findall(zh):
                if "——" in bm:
                    dash_inside_brace.append({"id": iid, "in17": in17, "file": e["file"], "ru": ru, "zh": zh})
                    break
            # Flag suspicious: e.g. 不多——给, or single —— not paired and RU has no — / - / ...
            if cnt == 1 and ("-" not in ru and "—" not in ru and "–" not in ru) and re_single_dash.search(zh):
                dash_suspicious.append({"id": iid, "in17": in17, "file": e["file"], "ru": ru, "zh": zh})
            elif "不多——给" in zh or re.search(r"^(?:妈的|操|滚|喂|嘿|哎|啊|哦|嗯|哈|呃)——", zh):
                dash_suspicious.append({"id": iid, "in17": in17, "file": e["file"], "ru": ru, "zh": zh})

        # 5. Reich & legacy drifts
        if re.search(r"рейх", ru, re.I) and "第四帝国" not in zh:
            reich_hits.append({"id": iid, "in17": in17, "file": e["file"], "ru": ru, "zh": zh})
        for w in LEGACY_DRIFTS:
            if w in zh:
                legacy_hits[w].append({"id": iid, "in17": in17, "file": e["file"], "ru": ru, "zh": zh})

    btl_usage = check_btl_snd_usage()

    report = {
        "total_entries": len(entries),
        "qa17_entries": len(qa17_ids),
        "exit_brace_hits_count": len(exit_hits),
        "exit_brace_hits": exit_hits,
        "german_4_first_pass_counts": {w: len(v) for w, v in german_hits.items()},
        "german_4_first_pass_total": sum(len(v) for v in german_hits.values()),
        "german_4_first_pass": german_hits,
        "german_4_qa17_new_zh": qa17_germ,
        "qa17_rejected": qa17_rej,
        "btl_snd_usage": btl_usage,
        "btl_snd_paren_count": len(btl_parens),
        "btl_snd_paren_samples": btl_parens[:40],
        "dash_total_occurrences": dash_total,
        "dash_by_stage": dict(dash_by_stage),
        "dash_inside_brace_count": len(dash_inside_brace),
        "dash_inside_brace": dash_inside_brace,
        "dash_suspicious_count": len(dash_suspicious),
        "dash_suspicious": dash_suspicious,
        "reich_hits_count": len(reich_hits),
        "reich_hits": reich_hits,
        "legacy_drift_counts": {w: len(v) for w, v in legacy_hits.items()},
        "legacy_drifts": legacy_hits,
    }
    (WORK / "layer0_sweep_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Summary print
    print(f"=== LAYER 0 STATIC SWEEP ({len(entries)} total entries, {len(qa17_ids)} in QA-17) ===")
    print(f"1. {{退出}} hits: {len(exit_hits)} (in QA-17: {sum(1 for x in exit_hits if x['in17'])})")
    print(f"2. German 4-word first-pass: total={report['german_4_first_pass_total']} {report['german_4_first_pass_counts']}")
    print(f"   German 4-word in QA-17 new_zh: {len(qa17_germ)}")
    for x in qa17_germ:
        print(f"     [{x['shard']}] {x['id']} {x['hits']} -> {x['new_zh'][:80]}")
    print(f"   QA-17 validator-rejected fixes: {len(qa17_rej)}")
    for x in qa17_rej:
        print(f"     [{x['shard']}] {x['id']} errs={x['errs']} reason={x['reason'][:80]}")
    print(f"3. btl_snd.csv usage: {btl_usage}")
    print(f"   btl_snd.csv paren notes: {len(btl_parens)} (ru_has_paren={sum(1 for x in btl_parens if x['ru_has_paren'])})")
    for x in btl_parens[:8]:
        print(f"     key={x['key']} ru_paren={x['ru_has_paren']} | {x['ru'][:45]!r} -> {x['zh'][:45]!r}")
    print(f"4. Dash (——): total={dash_total} by_stage={dict(dash_by_stage)}, inside_brace={len(dash_inside_brace)}, suspicious={len(dash_suspicious)}")
    for x in dash_inside_brace[:5]:
        print(f"     brace-dash [{x['file']}] {x['zh'][:70]}")
    for x in dash_suspicious[:10]:
        print(f"     susp-dash  [{x['file']}] {x['ru'][:40]!r} -> {x['zh'][:50]!r}")
    print(f"5. Reich missing 第四帝国: {len(reich_hits)}")
    for x in reich_hits[:10]:
        print(f"     reich [{x['file']}] {x['ru'][:45]!r} -> {x['zh'][:45]!r}")
    print(f"6. Legacy drift counts: {report['legacy_drift_counts']}")


if __name__ == "__main__":
    main()
