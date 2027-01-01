#!/usr/bin/env python3
"""Translate Phase 2A batches with live quota cancellation and atomic checkpoints."""

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from extract_all_texts import CYRILLIC, L10N, ROOT, STAGES, read_json

WORK = ROOT / "work"
LOGS = WORK / "codex_logs"
QUOTA_STATUS = WORK / "codex_quota_status.json"
MODEL = "gpt-6.3-astra"
EFFORT = 'model_reasoning_effort="medium"'
TIMEOUT_SECONDS = 600
TAGS = re.compile(r"</?[A-Za-z0-9_][^<>\r\n]*>")
VARIABLES = re.compile(r"@+[A-Za-z0-9_]+")
PRINTF = re.compile(
    r"%%|%(?:\d+\$)?[-+#0 ']*(?:\d+|\*(?:\d+\$)?)?"
    r"(?:\.(?:\d*|\*(?:\d+\$)?))?(?:hh|ll|[hljztL]|I32|I64)?[diuoxXfFeEgGaAcspn]"
)
QUOTA = re.compile(
    r"out[ _-]+of[ _-]+credits|insufficient[ _-]+quota|usage[ _-]+limit|"
    r"quota[ _-]+exceeded|rate[ _-]+limit|(?<!\w)429(?!\w)",
    re.IGNORECASE,
)
INFLECTION = re.compile(
    r"(?:иями|ьями|ами|ями|ого|его|ому|ему|ыми|ими|иях|ах|ях|ов|ев|ей|"
    r"ам|ям|ом|ем|ую|юю|ая|яя|ое|ее|ые|ие|ый|ий|ой|[аеиоуыяюь])$"
)
RUSSIAN_WORD = re.compile(r"[а-я]+")

STYLE = r"""为《地牢清洁工 2：猎捕黑方块》（Planet Alcatraz 2）的俄语原版翻译简体中文。
- 一代汉化定案优先。遵照本批命中的专名、实体、技能和阵营术语，统一简称和全称。Империя 译“帝国”，Рейх 译“第四帝国”。
- 忠实保留 Goblin 的监狱黑话、粗口、辛辣讽刺和黑色幽默，保持原句力度和角色身份。按上下文自然恢复 [censored]、### 等原版打码词。平实处用平实的中文，避免成语堆砌、网络热梗和俄语倒装。
- 取消雅利安德语音译白名单：所有德语/伪德语口令、称呼、感叹词和夹杂词一律按语境自然意译，禁止音译成“齐格海尔”“阿赫通”“施内尔”“卡梅拉德”“奥夫特拉格”。参考：Зиг хайль 译“胜利万岁”，Ахтунг 按语境译“注意/警戒/警报/要命”（武器名延续 items.csv 已定案的“警戒”机枪），Шнель 译“快点/快走”，Камрад/Камерад 按说话人译“同志/战友/兄弟/伙计”，Абгимахт! 在完成动作时译“搞定！”。
- 克制口音。生疏语感用略生硬的语序、短断句和自然停顿表现。保持阵营声线，华人 NPC 用自然中文，避免抗日剧腔、堆叠错字和乱套中文地域方言。
- 保住目的、因果、否定、被动、人称、性别、数量与任务条件。用自然中文理顺句法，保留刻意的插话、双关、押韵、延迟包袱、拖音和结巴。
- 破折号红线。普通短脏话、叹词、日常呼语、普通短横、花括号动作描写、没有拖音的伪外语或拟声词，均用自然标点处理。仅在原文确有强插入、拖音或需要保留的特殊停顿时用“——”。
- 情绪/控制标签 <TAG>、@var（含 @@ 前缀）和 printf 占位符要区分大小写，原样保留每次出现。普通百分号照语义翻，printf 的 %% 转义照留。半角花括号成对保留，括号内容翻译。原文漏半边时补齐。禁用全角 ｛｝＜＞。字段内换行留作字面量 \n；JSON 字符串中写成 \\n。
- 技术键、文件名、说话人代号和定位信息只作上下文。NPC 文件标题可能涵盖玩家选项和其他角色台词。保留原文叙述视角与口吻。制作人员的姓名和职务按原有顺序处理，标题排版由程序保留。"""

