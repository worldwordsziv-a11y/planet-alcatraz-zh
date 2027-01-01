#!/usr/bin/env python3
"""
Phase 4: Full-game 100% deduplicated blind proofreading pipeline for Planet Alcatraz 2.
Uses Codex `gpt-6.3-astra` with `model_reasoning_effort="high"` (read-only),
returning ONLY genuinely defective rows (P0/P1/P2) with full hard validation,
atomic per-shard checkpoints, and instant global quota-stop (exit code 42).
"""
import argparse
import collections
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from translate_worker import (
    CYRILLIC,
    L10N,
    QUOTA,
    ROOT,
    load_glossary,
    relevant_terms,
    validate_entry,
)

WORK = ROOT / "work"
QA_SHARD_DIR = L10N / "qa_shards"
QA_OUT_DIR = L10N / "qa_reviews"
QA_LOG_DIR = WORK / "codex_logs" / "qa"
QUOTA_STATUS = WORK / "codex_quota_status.json"

MODEL = "gpt-6.3-astra"
EFFORT = 'model_reasoning_effort="high"'
TIMEOUT_SECONDS = 600

QA_PROMPT_HEADER = r"""你是《地牢清洁工 2：猎捕黑方块》（Planet Alcatraz 2）中文汉化的独立终审校对专家。
请逐条比对下面本分片内的全部俄文原句（ru）与中文初译（zh），结合命中术语表，严格找出**真正存在缺陷**的条目并给出精准修订。

### 审查红线与优先级
- **P0（必须修）**：
  1. 语义反转或逻辑错误（目的“为了”错译为“免得/省得”、主被动颠倒、过去时惊呼错译成祈使命令、肯定/否定弄反、人称/性别/对象指代错误、数值/金额/任务条件增删错误）。
  2. 严重术语漂移或与一代/二代锁定词典冲突（如 `Рейх` 漏译“第四帝国”或译成“莱希”/裸“帝国”；核心人物/地点/物品/阵营/技能名称前后割裂；词典括号注释泄漏）。
  3. 明显错译、漏译、假朋友（如 `Абгимахт!` 应为“搞定！”、`Чичи` 应为“招子/眼珠子”）、或破坏 `<TAG>` / `@var` / `%s` / `{...}` 规则。
  4. **原版 `[censored]` / `###` 还原保护**：原版俄文中的 `[censored]` / `###` 打码词已按用户定案与语境自然还原为对应中文粗口，**切勿改回 `[censored]` 或 `###` 占位符**，也不要把粗口洗白成温和套话（仅在还原词与语境/词性明显不符时微调）。
- **P1（应当修）**：
  1. 明显俄语翻译腔、生硬直译、病态动宾/量词搭配、过度润色（无故堆砌四字成语或古风评书腔）。
  2. 口音边界越界（出现抗日剧腔“大大的/滴/的干活”、跨阵营乱混地域方言、堆砌生造错字或出戏网梗）或德语生硬音译（**严禁保留任何德语感叹词/称谓音译**，已取消旧白名单：`齐格海尔`→`胜利万岁`、`卡梅拉德`→`战友`、`施内尔`→`快点 / 快点，跟我来！`、`阿赫通`→`注意！ / 警报！`，注意避免“注意！注意！”语义重复；仅保留纯专有名词如人名/地名及极个别依赖音译本身抖包袱的桥段）。
  3. **破折号（`——`）过拟合**：普通短脏话、叹词、日常呼语、简短停顿、花括号 `{...}` 动作描写内硬塞 `——`（仅劈开词组强插入、明确拖音或延迟抖包袱保留 `——`）。
  4. 语气力度与原版 Goblin 粗犷黑话/黑色幽默严重脱节（被过度柔化或洗白）。
- **不吹毛求疵**：译文准确自然、符合角色口吻且无术语冲突的条目，**不要输出**，保持原译即可！

### 输出格式（严格只输出合法 JSON 对象，不要加代码围栏或额外说明）
{
  "score": 8.8,
  "summary": "一句简明概括本分片整体质量与主要问题类型",
  "fixes": [
    {
      "id": "原条目 id",
      "severity": "P0 或 P1",
      "zh": "修订后的完整中文译文（严禁丢弃原句中的 <TAG>、@var、%s、{}、字面量 \\n）",
      "reason": "简明问题说明"
    }
  ]
}
若本分片确实 0 缺陷，返回 `"fixes": []`。
"""


