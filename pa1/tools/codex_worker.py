#!/usr/bin/env python3
"""
Codex gpt-6.3-astra (model_reasoning_effort="low") collaborative translation worker
with strict validation, raw stderr logging, rate-limit detection, and checkpointing.
"""
import json
import os
import re
import subprocess
import tempfile
import time
from collections import Counter

LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'work', 'codex_logs')
os.makedirs(LOG_DIR, exist_ok=True)

RE_ANGLE = re.compile(r"<[A-Za-z0-9_]+>")
RE_ATVAR = re.compile(r"@[A-Za-z0-9_]+")
RE_PCT   = re.compile(r"%(?:\d+\$)?[-+#0 ]*(?:\d+|\*)?(?:\.(?:\d+|\*))?[hlL]?[diuoxXfFeEgGaAcspn%]")


def validate_entry(ru: str, zh: str):
    """Return list of hard validation errors for a translated string."""
    errs = []
    if not zh or not zh.strip():
        return ["empty_translation"]

    # 1. Angle emotion tags (<crying>, <ATTENTION>, etc.) exact multiset match
    ru_tags = Counter(RE_ANGLE.findall(ru))
    zh_tags = Counter(RE_ANGLE.findall(zh))
    if ru_tags != zh_tags:
        errs.append(f"angle_tags_mismatch: ru={dict(ru_tags)} zh={dict(zh_tags)}")

    # 2. @variables exact multiset match
    ru_vars = Counter(RE_ATVAR.findall(ru))
    zh_vars = Counter(RE_ATVAR.findall(zh))
    if ru_vars != zh_vars:
        errs.append(f"atvar_mismatch: ru={dict(ru_vars)} zh={dict(zh_vars)}")

    # 3. printf format specifiers (only when present in source; ignore literal prose %)
    ru_pcts = [m for m in RE_PCT.findall(ru) if m != "%%"]
    if ru_pcts:
        zh_pcts = [m for m in RE_PCT.findall(zh) if m != "%%"]
        if Counter(ru_pcts) != Counter(zh_pcts):
            errs.append(f"printf_mismatch: ru={ru_pcts} zh={zh_pcts}")

    # 4. Brace balance { ... } matching source (ignore dev-typo {censored} in RU, and allow fixing unbalanced orphan '}' in RU)
    ru_nb = re.sub(r"\{censored\}", "", ru, flags=re.IGNORECASE)
    if ru_nb.count("{") == ru_nb.count("}"):
        if ru_nb.count("{") != zh.count("{") or ru_nb.count("}") != zh.count("}"):
            errs.append(f"brace_count_mismatch: ru=({ru_nb.count('{')},{ru_nb.count('}')}) zh=({zh.count('{')},{zh.count('}')})")
    else:
        # Source itself had broken brace (e.g. spicecake.csv:61 missing '{'); require ZH to be balanced!
        if zh.count("{") != zh.count("}"):
            errs.append(f"brace_unbalanced_zh: zh=({zh.count('{')},{zh.count('}')})")
    if "｛" in zh or "｝" in zh or "＜" in zh or "＞" in zh:
        errs.append("fullwidth_control_bracket")

    # 5. Residual [censored] or raw Cyrillic leakage (allow single stray char? no, zero Cyrillic!)
    if "[censored]" in zh.lower():
        errs.append("residual_censored_tag")
    cyr = [c for c in zh if "\u0400" <= c <= "\u04ff"]
    if cyr:
        errs.append(f"residual_cyrillic({len(cyr)}): {''.join(cyr[:10])}")

    # 6. No raw newline inside single-line CSV field (engine uses literal \n)
    if "\n" in zh or "\r" in zh:
        errs.append("raw_newline_in_field")

    return errs


def extract_json_array(text: str):
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    # Find outermost [ ... ]
    s = text.find("[")
    e = text.rfind("]")
    if s == -1 or e == -1 or e <= s:
        raise ValueError("No JSON array found in Codex output")
    return json.loads(text[s : e + 1])