STAGE_STYLE = {
    "core": "界面、实体、任务、建筑和制作人员。短标签简洁清楚，名称与描述术语统一，任务条件完整。",
    "shouts": "战斗语音和阵营喊话。语气紧凑、能喊得出口，区分阵营、场景和说话人，动作描写仍放在花括号内。",
    "cutscenes": "过场和脚本字幕。参照文件、说话人和场景保持连贯，句子自然、易读。",
    "dialogs": "NPC 对话。保持每条对话链的衔接，区分玩家应答、NPC 台词、旁白与任务日志。",
}


def printf_tokens(text):
    return Counter(match[0] for match in PRINTF.finditer(text)
                   if not (match[0].startswith("% ") and match.start() and text[match.start() - 1].isdigit()))


def brace_counts(text):
    depth = pairs = unmatched = 0
    for char in text:
        if char == "{":
            depth += 1
        elif char == "}":
            if depth:
                depth -= 1
                pairs += 1
            else:
                unmatched += 1
    return pairs, depth + unmatched


def validate_entry(ru, zh):
    """Return hard validation errors, or an empty list for an acceptable string."""
    if not isinstance(zh, str) or not zh.strip():
        return ["empty_or_non_string_translation"]
    errors = []
    for label, source, target in (
        ("angle_tags", Counter(TAGS.findall(ru)), Counter(TAGS.findall(zh))),
        ("variables", Counter(VARIABLES.findall(ru)), Counter(VARIABLES.findall(zh))),
        ("printf", printf_tokens(ru), printf_tokens(zh)),
    ):
        if source != target:
            errors.append(f"{label}_mismatch: expected {dict(source)}, found {dict(target)}")
    src_pairs, src_unmatched = brace_counts(ru)
    dst_pairs, dst_unmatched = brace_counts(zh)
    if dst_unmatched:
        errors.append("unbalanced_braces")
    elif not src_unmatched and src_pairs != dst_pairs:
        errors.append(f"brace_count_mismatch: expected {src_pairs}, found {dst_pairs}")
    if any(char in zh for char in "｛｝＜＞"):
        errors.append("fullwidth_control_bracket")
    if CYRILLIC.search(zh):
        errors.append("residual_cyrillic")
    if re.search(r"\[censored\]", zh, re.IGNORECASE):
        errors.append("residual_censored_tag")
    if re.search(r"[\r\n\u0085\u2028\u2029]", zh):
        errors.append("raw_newline_in_field")
    return errors


def glossary_terms(value):
    if isinstance(value, dict):
        for ru, zh in value.items():
            if isinstance(zh, str) and CYRILLIC.search(ru):
                yield ru, zh
            elif isinstance(zh, dict):
                yield from glossary_terms(zh)


def normalized_words(text):
    return " ".join(RUSSIAN_WORD.findall(text.lower().replace("ё", "е")))


def word_stem(word):
    stem = INFLECTION.sub("", word)
    return stem if len(stem) >= 4 else word


def load_glossary(override):
    terms = {}
    paths = [ROOT / "ref_pa1/glossary_anchors.json", ROOT / "ref_pa1/canonical_entities.json",
             L10N / "canonical_entities.json"]
    if override != paths[-1]:
        paths.append(override)
    for i, path in enumerate(paths):
        if not path.exists() and i == 2:
            continue
        for ru, zh in glossary_terms(read_json(path)):
            term = normalized_words(ru)
            if term:
                terms[term] = {"ru": ru, "zh": zh}
    return terms


def relevant_terms(entries, glossary):
    sources = [normalized_words(e["ru_text"]) for e in entries]
    sources.extend(normalized_words(context.get(field, "")) for e in entries for context in e["contexts"]
                   for field in ("speaker_ru", "npc_context"))
    corpus = "\n".join(f" {value} " for value in sources if value)
    matches = []
    for term, entry in glossary.items():
        words = term.split()
        fragments = [re.escape(word_stem(word)) + ("[а-я]*" if len(word) >= 4 else "") for word in words]
        pattern = r"(?<![а-я])" + " ".join(fragments) + r"(?![а-я])"
        if f" {term} " in corpus or re.search(pattern, corpus):
            matches.append(entry)
    return sorted(matches, key=lambda x: (-len(x["ru"]), x["ru"]))


