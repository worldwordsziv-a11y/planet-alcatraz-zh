#!/usr/bin/env python3
"""
Run Codex `gpt-6.3-astra` with `model_reasoning_effort="high"` to adversarially verify
ALL Gemini Neon High fixes + ALL layer2_arbitration items across all 31 shards,
with FULL untruncated glossary & cross-table evidence.

Outputs per-batch atomic verdicts to l10n/astra_recheck_out/<batch_id>.json.
Exits immediately with code 42 on Codex quota exhaustion.
"""
import argparse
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
from translate_worker import L10N, QUOTA, ROOT, WORK, validate_entry

BATCH_DIR = L10N / "astra_recheck_batches"
OUT_DIR = L10N / "astra_recheck_out"
LOG_DIR = WORK / "codex_logs" / "recheck"
QUOTA_STATUS = WORK / "codex_quota_status.json"

MODEL = "gpt-6.3-astra"
EFFORT = 'model_reasoning_effort="high"'
TIMEOUT_SECONDS = 600

PROMPT_HEADER = r"""你是《地牢清洁工 2：猎捕黑方块》（Planet Alcatraz 2）中文汉化的俄语原意终审仲裁专家（Codex `gpt-6.3-astra high`）。
下面的每一条数据，均是跨家族复查模型（Gemini Neon High）在你之前校对基线（`pre_neon_zh`）上提出的修订（`neon_zh`）或移交仲裁项（`arbitration`）。

请你逐条对照**俄文原文 `ru`、完整不截断的锁定术语表、修订前译文 `pre_neon_zh`、Neon 修订/拟议译文 `neon_zh` 及 Neon 理由 `neon_reason`**，给出客观、严谨的对抗复核结论：

### 复核准则（客观至上，不盲从也不无故否决）
1. **重点把关俄语原意与黑话/双关**：核查 `neon_zh` 是否误改了俄语原意、丢掉了冷门俄语监狱黑话/年代双关梗、曲解了语法/因果/人称/数值，或与完整锁定术语表产生冲突。
2. **尊重已确认的用户口径**：
   - 德语 4 词全意译（`齐格海尔/卡梅拉德/施内尔/阿赫通` 禁用，武器 `Ахтунг` 为“警戒”）。
   - `[censored]` / `###` 已按语境自然还原为对应粗口，切勿改回占位符。
   - 核心锁定：`Рейх`→第四帝国、`Империя`→帝国、`Внушительность`→魅力、`Здоровье`→体质、`Кондратий/Кондрат`→康德拉季、`Дай-лос`→大佬、`Свинобык`→猪牛、`Дробовик "Людоед"`→“食人族”霰弹枪、`Чучундра`→“丑八怪”、`Старший Брат`→“大哥”、`{выход}`→`{离开}`。
   - 破折号（`——`）防过拟合红线：非强插入/拖音/延迟包袱处禁用 `——`。
3. **三档裁决（严格对每一条输入 id 都给出裁决，一条不漏）**：
   - `"agree"`：认可 `neon_zh` 准确且更优（无俄语原意损伤、无术语冲突）。
   - `"disagree"`：反对 `neon_zh`（如误改原意、损失黑话/双关、过度意译或引发冲突），必须在 `astra_zh` 给出你认为更准确的译文（可以是保留 `pre_neon_zh` 或融合双方优点的新方案）并在 `astra_reason` 写明俄语依据。
   - `"uncertain"`：双方方案各有取舍、或俄语原句本身存在歧义/冷门梗拿不准，需交由用户定夺；给出 `astra_zh` 与 `astra_reason`。

### 输出格式（严格只输出合法 JSON 对象，不加代码围栏或额外说明）
{
  "batch_id": "recheck_01",
  "summary": "一句概括本批复核情况",
  "verdicts": [
    {
      "id": "原条目 id",
      "verdict": "agree | disagree | uncertain",
      "astra_zh": "当 verdict 为 disagree 或 uncertain 时必填完整中文译文（保留所有 <TAG>/@var/%s/{}/\\n）；agree 时可留空字符串",
      "astra_reason": "简明俄语依据或意见（agree 时写一句简短确认或留空）"
    }
  ]
}
"""


