import os
import json, subprocess, tempfile, os

# 1. Verify Codex gpt-6.3-astra low via subprocess (clean stdin EOF + -o output file)
with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as tf:
    out_path = tf.name

prompt = "Translate this Russian Goblin RPG line into gritty native Chinese (reply with ONLY the Chinese translation): Поррррежу, волкиии позоррррные!!!"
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
res = subprocess.run(cmd, input=prompt, text=True, capture_output=True, encoding="utf-8", errors="replace", timeout=90)
out_txt = open(out_path, encoding="utf-8", errors="replace").read().strip() if os.path.exists(out_path) else ""
if os.path.exists(out_path): os.remove(out_path)
print("CODEX RC:", res.returncode)
print("CODEX OUT:", repr(out_txt))
if res.returncode != 0:
    print("CODEX STDERR:", res.stderr[:800])

# 2. Inspect top 40 dialogue NPCs
with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'l10n', 'extracted', 'dialogues.json'), encoding="utf-8") as f:
    dlgs = json.load(f)
dlgs_s = sorted(dlgs, key=lambda d: -d["count"])
print("\n=== TOP 40 DIALOGUE NPCs ===")
for d in dlgs_s[:40]:
    desc = ""
    for e in d["entries"][:8]:
        if "{" in e["ru"]:
            desc = e["ru"][:90]
            break
    print(f"{d['npc_id']:<26} | {d['npc_name_ru']:<22} | {d['npc_sex']:1} | {d['count']:>3}L | {desc}")