def load_stage_pairs(stage: str):
    bdir = L10N / f"batches_{stage}"
    zdir = L10N / f"zh_{stage}"
    rows = []
    for bf in sorted(bdir.glob("*.json")):
        zf = zdir / bf.name
        if not zf.exists():
            raise FileNotFoundError(f"Incomplete stage {stage}: missing {zf}")
        src = json.loads(bf.read_text(encoding="utf-8"))
        dst = json.loads(zf.read_text(encoding="utf-8"))
        tr = dst.get("translations", dst) if isinstance(dst, dict) else {x["id"]: x["zh"] for x in dst}
        for e in src["entries"]:
            iid = e["id"]
            rows.append({
                "id": iid,
                "stage": stage,
                "batch": bf.stem,
                "ru": e["ru_text"],
                "zh": tr[iid],
                "contexts": e.get("contexts", []),
            })
    return rows


def build_shards():
    QA_SHARD_DIR.mkdir(parents=True, exist_ok=True)
    # Remove stale shards
    for old in QA_SHARD_DIR.glob("*.json"):
        old.unlink()

    manifest = {"shards": [], "total_unique_reviewed": 0, "total_entries_covered": 0}

    def emit_group(group_name: str, items: list, max_per_shard: int):
        idx = 1
        cur = []
        for it in items:
            cur.append(it)
            if len(cur) >= max_per_shard:
                sid = f"{group_name}_{idx:02d}"
                out = QA_SHARD_DIR / f"{sid}.json"
                out.write_text(json.dumps({"shard_id": sid, "group": group_name, "items": cur}, ensure_ascii=False, indent=2), encoding="utf-8")
                manifest["shards"].append({"shard_id": sid, "group": group_name, "count": len(cur)})
                manifest["total_unique_reviewed"] += len(cur)
                idx += 1
                cur = []
        if cur:
            sid = f"{group_name}_{idx:02d}"
            out = QA_SHARD_DIR / f"{sid}.json"
            out.write_text(json.dumps({"shard_id": sid, "group": group_name, "items": cur}, ensure_ascii=False, indent=2), encoding="utf-8")
            manifest["shards"].append({"shard_id": sid, "group": group_name, "count": len(cur)})
            manifest["total_unique_reviewed"] += len(cur)

    # Group A: Core (100% of 4,583 entries, keep table order)
    core_rows = load_stage_pairs("core")
    manifest["total_entries_covered"] += len(core_rows)
    core_items = []
    for r in core_rows:
        ctx = r["contexts"][0] if r["contexts"] else {}
        core_items.append({
            "id": r["id"],
            "all_ids": [r["id"]],
            "ru": r["ru"],
            "zh": r["zh"],
            "ctx": f"{os.path.basename(ctx.get('file',''))}:{ctx.get('column','')}:{ctx.get('key','')}",
            "contexts": r["contexts"][:1],
        })
    emit_group("qa_core", core_items, 660)

    # Group B: Dialogs (100% of 10,517 entries, keep NPC file continuity)
    dlg_rows = load_stage_pairs("dialogs")
    manifest["total_entries_covered"] += len(dlg_rows)
    dlg_items = []
    for r in dlg_rows:
        ctx = r["contexts"][0] if r["contexts"] else {}
        spk = ctx.get("speaker_ru") or ctx.get("npc_context") or ""
        fn = os.path.basename(ctx.get("file", ""))
        dlg_items.append({
            "id": r["id"],
            "all_ids": [r["id"]],
            "ru": r["ru"],
            "zh": r["zh"],
            "ctx": f"{fn}" + (f"({spk})" if spk else ""),
            "contexts": r["contexts"][:1],
        })
    emit_group("qa_dialogs", dlg_items, 720)

    # Group C: Shouts + Cutscenes globally deduplicated by (ru, zh)
    sc_rows = load_stage_pairs("cutscenes") + load_stage_pairs("shouts")
    manifest["total_entries_covered"] += len(sc_rows)
    dedup = collections.OrderedDict()
    for r in sc_rows:
        key = (r["ru"], r["zh"])
        if key not in dedup:
            ctx = r["contexts"][0] if r["contexts"] else {}
            fn = os.path.basename(ctx.get("file", ""))
            spk = ctx.get("speaker_ru") or ""
            dedup[key] = {
                "id": r["id"],
                "all_ids": [r["id"]],
                "ru": r["ru"],
                "zh": r["zh"],
                "ctx": f"{fn}" + (f"({spk})" if spk else ""),
                "contexts": r["contexts"][:1],
            }
        else:
            dedup[key]["all_ids"].append(r["id"])
    emit_group("qa_shouts_cs", list(dedup.values()), 760)

    (QA_SHARD_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Built {len(manifest['shards'])} QA shards covering {manifest['total_entries_covered']} entries ({manifest['total_unique_reviewed']} unique pairs).")
    for s in manifest["shards"]:
        print(f"  {s['shard_id']:18s} ({s['group']:12s}): {s['count']} items")


def build_prompt(shard: dict, glossary: dict) -> str:
    # Build entries in translate_worker relevant_terms shape
    pseudo_entries = [{"ru_text": it["ru"], "contexts": it.get("contexts", [])} for it in shard["items"]]
    terms = relevant_terms(pseudo_entries, glossary)
    compact_items = [{"id": it["id"], "ctx": it["ctx"], "ru": it["ru"], "zh": it["zh"]} for it in shard["items"]]
    parts = [
        QA_PROMPT_HEADER.strip(),
        f"\n分片 ID：{shard['shard_id']}（共 {len(compact_items)} 条）",
        "\n本分片命中的锁定术语参考：\n" + json.dumps(terms[:120], ensure_ascii=False),
        "\n待校对条目：\n" + json.dumps(compact_items, ensure_ascii=False),
    ]
    return "\n".join(parts)


def extract_json_object(text: str):
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    i = s.find("{")
    j = s.rfind("}")
    if i == -1 or j <= i:
        raise ValueError("No JSON object found in Codex QA output")
    return json.loads(s[i:j + 1])


def run_qa(group_filter: str, workers: int, limit: int, dry_run: bool):
    QA_OUT_DIR.mkdir(parents=True, exist_ok=True)
    QA_LOG_DIR.mkdir(parents=True, exist_ok=True)
    glossary = load_glossary(L10N / "canonical_entities.json")
    manifest = json.loads((QA_SHARD_DIR / "manifest.json").read_text(encoding="utf-8"))

    pending = []
    for s in manifest["shards"]:
        sid = s["shard_id"]
        if group_filter != "all" and s["group"] != group_filter:
            continue
        if (QA_OUT_DIR / f"{sid}.json").exists():
            continue
        pending.append(sid)
    if limit > 0:
        pending = pending[:limit]

    if not pending:
        print("All matching QA shards are already completed!")
        return 0

    if dry_run:
        sid = pending[0]
        shard = json.loads((QA_SHARD_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        prompt = build_prompt(shard, glossary)
        pfile = QA_LOG_DIR / f"{sid}.dryrun_prompt.txt"
        pfile.write_text(prompt, encoding="utf-8")
        print(f"Dry run wrote {pfile} ({len(prompt):,} chars, {len(shard['items'])} items).")
        return 0

    stop_event = threading.Event()
    quota_info = {}
    lock = threading.Lock()
    active_procs = set()
    outcomes = {}

    def kill_active():
        with lock:
            procs = list(active_procs)
        for p in procs:
            try:
                p.kill()
            except Exception:
                pass

    def worker(sid: str):
        if stop_event.is_set():
            with lock:
                outcomes[sid] = "cancelled"
            return
        shard = json.loads((QA_SHARD_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        by_id = {it["id"]: it for it in shard["items"]}
        prompt = build_prompt(shard, glossary)

        for attempt in (1, 2):
            if stop_event.is_set():
                with lock:
                    outcomes[sid] = "cancelled"
                return
            fd, out_path = tempfile.mkstemp(prefix=f"{sid}_", suffix=".txt", dir=str(QA_LOG_DIR))
            os.close(fd)
            cmd = [
                "codex.cmd", "exec",
                "-m", MODEL,
                "-c", EFFORT,
                "-s", "read-only",
                "--skip-git-repo-check",
                "--ephemeral",
                "-o", out_path,
                "-",
            ]
            t0 = time.time()
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            with lock:
                active_procs.add(proc)
            try:
                stdout, stderr = proc.communicate(input=prompt, timeout=TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                proc.kill()
                stdout, stderr = proc.communicate()
                rc = 124
            else:
                rc = proc.returncode
            finally:
                with lock:
                    active_procs.discard(proc)

            out_txt = ""
            if os.path.exists(out_path):
                out_txt = Path(out_path).read_text(encoding="utf-8", errors="replace")
                try:
                    os.remove(out_path)
                except OSError:
                    pass

            tail = (stderr[-2500:] + "\n" + stdout[-1000:] + "\n" + out_txt[-1000:])
            if (rc != 0 or not out_txt.strip()) and QUOTA.search(tail):
                with lock:
                    if not stop_event.is_set():
                        stop_event.set()
                        quota_info.update({
                            "shard_id": sid,
                            "attempt": attempt,
                            "message": stderr.strip().splitlines()[-1] if stderr.strip() else "quota error",
                            "time_utc": datetime.now(timezone.utc).isoformat(),
                        })
                    outcomes[sid] = "quota_stopped"
                kill_active()
                print(f"Quota stop on {sid}: {quota_info.get('message')}", flush=True)
                return

            if stop_event.is_set():
                with lock:
                    outcomes[sid] = "cancelled"
                return

            if rc == 0 and out_txt.strip():
                try:
                    obj = extract_json_object(out_txt)
                    valid_fixes = []
                    rejected = []
                    for fx in obj.get("fixes", []):
                        fid = str(fx.get("id", ""))
                        nzh = str(fx.get("zh", ""))
                        if fid not in by_id:
                            continue
                        orig_item = by_id[fid]
                        if nzh.strip() == orig_item["zh"].strip():
                            continue
                        errs = validate_entry(orig_item["ru"], nzh)
                        if errs:
                            rejected.append({"id": fid, "zh": nzh, "errs": errs, "reason": fx.get("reason", "")})
                        else:
                            valid_fixes.append({
                                "id": fid,
                                "all_ids": orig_item["all_ids"],
                                "severity": fx.get("severity", "P1"),
                                "ru": orig_item["ru"],
                                "old_zh": orig_item["zh"],
                                "new_zh": nzh,
                                "reason": fx.get("reason", ""),
                            })
                    result = {
                        "shard_id": sid,
                        "group": shard["group"],
                        "checked_count": len(shard["items"]),
                        "score": obj.get("score"),
                        "summary": obj.get("summary", ""),
                        "fixes": valid_fixes,
                        "rejected_fixes": rejected,
                        "elapsed_sec": round(time.time() - t0, 1),
                    }
                    tmp_out = QA_OUT_DIR / f"{sid}.json.tmp"
                    tmp_out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    tmp_out.replace(QA_OUT_DIR / f"{sid}.json")
                    with lock:
                        outcomes[sid] = "completed"
                    print(f"{sid}: score={result['score']} fixes={len(valid_fixes)} rejected={len(rejected)} ({result['elapsed_sec']}s)", flush=True)
                    return
                except Exception as ex:
                    (QA_LOG_DIR / f"{sid}.attempt{attempt}.err.log").write_text(
                        f"PARSE_ERR: {ex}\n=== OUT ===\n{out_txt}\n=== STDERR ===\n{stderr}\n", encoding="utf-8"
                    )
            else:
                (QA_LOG_DIR / f"{sid}.attempt{attempt}.err.log").write_text(
                    f"RC={rc}\n=== STDERR ===\n{stderr}\n=== STDOUT ===\n{stdout}\n", encoding="utf-8"
                )
        with lock:
            outcomes[sid] = "failed"
        print(f"{sid}: FAILED after 2 attempts", flush=True)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(worker, pending))

    if stop_event.is_set():
        status = {
            "status": "quota_stopped",
            "exit_code": 42,
            "stage": f"qa:{group_filter}",
            "model": MODEL,
            "model_reasoning_effort": "high",
            "quota_hit": quota_info,
            "outcomes": outcomes,
        }
        QUOTA_STATUS.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return 42

    failed = [k for k, v in outcomes.items() if v != "completed"]
    return 1 if failed else 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build-shards")
    p_run = sub.add_parser("run")
    p_run.add_argument("--group", default="all", choices=["all", "qa_core", "qa_dialogs", "qa_shouts_cs", "qa_media_ui"])
    p_run.add_argument("--workers", type=int, default=4)
    p_run.add_argument("--limit", type=int, default=0)
    p_run.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if args.cmd == "build-shards":
        build_shards()
    else:
        sys.exit(run_qa(args.group, args.workers, args.limit, args.dry_run))


if __name__ == "__main__":
    main()