def is_quota_or_rate_error(rc: int, stderr: str, out: str) -> bool:
    if rc == 0 and out.strip():
        return False
    # Inspect only tail of stderr + out (avoid matching prompt echoed at top of stderr)
    blob = (stderr[-2000:] + "\n" + out[-1000:]).lower()
    for kw in ["rate limit", "rate_limit", "http 429", "status 429", "429 too many", "insufficient_quota", "usage limit", "quota exceeded"]:
        if kw in blob:
            return True
    return False


def run_codex_batch(batch_id: str, prompt: str, expected_ids: list, ru_by_id: dict,
                    timeout_sec: int = 240, save_prompt: bool = False):
    """
    Invoke `codex exec -m gpt-6.3-astra -c model_reasoning_effort="low"` on one batch.
    Returns (ok, results_dict, errors_dict, meta_dict).
    """
    if save_prompt:
        with open(os.path.join(LOG_DIR, f"{batch_id}.prompt.txt"), "w", encoding="utf-8") as pf:
            pf.write(prompt)

    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as tf:
        out_path = tf.name

    cmd = [
        "codex.cmd", "exec",
        "-m", "gpt-6.3-astra",
        "-c", 'model_reasoning_effort="low"',
        "-s", "read-only",
        "--skip-git-repo-check",
        "--ephemeral",
        "-o", out_path,
        "-"
    ]

    t0 = time.time()
    try:
        res = subprocess.run(
            cmd,
            input=prompt,
            text=True,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
        )
    except subprocess.TimeoutExpired as ex:
        if os.path.exists(out_path):
            os.remove(out_path)
        err_log = os.path.join(LOG_DIR, f"{batch_id}.err.log")
        with open(err_log, "w", encoding="utf-8") as ef:
            ef.write(f"TIMEOUT after {timeout_sec}s\n{ex}\n")
        return False, {}, {"__batch__": [f"timeout_{timeout_sec}s"]}, {"rc": -1, "elapsed": time.time() - t0, "quota": False}

    elapsed = time.time() - t0
    out_txt = ""
    if os.path.exists(out_path):
        with open(out_path, encoding="utf-8", errors="replace") as f:
            out_txt = f.read().strip()
        os.remove(out_path)

    quota_hit = is_quota_or_rate_error(res.returncode, res.stderr, out_txt)
    if res.returncode != 0 or quota_hit or not out_txt:
        err_log = os.path.join(LOG_DIR, f"{batch_id}.err.log")
        with open(err_log, "w", encoding="utf-8") as ef:
            ef.write(f"RC={res.returncode} ELAPSED={elapsed:.1f}s QUOTA={quota_hit}\n")
            ef.write("=== STDERR ===\n" + res.stderr + "\n")
            ef.write("=== STDOUT ===\n" + res.stdout + "\n")
            ef.write("=== OUT_FILE ===\n" + out_txt + "\n")
        return False, {}, {"__batch__": [f"codex_rc_{res.returncode}_quota_{quota_hit}"]}, {
            "rc": res.returncode, "elapsed": elapsed, "quota": quota_hit, "stderr_tail": res.stderr[-400:]
        }

    try:
        arr = extract_json_array(out_txt)
    except Exception as ex:
        err_log = os.path.join(LOG_DIR, f"{batch_id}.parse.log")
        with open(err_log, "w", encoding="utf-8") as ef:
            ef.write(f"PARSE_ERR: {ex}\n=== RAW OUT ===\n{out_txt}\n")
        return False, {}, {"__batch__": [f"json_parse_error: {ex}"]}, {"rc": 0, "elapsed": elapsed, "quota": False}

    results = {}
    errors = {}
    for item in arr:
        if not isinstance(item, dict) or "id" not in item or "zh" not in item:
            continue
        iid = str(item["id"])
        zh = str(item["zh"])
        # Auto-normalize accidental raw ASCII double quotes inside Chinese prose (never in tags)
        # Wait: only flag if still invalid; normalize straight quotes conservatively? Better leave raw for validator/post-pass
        results[iid] = zh

    for iid in expected_ids:
        if iid not in results:
            errors[iid] = ["missing_id"]
        else:
            e = validate_entry(ru_by_id[iid], results[iid])
            if e:
                errors[iid] = e

    return (len(errors) == 0), results, errors, {"rc": 0, "elapsed": elapsed, "quota": False}
