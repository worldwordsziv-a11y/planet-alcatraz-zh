import os
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pa_csv, deep_drift_audit as dda

ORIG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'orig_ru', 'files')
BUILT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'work', 'built_files')

# 1. Check ALL non-phrase columns in r_*.csv for ANY Cyrillic!
print("=== 1. CYRILLIC IN NON-PHRASE COLUMNS OF r_*.csv ===")
for fn in sorted(os.listdir(ORIG_DIR)):
    if not fn.lower().startswith("r_") or not fn.lower().endswith(".csv"):
        continue
    rows = pa_csv.parse_pa_csv_text(open(os.path.join(ORIG_DIR, fn), "rb").read().decode("cp1251"), ",")
    hdr = rows[0]
    for r_idx, r in enumerate(rows[1:], start=1):
        for c_idx, cell in enumerate(r):
            cname = hdr[c_idx] if c_idx < len(hdr) else f"c{c_idx}"
            if cname.lower().startswith("phrase"):
                continue
            if any("\u0400" <= ch <= "\u04ff" for ch in cell):
                print(f"  {fn}:{r_idx}:{cname} -> {cell!r}")

# 2. Check all occurrences of awkward '我的'+'verb' or '你的'+'verb' in built_files
pairs = dda.collect_all_pairs()
print("\n=== 2. AWKWARD '我的/你的' BROKEN-SYNTAX HITS ===")
rx_mt = re.compile(r"(?:我的(?:要|不|没|很|非常|知道|看见|听|说|讲|去|来|给|帮|找|买|卖|打|杀|活|死|赢|输|怕|想|觉得|喜欢|讨厌|劝|建议|告诉|问|拿|干|能|会|可以|应该|必须|已经|正在|一直|曾经|以后|现在|刚才)|你的(?:要|不|没|别|快|赶紧|去|来|给|帮|找|买|卖|打|杀|说|讲|听|看|拿|干|能|会|可以|应该|必须|最好|必须|已经|刚才|现在))")
mt_hits = []
for fn, lid, ru, zh in pairs:
    if rx_mt.search(zh):
        mt_hits.append((lid, rx_mt.findall(zh), zh[:90]))
print(f"Total awkward 我的/你的+verb hits: {len(mt_hits)}")
for h in mt_hits[:25]:
    print(" ", h)

# 3. Check aryancent_q_white_officer_zagovor.csv & conrabandist & albertgunner German transliterations
print("\n=== 3. ARYAN GERMAN TRANSLITERATIONS (officer_zagovor / conrabandist / albertgunner) ===")
rx_ger = re.compile(r"卡麦拉德|卡梅拉德|卡梅拉登|乌恩特|比特|那图尔利希|布鲁德|胜利万岁|齐格海尔")
for fn, lid, ru, zh in pairs:
    if rx_ger.search(zh):
        print(f"  [{lid}] {rx_ger.findall(zh)} | ZH={zh[:85]!r}")
