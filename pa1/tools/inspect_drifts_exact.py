import os
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deep_drift_audit as dda

pairs = dda.collect_all_pairs()

print("=== 1. CHECK FOR GLOSSARY SLASH/PAREN LEAKS ===")
leak_pats = ["（满大人）", "（翁甘）", "条子/治安警", "劳改犯/囚犯", "（野猪）"]
for lp in leak_pats:
    hits = [(lid, ru[:50], zh[:70]) for fn, lid, ru, zh in pairs if lp in zh]
    print(f"  '{lp}': {len(hits)} hits")
    for h in hits[:10]:
        print("   ", h)

print("\n=== 2. ALL 12 унган -> 巫毒祭司 HITS ===")
rx_u = re.compile(r"\bунган\w*", re.I)
for fn, lid, ru, zh in pairs:
    if rx_u.search(ru) and "翁甘" not in zh:
        print(f"  {lid}: RU={ru[:75]!r} -> ZH={zh[:75]!r}")

print("\n=== 3. ALL Дай-лос HITS ===")
rx_d = re.compile(r"дай[-\s]?лос", re.I)
for fn, lid, ru, zh in pairs:
    if rx_d.search(ru):
        print(f"  {lid}: RU={ru[:75]!r} -> ZH={zh[:75]!r}")

print("\n=== 4. CHECK boar_the_gay.csv:1 & Упырь ===")
for fn, lid, ru, zh in pairs:
    if lid.startswith("boar_the_gay.csv"):
        print(f"  {lid}: RU={ru!r}\n     ZH={zh!r}")

print("\n=== 5. CHECK Улица Грёз ALL 49 HITS ===")
rx_g = re.compile(r"улиц\w*\s+гр[ёе]з", re.I)
for fn, lid, ru, zh in pairs:
    if rx_g.search(ru) and "梦之街" not in zh:
        print(f"  {lid}: ZH_snippet={[m.group(0) for m in re.finditer(r'.{0,6}(?:梦想街|梦幻街|美梦街|梦街).{0,6}', zh)]}")

print("\n=== 6. CHECK Шнель & Абгимахт & Ахтунг ===")
for kw in ["шнель", "абгимахт", "ахтунг"]:
    rx = re.compile(kw, re.I)
    from collections import Counter
    c = Counter()
    for fn, lid, ru, zh in pairs:
        if rx.search(ru):
            c[zh[:30]] += 1
    print(f"  {kw}: {c.most_common(8)}")

print("\n=== 7. CHECK locations.csv vs dialogues/quests for ALL major location names ===")
loc_checks = [
    ("Оружейный завод", "兵工厂", ["武器厂", "军工厂", "枪械厂"]),
    ("Патронный завод", "弹药厂", ["子弹厂"]),
    ("Электростанция", "发电厂", ["电站", "发电站"]),
    ("Угольная шахта", "煤矿", ["煤井", "煤炭矿"]),
    ("Угольный карьер", "露天煤矿", ["采煤场", "煤矿坑"]),
    ("Белый район", "白人区", ["白区"]),
    ("Черный район", "黑人区", ["黑区"]),
    ("Желтый район", "黄人区", ["黄区", "唐人街"]),
    ("Пакгауз", "货栈", ["仓库", "货仓", "货运站"]),
    ("Мрачные горы", "阴森山脉", ["黑暗山脉", "幽暗山脉", "阴暗山脉", "暗黑山脉"]),
    ("Помойка", "垃圾场", ["垃圾堆", "废品场"]),
    ("Канализация", "下水道", ["排水沟"]),
]
for ru_loc, canon, alts in loc_checks:
    stem = ru_loc.lower()[:min(len(ru_loc), 10)]
    if "черн" in stem:
        pat = r"ч[её]рн\w*\s+район"
    elif "желт" in stem:
        pat = r"ж[её]лт\w*\s+район"
    elif "мрачн" in stem:
        pat = r"мрачн\w*\s+гор"
    else:
        pat = re.escape(ru_loc[:max(5, len(ru_loc)-2)])
    rx = re.compile(pat, re.I)
    tot, can, ac = 0, 0, Counter()
    for fn, lid, ru, zh in pairs:
        if rx.search(ru):
            tot += 1
            if canon in zh: can += 1
            else:
                for a in alts:
                    if a in zh: ac[a] += 1; break
    if ac:
        print(f"  {ru_loc:<18} total={tot:>3} canon({canon})={can:>3} alts={dict(ac)}")
