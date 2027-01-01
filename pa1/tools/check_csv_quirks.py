import os, re, json

root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'orig_ru', 'files')
bs_q = []
for fn in sorted(os.listdir(root)):
    if not fn.lower().endswith(".csv"):
        continue
    raw = open(os.path.join(root, fn), "rb").read().decode("cp1251", "replace")
    needle = '\\"'
    if needle in raw:
        lines = [l for l in raw.splitlines() if needle in l]
        bs_q.append((fn, len(lines), lines[0][:110]))
print(f"Files with backslash-quote: {len(bs_q)}")
for fn, cnt, s in bs_q[:20]:
    print(f"  {fn:<38} ({cnt:>2} lines) {s!r}")

# Check double-quote escaping style in Russian CSVs
dq_files = 0
for fn in sorted(os.listdir(root)):
    if not fn.lower().endswith(".csv"):
        continue
    raw = open(os.path.join(root, fn), "rb").read().decode("cp1251", "replace")
    if '""' in raw:
        dq_files += 1
print(f"Files with RFC-4180 double-double-quote (\"\"): {dq_files}")

# Check Кройцвайзбург mentions
with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'l10n', 'extracted', 'dialogues.json'), encoding="utf-8") as f:
    dlgs = json.load(f)
hits = []
for d in dlgs:
    for e in d["entries"]:
        if "кройцвайз" in e["ru"].lower() and "крест" in e["ru"].lower():
            hits.append((d["file"], e["ru"][:120]))
print(f"Кройцвайзбург + крест hits: {len(hits)}")
for h in hits[:5]:
    print(" ", h)