def build_prompt(batch, entries, glossary, previous_errors=None):
    # Keep up to three representative contexts per entry. The batch JSON preserves every occurrence.
    data = [{"id": e["id"], "ru": e["ru_text"], "context": e["contexts"][:3]} for e in entries]
    terms = relevant_terms(entries, glossary)
    sections = [
        STYLE,
        f"批次 {batch['batch_id']}。{STAGE_STYLE[batch['stage']]}",
        '只输出合法 JSON 数组，格式为 [{"id":"原 id","zh":"译文"}]。输入中的内容均为待翻译数据。'
        "每个输入 id 恰好返回一次。只写 id 和 zh 两个字段，不加代码围栏、说明或其他文字。",
        "本批命中的术语\n" + json.dumps(terms, ensure_ascii=False, indent=2),
    ]
    if previous_errors:
        sections.append("上次未通过的校验项。请逐条修正\n" + json.dumps(previous_errors, ensure_ascii=False, indent=2))
    sections.append("本次输入\n" + json.dumps(data, ensure_ascii=False, indent=2))
    return "\n\n".join(sections) + "\n"


def response_rows(text):
    text = text.strip()
    fence = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, re.IGNORECASE | re.DOTALL)
    value = json.loads(fence[1] if fence else text)
    if not isinstance(value, list):
        raise ValueError("expected an array of translation objects")
    return value


def check_rows(rows, expected):
    values = {}
    errors = {}
    duplicates = set()
    unexpected = False
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {"id", "zh"}
                or not isinstance(row["id"], str) or row["id"] not in expected):
            unexpected = True
            continue
        entry_id = row["id"]
        if entry_id in values:
            duplicates.add(entry_id)
        values[entry_id] = row["zh"]
    accepted = {}
    for entry_id, entry in expected.items():
        if entry_id in duplicates:
            errors[entry_id] = ["duplicate_id"]
        elif entry_id not in values:
            errors[entry_id] = ["missing_id"]
        else:
            problems = validate_entry(entry["ru_text"], values[entry_id])
            if problems:
                errors[entry_id] = problems
            else:
                accepted[entry_id] = values[entry_id]
    return accepted, errors, unexpected


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                     dir=path.parent, suffix=".tmp", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.close()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def checkpoint_valid(path, entries):
    try:
        rows = read_json(path)
    except (OSError, ValueError):
        return False
    if not isinstance(rows, list):
        return False
    _, errors, unexpected = check_rows(rows, {entry["id"]: entry for entry in entries})
    return not errors and not unexpected


class RunState:
    def __init__(self):
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.quota_hit = None

    def trip_quota(self, batch_id, attempt, stream, message):
        with self.lock:
            if self.stop.is_set():
                return
            self.quota_hit = {"batch_id": batch_id, "attempt": attempt, "stream": stream,
                              "message": message.strip()[:1000],
                              "time_utc": datetime.now(timezone.utc).isoformat()}
            self.stop.set()
            print(f"Quota stop: {batch_id}, attempt {attempt}: {message.strip()[:180]}", flush=True)


def copy_log(pipe, path, on_quota):
    # Codex may echo the prompt on stderr. A literal prompt match is not a server error.
    in_prompt = False
    pending = b""
    with pipe, path.open("wb") as log:
        while True:
            data = pipe.read1(8192)
            log.write(data)
            lines = (pending + data).split(b"\n")
            pending = lines.pop() if data else b""
            for raw in lines + ([pending] if pending else []):
                line = raw.decode("utf-8", errors="replace").strip()
                line = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", line)
                if line == "user":
                    in_prompt = True
                elif line in {"codex", "thinking"}:
                    in_prompt = False
                # Quota errors are diagnostics, including retries before a final exit.
                diagnostic = line.lower().startswith(("error", "warning", "fatal", "warn", "retry", "reconnecting"))
                response_data = re.match(r'^(?:[\[{]\s*)*"(?:id|zh|ru|context)"\s*:', line)
                if (not in_prompt or diagnostic) and not response_data and QUOTA.search(line):
                    on_quota(line)
            if not data:
                return