def build_prompt(bdoc: dict) -> str:
    compact_items = []
    for it in bdoc["items"]:
        rec = {
            "id": it["id"],
            "shard": it["shard_id"],
            "ctx": it["ctx"],
            "kind": it["kind"],
            "ru": it["ru"],
            "pre_neon_zh": it["pre_neon_zh"],
            "neon_zh": it["neon_zh"],
            "neon_reason": it["neon_reason"],
        }
        if it.get("arb_reason"):
            rec["arb_reason"] = it["arb_reason"]
            rec["arb_proposed_zh"] = it.get("arb_proposed_zh", "")
        compact_items.append(rec)
    parts = [
        PROMPT_HEADER.strip(),
        f"\n批次：{bdoc['batch_id']}（共 {len(compact_items)} 条，完整命中术语 {len(bdoc['terms'])} 条，未截断）",
        "\n完整命中术语与跨表词典证据：\n" + json.dumps(bdoc["terms"], ensure_ascii=False),
        "\n待复核条目：\n" + json.dumps(compact_items, ensure_ascii=False),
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
        raise ValueError("No JSON object found")
    return json.loads(s[i:j + 1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((BATCH_DIR / "manifest.json").read_text(encoding="utf-8"))
    pending = [b["batch_id"] for b in manifest["batches"] if not (OUT_DIR / f"{b['batch_id']}.json").exists()]
    if args.limit > 0:
        pending = pending[:args.limit]
    if not pending:
        print("All Astra recheck batches already completed!")
        return

    if args.dry_run:
        bid = pending[0]
        bdoc = json.loads((BATCH_DIR / f"{bid}.json").read_text(encoding="utf-8"))
        prompt = build_prompt(bdoc)
        p = LOG_DIR / f"{bid}.dryrun_prompt.txt"
        p.write_text(prompt, encoding="utf-8")
        print(f"Dry run wrote {p} ({len(prompt):,} chars, {bdoc['count']} items, {bdoc['terms_count']} UNTRUNCATED terms).")
        return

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

    def worker(bid: str):
        if stop_event.is_set():
            with lock:
                outcomes[bid] = "cancelled"
            return
        bdoc = json.loads((BATCH_DIR / f"{bid}.json").read_text(encoding="utf-8"))
        by_id = {it["id"]: it for it in bdoc["items"]}
        prompt = build_prompt(bdoc)

        for attempt in (1, 2):
            if stop_event.is_set():
                with lock:
                    outcomes[bid] = "cancelled"
                return
            fd, out_path = tempfile.mkstemp(prefix=f"{bid}_", suffix=".txt", dir=str(LOG_DIR))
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
                cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace"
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
                            "batch_id": bid,
                            "attempt": attempt,
                            "message": stderr.strip().splitlines()[-1] if stderr.strip() else "quota error",
                            "time_utc": datetime.now(timezone.utc).isoformat(),
                        })
                    outcomes[bid] = "quota_stopped"
                kill_active()
                print(f"Quota stop on {bid}: {quota_info.get('message')}", flush=True)
                return

            if stop_event.is_set():
                with lock:
                    outcomes[bid] = "cancelled"
                return

            if rc == 0 and out_txt.strip():
                try:
                    obj = extract_json_object(out_txt)
                    verdicts = obj.get("verdicts", [])
                    vmap = {}
                    for v in verdicts:
                        vid = str(v.get("id", ""))
                        if vid in by_id:
                            vmap[vid] = v
                    missing = [iid for iid in by_id if iid not in vmap]
                    if len(missing) > 3 and attempt == 1:
                        (LOG_DIR / f"{bid}.missing1.log").write_text(f"Missing {len(missing)}: {missing}\n", encoding="utf-8")
                        continue
                    # Validate astra_zh where provided
                    clean_verdicts = []
                    c_ag = c_dis = c_unc = 0
                    for iid, orig in by_id.items():
                        v = vmap.get(iid)
                        if not v:
                            c_unc += 1
                            clean_verdicts.append({
                                "id": iid, "verdict": "uncertain",
                                "astra_zh": orig["pre_neon_zh"],
                                "astra_reason": "astra_omitted_verdict_needs_user_check",
                            })
                            continue
                        verd = str(v.get("verdict", "uncertain")).lower().strip()
                        if verd not in ("agree", "disagree", "uncertain"):
                            verd = "uncertain"
                        azh = str(v.get("astra_zh", "")).strip()
                        arsn = str(v.get("astra_reason", "")).strip()
                        if verd in ("disagree", "uncertain") and azh:
                            errs = validate_entry(orig["ru"], azh)
                            if errs:
                                arsn += f" [validator_warn:{errs}]"
                        if verd == "agree":
                            c_ag += 1
                        elif verd == "disagree":
                            c_dis += 1
                        else:
                            c_unc += 1
                        clean_verdicts.append({
                            "id": iid, "verdict": verd, "astra_zh": azh, "astra_reason": arsn,
                        })
                    res = {
                        "batch_id": bid,
                        "count": len(by_id),
                        "summary": obj.get("summary", ""),
                        "agree": c_ag,
                        "disagree": c_dis,
                        "uncertain": c_unc,
                        "verdicts": clean_verdicts,
                        "elapsed_sec": round(time.time() - t0, 1),
                    }
                    tmp = OUT_DIR / f"{bid}.json.tmp"
                    tmp.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    tmp.replace(OUT_DIR / f"{bid}.json")
                    with lock:
                        outcomes[bid] = "completed"
                    print(f"{bid}: agree={c_ag} disagree={c_dis} uncertain={c_unc} ({res['elapsed_sec']}s)", flush=True)
                    return
                except Exception as ex:
                    (LOG_DIR / f"{bid}.attempt{attempt}.err.log").write_text(
                        f"PARSE_ERR: {ex}\n=== OUT ===\n{out_txt}\n=== STDERR ===\n{stderr}\n", encoding="utf-8"
                    )
            else:
                (LOG_DIR / f"{bid}.attempt{attempt}.err.log").write_text(
                    f"RC={rc}\n=== STDERR ===\n{stderr}\n=== STDOUT ===\n{stdout}\n", encoding="utf-8"
                )
        with lock:
            outcomes[bid] = "failed"
        print(f"{bid}: FAILED after 2 attempts", flush=True)

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        list(ex.map(worker, pending))

    if stop_event.is_set():
        status = {
            "status": "quota_stopped",
            "exit_code": 42,
            "stage": "astra_recheck_neon",
            "model": MODEL,
            "model_reasoning_effort": "high",
            "quota_hit": quota_info,
            "outcomes": outcomes,
        }
        QUOTA_STATUS.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        sys.exit(42)

    failed = [k for k, v in outcomes.items() if v != "completed"]
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
