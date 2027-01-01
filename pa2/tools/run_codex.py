#!/usr/bin/env python3
"""
Unified Codex CLI runner for PlanetAlcatraz2-ZH.
Enforces exact model + reasoning effort, logs raw stdout/stderr,
and returns exit code 42 immediately on quota / credit exhaustion.
"""
import argparse
import os
import subprocess
import sys
import time

LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'work', 'codex_logs')
os.makedirs(LOG_DIR, exist_ok=True)

QUOTA_KEYWORDS = [
    "out of credits",
    "insufficient_quota",
    "usage limit",
    "quota exceeded",
    "rate limit",
    "rate_limit",
    "http 429",
    "status 429",
    "429 too many",
    "billing hard limit",
    "exceeded your current quota",
]


def is_quota_error(rc: int, stderr: str, stdout: str, out_txt: str) -> bool:
    if rc == 0 and (out_txt.strip() or stdout.strip()):
        # Still check tail of stderr for explicit credit errors
        tail = stderr[-2000:].lower()
        return any(k in tail for k in ["out of credits", "insufficient_quota", "usage limit", "quota exceeded"])
    blob = (stderr[-3000:] + "\n" + stdout[-1500:] + "\n" + out_txt[-1500:]).lower()
    return any(k in blob for k in QUOTA_KEYWORDS)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task-id", required=True)
    ap.add_argument("--model", required=True, choices=["gpt-6.2-sol", "gpt-6.3-astra"])
    ap.add_argument("--effort", required=True, choices=["low", "medium", "high"])
    ap.add_argument("--sandbox", default="workspace-write", choices=["read-only", "workspace-write", "danger-full-access"])
    ap.add_argument("--cwd", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument("--add-dir", action="append", default=[])
    ap.add_argument("--prompt-file", required=True)
    ap.add_argument("--timeout", type=int, default=600)
    args = ap.parse_args()

    with open(args.prompt_file, "r", encoding="utf-8") as f:
        prompt = f.read()

    out_path = os.path.join(LOG_DIR, f"{args.task_id}.last.txt")
    log_path = os.path.join(LOG_DIR, f"{args.task_id}.run.log")

    cmd = [
        "codex.cmd", "exec",
        "-m", args.model,
        "-c", f'model_reasoning_effort="{args.effort}"',
        "-s", args.sandbox,
        "-C", args.cwd,
        "--skip-git-repo-check",
        "--ephemeral",
        "-o", out_path,
    ]
    for d in args.add_dir:
        cmd.extend(["--add-dir", d])
    cmd.append("-")

    t0 = time.time()
    try:
        res = subprocess.run(
            cmd,
            input=prompt,
            text=True,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=args.timeout,
        )
    except subprocess.TimeoutExpired as ex:
        elapsed = time.time() - t0
        with open(log_path, "w", encoding="utf-8") as lf:
            lf.write(f"TIMEOUT after {elapsed:.1f}s\n{ex}\n")
        print(f"[CODEX TIMEOUT] task={args.task_id} elapsed={elapsed:.1f}s log={log_path}", file=sys.stderr)
        sys.exit(124)

    elapsed = time.time() - t0
    out_txt = ""
    if os.path.exists(out_path):
        with open(out_path, "r", encoding="utf-8", errors="replace") as f:
            out_txt = f.read()

    quota = is_quota_error(res.returncode, res.stderr, res.stdout, out_txt)
    with open(log_path, "w", encoding="utf-8") as lf:
        lf.write(f"TASK={args.task_id} MODEL={args.model} EFFORT={args.effort} RC={res.returncode} ELAPSED={elapsed:.1f}s QUOTA={quota}\n")
        lf.write("=== STDERR ===\n" + res.stderr + "\n")
        lf.write("=== STDOUT ===\n" + res.stdout + "\n")
        lf.write("=== LAST_MESSAGE ===\n" + out_txt + "\n")

    if quota:
        print(f"[CODEX QUOTA EXHAUSTED] task={args.task_id} rc={res.returncode} elapsed={elapsed:.1f}s", file=sys.stderr)
        print(res.stderr[-1000:], file=sys.stderr)
        sys.exit(42)

    print(f"[CODEX DONE] task={args.task_id} rc={res.returncode} elapsed={elapsed:.1f}s out_len={len(out_txt)}")
    if out_txt:
        print("=== LAST MESSAGE ===")
        print(out_txt)
    else:
        print("=== STDERR TAIL ===")
        print(res.stderr[-1500:])
    sys.exit(res.returncode)


if __name__ == "__main__":
    main()