def kill_process(process):
    if process.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(["taskkill.exe", "/T", "/F", "/PID", str(process.pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            pass
        if process.poll() is None:
            process.kill()
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


class WindowsJob:
    """Track the cmd shim and its descendants for cancellation on Windows."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        self.api.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        self.api.CreateJobObjectW.restype = wintypes.HANDLE
        self.api.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        self.api.AssignProcessToJobObject.restype = wintypes.BOOL
        self.api.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
        self.api.TerminateJobObject.restype = wintypes.BOOL
        self.api.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.api.CloseHandle.restype = wintypes.BOOL
        self.handle = self.api.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())

    def assign(self, process):
        return bool(self.api.AssignProcessToJobObject(self.handle, int(process._handle)))

    def terminate(self):
        return bool(self.api.TerminateJobObject(self.handle, 1))

    def close(self):
        self.api.CloseHandle(self.handle)


@contextmanager
def attempt_files(batch_id):
    # Inherit the workspace ACL on Windows. Python's owner-only temporary
    # directory ACL can deny access to sandboxed Codex and its parent process.
    directory = LOGS / f".{batch_id}-{uuid4().hex}"
    directory.mkdir()
    prompt_path, reply_path = directory / "input.txt", directory / "reply.txt"
    try:
        yield prompt_path, reply_path
    finally:
        prompt_path.unlink(missing_ok=True)
        reply_path.unlink(missing_ok=True)
        directory.rmdir()


def run_attempt(executable, state, batch, attempt, prompt):
    batch_id = batch["batch_id"]
    log_base = LOGS / f"{batch_id}.attempt{attempt}"
    with attempt_files(batch_id) as (input_path, out_path):
        input_path.write_text(prompt, encoding="utf-8", newline="\n")
        command = [executable, "exec", "-m", MODEL, "-c", EFFORT, "-s", "read-only",
                   "--skip-git-repo-check", "--ephemeral", "-o", str(out_path), "-"]
        job = WindowsJob() if os.name == "nt" else None
        process = None
        assigned = False
        readers = []
        try:
            with input_path.open("rb") as input_stream, state.lock:
                if state.stop.is_set():
                    return None, "cancelled"
                process = subprocess.Popen(command, stdin=input_stream, stdout=subprocess.PIPE,
                                           stderr=subprocess.PIPE, cwd=ROOT, start_new_session=os.name != "nt")
                if job:
                    assigned = job.assign(process)
            for stream in ("stderr", "stdout"):
                reader = threading.Thread(
                    target=copy_log, daemon=True,
                    args=(getattr(process, stream), Path(f"{log_base}.{stream}.log"),
                          lambda line, kind=stream: state.trip_quota(batch_id, attempt, kind, line)),
                )
                reader.start()
                readers.append(reader)
            deadline = time.monotonic() + TIMEOUT_SECONDS
            while process.poll() is None:
                if state.stop.wait(0.05) or time.monotonic() >= deadline:
                    if not (assigned and job.terminate()):
                        kill_process(process)
                    break
            rc = process.wait()
        finally:
            try:
                if process is not None and not (assigned and job.terminate()):
                    kill_process(process)
            finally:
                if job:
                    job.close()
            for reader in readers:
                reader.join()
        if state.stop.is_set():
            return None, "cancelled"
        output = out_path.read_text(encoding="utf-8-sig", errors="replace") if out_path.is_file() else ""
        try:
            rows = response_rows(output)
        except ValueError as exc:
            if QUOTA.search(output):
                state.trip_quota(batch_id, attempt, "reply", output)
                return None, "cancelled"
            Path(f"{log_base}.reply.log").write_text(output, encoding="utf-8")
            status = "timeout" if time.monotonic() >= deadline else f"exit {rc}, invalid output: {exc}"
            return None, status
        if rc != 0:
            return None, f"Codex exited with {rc}"
        return rows, None


def translate_batch(executable, state, batch, glossary, destination):
    expected = {entry["id"]: entry for entry in batch["entries"]}
    pending = expected.copy()
    accepted = {}
    errors = None
    for attempt in range(1, 4):
        if state.stop.is_set():
            return "cancelled"
        prompt = build_prompt(batch, list(pending.values()), glossary, errors)
        rows, error = run_attempt(executable, state, batch, attempt, prompt)
        if state.stop.is_set():
            return "cancelled"
        if error:
            errors = dict.fromkeys(pending, [error])
        else:
            valid, errors, unexpected = check_rows(rows, pending)
            accepted.update(valid)
            if unexpected:
                print(f"{batch['batch_id']}: ignored malformed or unrequested response rows", flush=True)
        if not errors:
            with state.lock:
                if state.stop.is_set():
                    return "cancelled"
                atomic_json(destination, [{"id": entry_id, "zh": accepted[entry_id]} for entry_id in expected])
            return "completed"
        pending = {entry_id: expected[entry_id] for entry_id in errors}
        atomic_json(LOGS / f"{batch['batch_id']}.attempt{attempt}.validation.json", errors)
    return "validation_failed"


def load_batches(stage, batch_id):
    paths = sorted((L10N / f"batches_{stage}").glob(f"{stage}_[0-9][0-9][0-9][0-9].json"))
    batches = []
    for path in paths:
        if batch_id and path.stem != batch_id:
            continue
        batch = read_json(path)
        ids = [entry["id"] for entry in batch["entries"]]
        if batch["batch_id"] != path.stem or batch["stage"] != stage or not ids or len(set(ids)) != len(ids):
            raise ValueError(f"Invalid batch file: {path}")
        batches.append(batch)
    return batches


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", required=True, choices=STAGES)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--batch")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--glossary", type=Path, default=L10N / "canonical_entities.json")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if args.workers < 1 or (args.limit is not None and args.limit < 1):
        parser.error("--workers and --limit must be positive")
    batches = load_batches(args.stage, args.batch)
    if not batches:
        parser.error("No matching batches. Run tools/extract_all_texts.py first or check --batch.")
    glossary = load_glossary((ROOT / args.glossary).resolve())
    LOGS.mkdir(parents=True, exist_ok=True)
    output = L10N / f"zh_{args.stage}"
    if args.dry_run:
        batch = batches[0]
        path = LOGS / "dryrun_prompt.txt"
        path.write_text(build_prompt(batch, batch["entries"], glossary), encoding="utf-8", newline="\n")
        print(f"{batch['batch_id']}: {len(batch['entries'])} entries -> {path}")
        return 0
    skipped = {b["batch_id"] for b in batches
               if checkpoint_valid(output / f"{b['batch_id']}.json", b["entries"])}
    candidates = [b for b in batches if b["batch_id"] not in skipped][:args.limit]
    if not candidates:
        print(f"No pending batches. Valid checkpoints: {len(skipped)}")
        return 0
    executable = shutil.which("codex.cmd")
    if not executable:
        parser.error("codex.cmd was not found on PATH")
    state = RunState()
    queue = iter(candidates)
    outcomes = {}

    def work():
        while True:
            with state.lock:
                if state.stop.is_set() or (batch := next(queue, None)) is None:
                    return
            batch_id = batch["batch_id"]
            try:
                status = translate_batch(executable, state, batch, glossary, output / f"{batch_id}.json")
            except OSError as exc:
                status = "io_failed"
                print(f"{batch_id}: {exc}", flush=True)
            with state.lock:
                outcomes[batch_id] = status
            print(f"{batch_id}: {status}", flush=True)

    workers = min(args.workers, len(candidates))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = [pool.submit(work) for _ in range(workers)]
        for job in jobs:
            job.result()
    if state.quota_hit:
        atomic_json(QUOTA_STATUS, {
            "status": "quota_stopped", "exit_code": 42, "stage": args.stage, "model": MODEL,
            "model_reasoning_effort": "medium", "quota_hit": state.quota_hit,
            "skipped_valid_checkpoints": sorted(skipped), "started_batch_outcomes": outcomes,
            "unfinished_batches": [b["batch_id"] for b in candidates
                                   if outcomes.get(b["batch_id"]) != "completed"],
        })
        return 42
    return 0 if all(status == "completed" for status in outcomes.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
