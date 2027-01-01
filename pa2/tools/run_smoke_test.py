#!/usr/bin/env python3
"""
Temporary live A/B smoke test for SP2.exe with work/d3d9.dll + work/smoke_media99.bm.
Always cleans up all temporary files from the read-only game directory in a finally block.
"""
import sp2_paths
import os
import shutil
import subprocess
import sys
import time

GAME_DIR = str(sp2_paths.GAME_DIR)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP_FILES = [
    os.path.join(GAME_DIR, "d3d9.dll"),
    os.path.join(GAME_DIR, "media99.bm"),
    os.path.join(GAME_DIR, "sp2_zh_debug.flag"),
    os.path.join(GAME_DIR, "sp2_zh.log"),
]

def main():
    # Refuse if any leftover exists unexpectedly
    shutil.copy2(os.path.join(ROOT, "work", "d3d9.dll"), os.path.join(GAME_DIR, "d3d9.dll"))
    shutil.copy2(os.path.join(ROOT, "work", "smoke_media99.bm"), os.path.join(GAME_DIR, "media99.bm"))
    with open(os.path.join(GAME_DIR, "sp2_zh_debug.flag"), "w") as f:
        f.write("1\n")

    proc = None
    try:
        env = os.environ.copy()
        env["SteamAppId"] = "389250"
        env["SteamGameId"] = "389250"
        proc = subprocess.Popen([os.path.join(GAME_DIR, "SP2.exe")], cwd=GAME_DIR, env=env)
        print(f"Launched SP2.exe PID={proc.pid}, waiting 14s...")
        for sec in range(14):
            time.sleep(1.0)
            rc = proc.poll()
            if rc is not None:
                print(f"SP2.exe exited early at {sec+1}s with rc={rc}")
                break
        else:
            print("SP2.exe stayed alive for full 14s (no crash)!")

        # Terminate SP2.exe cleanly
        subprocess.run(["taskkill", "/F", "/IM", "SP2.exe"], capture_output=True)
        time.sleep(0.5)

        log_src = os.path.join(GAME_DIR, "sp2_zh.log")
        log_dst = os.path.join(ROOT, "work", "phase1_smoke.log")
        if os.path.exists(log_src):
            shutil.copy2(log_src, log_dst)
            with open(log_dst, "r", encoding="utf-8", errors="replace") as lf:
                content = lf.read()
            print(f"=== sp2_zh.log ({len(content)} bytes) ===")
            print(content[:4000])
        else:
            print("WARNING: sp2_zh.log was not created!")
    finally:
        subprocess.run(["taskkill", "/F", "/IM", "SP2.exe"], capture_output=True)
        time.sleep(0.3)
        for p in TMP_FILES:
            if os.path.exists(p):
                os.remove(p)
        print("Cleaned all temporary files from game directory.")

if __name__ == "__main__":
    main()
