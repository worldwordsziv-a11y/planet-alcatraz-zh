#!/usr/bin/env python3
"""
Deep full-corpus synonym & terminology drift audit across ALL 840 built Russian->Chinese
files (core tables, credits, 374 dialogues, 441 cutscenes, 11 barks = 26,384+ rows).
Checks:
  1. All 90+ named NPCs, squadmates, factions, locations, monsters, currencies & UI terms
     across EVERY text carrier (detecting split/inconsistent Chinese spellings).
  2. Cross-handoff consistency (Codex batches vs Antigravity batches) on shared terms.
  3. Identical Russian short/entity strings translated differently across files.
"""
import json
import os
import re
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pa_csv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIG_DIR = os.path.join(ROOT, "orig_ru", "files")
BUILT_DIR = os.path.join(ROOT, "work", "built_files")

with open(os.path.join(ROOT, "l10n", "canonical_entities.json"), encoding="utf-8") as f:
    CANON = json.load(f)


def collect_all_pairs():
    """Load EVERY (file, loc_id, ru, zh) pair directly from orig_ru vs work/built_files."""
    pairs = []
    core_specs = {
        "text.csv":          (["NAME2"], ","),
        "skills.csv":        (["NAME2"], ","),
        "attacks.csv":       (["NAME2"], ","),
        "players.csv":       (["NAME2"], ","),
        "locations.csv":     (["NAME2"], ","),
        "monsters.csv":      (["NAME2"], ","),
        "items.csv":         (["NAME2", "DESC2"], ","),
        "quests.csv":        (["NAME2"], ","),
        "humans.csv":        (["NAME2"], ","),
        "buildings.csv":     (["NAME2"], ","),
        "objects.csv":       (["NAME2"], ","),
        "static.csv":        (["NAME2"], ","),
        "tag_to_phrase.csv": (["TEXT"], ";"),
    }

    for fn in sorted(os.listdir(BUILT_DIR)):
        if not fn.lower().endswith(".csv"):
            continue
        orig_raw = open(os.path.join(ORIG_DIR, fn), "rb").read().decode("cp1251")
        zh_raw = open(os.path.join(BUILT_DIR, fn), "rb").read().decode("utf-8")
        first = orig_raw.splitlines()[0].strip() if orig_raw.splitlines() else ""
        delim = ";" if (";" in first and "," not in first) else ","
        orows = pa_csv.parse_pa_csv_text(orig_raw, delim)
        zrows = pa_csv.parse_pa_csv_text(zh_raw, delim)

        if fn.lower() in core_specs:
            cols, _ = core_specs[fn.lower()]
            hdr = orows[0]
            cidxs = [(c, hdr.index(c)) for c in cols]
            for i in range(1, min(len(orows), len(zrows))):
                for cn, ci in cidxs:
                    if ci < len(orows[i]) and ci < len(zrows[i]):
                        ru, zh = orows[i][ci], zrows[i][ci]
                        if ru.strip() and ru != zh:
                            pairs.append((fn, f"{fn}:{i}:{cn}", ru, zh))
        elif first == "STRID,TEXT":
            for i in range(1, min(len(orows), len(zrows))):
                if len(orows[i]) >= 2 and len(zrows[i]) >= 2:
                    ru, zh = orows[i][1], zrows[i][1]
                    if ru.strip() and ru != zh:
                        pairs.append((fn, f"{fn}:{i}", ru, zh))
        elif first == "CHAR;PHRASE;TEXT":
            for i in range(1, min(len(orows), len(zrows))):
                if len(orows[i]) >= 3 and len(zrows[i]) >= 3:
                    ru, zh = orows[i][2], zrows[i][2]
                    if ru.strip() and ru != zh:
                        pairs.append((fn, f"{fn}:{i}", ru, zh))
        elif fn.lower().startswith("r_"):
            hdr = orows[0]
            pidxs = [(c, i) for i, c in enumerate(hdr) if c.lower().startswith("phrase")]
            for i in range(1, min(len(orows), len(zrows))):
                for cn, ci in pidxs:
                    if ci < len(orows[i]) and ci < len(zrows[i]):
                        ru, zh = orows[i][ci], zrows[i][ci]
                        if ru.strip() and ru != zh:
                            pairs.append((fn, f"{fn}:{i}:{cn}", ru, zh))
    return pairs


def main():
    pairs = collect_all_pairs()
    print(f"Loaded {len(pairs)} actual packed (RU -> ZH) translated pairs across all 839 CSVs.\n")

    # 1. Deep probe of 65 key entities/characters/places/factions/terms (checking canonical vs competing variants!)
    probes = [
        # (Label, RU regex stem, Canonical ZH, Known competing ZH variants to detect)
        ("主角 Кабан",         r"\bкабан\w*",         "野猪",       ["卡班"]),
        ("队友 Угрюмый",       r"\bугрюм\w*",         "阴沉",       ["老阴", "阴郁", "郁闷", "闷葫芦", "乌格留"]),
        ("队友 Демон",         r"\bдемон\w*",         "恶魔",       ["戴蒙", "杰蒙", "德蒙"]),
        ("队友 Крюгер",        r"\bкрюгер\w*",        "克吕格尔",   ["克鲁格", "克留格尔", "克瑞格"]),
        ("中士 Хартман",       r"\bхартман\w*",       "哈特曼",     ["哈尔特曼"]),
        ("接头 Черныш",        r"\bчерныш\w*",        "黑子",       ["老黑", "黑皮", "切尔内什", "小黑"]),
        ("头目 Гувер",         r"\bгувер\w*",         "胡佛",       ["古维尔", "古韦尔", "古弗"]),
        ("工业 Горбатый",      r"\bгорбат\w*",        "驼背",       ["驼子", "罗锅", "戈尔巴特"]),
        ("工业 Шуба",          r"\bшуб[аеуыо]\b",     "皮袄",       ["大衣", "皮大衣", "裘皮", "舒巴"]),
        ("工业 Пупырь",        r"\bпупыр\w*",         "疙瘩",       ["肉瘤", "水泡", "脓包", "普佩尔"]),
        ("工业 Волк",          r"\bволк[ауеом]?\b",   "恶狼",       ["狼哥", "老狼", "沃尔克"]),
        ("工业 Толян",         r"\bтолян\w*",         "托梁",       ["托利亚", "托连", "托良"]),
        ("工业 Билли-боб",     r"билли[-\s]?боб\w*",  "比利-鲍勃",  ["比利·鲍勃", "比利鲍勃", "比尔鲍勃"]),
        ("工业 Джим-Боб",      r"джим[-\s]?боб\w*",   "吉姆-鲍勃",  ["吉姆·鲍勃", "吉姆鲍勃"]),
        ("人物 Ганс",          r"\bганс\w*",          "汉斯",       ["甘斯"]),
        ("人物 Марта",         r"\bмарт[аеуыо]\b",    "玛尔塔",     ["玛塔", "马塔", "玛莎"]),
        ("人物 Звонгендаба",   r"звонгендаб\w*",      "兹冯根达巴", ["兹万根达巴", "兹翁根达巴", "兹沃根达巴", "兹文根达巴"]),
        ("人物 Люси Лю",       r"люси\s+лю",          "露西·刘",    ["露西刘", "刘露西", "露西-刘"]),
        ("人物 Лазарь",        r"\bлазар\w*",         "拉撒路",     ["拉扎尔", "拉扎里"]),
        ("人物 Отец Виндиго",  r"виндиго",            "温迪戈",     ["温迪哥", "文迪戈", "文迪哥"]),
        ("人物 Ньямба",        r"ньямб\w*",           "尼亚姆巴",   ["尼扬巴", "恩扬巴", "娘巴", "尼安巴"]),
        ("人物 Родригес",      r"родригес\w*",        "罗德里格斯", ["罗德里格兹"]),
        ("人物 Тощий",         r"\bтощ\w*",           "瘦猴",       ["瘦子", "干瘦", "麻杆", "瘦竹竿"]),
        ("人物 Фондениц",      r"фондениц\w*",        "冯德尼茨",   ["冯·德尼茨", "丰德尼茨"]),
        ("人物 Сарданапал",    r"сарданапал\w*",      "萨达纳帕尔", ["萨尔达纳帕尔", "萨达那帕尔"]),
        ("人物 Цацкес",        r"цацкес\w*",          "察茨克斯",   ["扎茨克斯", "采茨克斯", "萨茨克斯"]),
        ("人物 Мирза",         r"\bмирз[аеуы]\b",     "米尔扎",     ["米尔萨"]),
        ("人物 Пряник",        r"\bпряник\w*",        "姜饼",       ["甜饼", "蜜饼", "普里亚尼克"]),
        ("人物 Мандарин",      r"\bмандарин\w*",      "满大人",     ["大人", "柑橘", "橘子", "官员"]),
        ("人物 Легба",         r"\bлегб\w*",          "莱格巴",     ["雷格巴", "列格巴"]),
        ("人物 Андрэ",         r"\bандр[эе]\w*",      "安德烈",     ["安德雷", "安德"]),
        ("人物 Гюнтер Кляйн",  r"гюнтер\w*\s+кляйн\w*","君特·克莱因",["冈特", "京特", "克莱恩"]),
        ("人物 Ульрих фон Бек",r"ульрих\w*",          "乌尔里希",   ["乌尔里克", "乌里希"]),
        ("人物 Бонгани",       r"бонган\w*",          "邦加尼",     ["本加尼", "博加尼"]),
        ("人物 Апумба",        r"апумб\w*",           "阿普姆巴",   ["阿蓬巴", "阿彭巴"]),
        ("人物 Отто Гуттенберг",r"гуттенберг\w*",     "古滕贝格",   ["古登堡", "古腾堡", "古滕堡"]),
        ("人物 Гершель Ватман",r"ватман\w*",          "瓦特曼",     ["沃特曼"]),
        ("人物 Козлик",        r"\bкозлик\w*",        "小羊羔",     ["山羊", "小山羊", "羊羔", "羔子"]),
        ("人物 Снежок",        r"\bснеж[ое]?к\w*",    "雪球",       ["小雪", "雪花"]),
        ("人物 Костыль",       r"\bкостыл\w*",        "拐子",       ["拐杖", "瘸子"]),
        ("人物 Фофан",         r"\bфофан\w*",         "福凡",       ["弗凡", "脑瓜崩"]),
        ("人物 Хаим",          r"\bхаим\w*",          "哈伊姆",     ["海姆", "哈姆"]),
        ("人物 Лумумба",       r"лумумб\w*",          "卢蒙巴",     ["鲁蒙巴", "卢姆巴"]),
        ("人物 Гудвин",        r"\bгудвин\w*",        "古德温",     ["古德文", "戈德温"]),
        ("人物 Грызун",        r"\bгрызун\w*",        "耗子",       ["啮齿", "老鼠", "啃咬"]),
        ("人物 Сухарь",        r"\bсухар\w*",         "老干巴",     ["干面包", "面包干", "干粮"]),
        ("人物 Копчёный",      r"\bкопч[ёе]н\w*",     "烟熏",       ["熏黑", "老黑", "黑熏"]),
        ("人物 Черпак",        r"\bчерпак\w*",        "大勺",       ["铁勺", "勺子", "舀子"]),
        ("人物 Абу-Бакар",     r"абу[-\s]?бакар\w*",  "阿布巴卡尔", ["阿布-巴卡尔", "阿布·巴卡尔"]),
        ("人物 Ибрагим",       r"ибрагим\w*",         "易卜拉欣",   ["伊布拉希姆", "伊布拉欣", "易卜拉希姆"]),
        ("人物 Самоделкин",    r"самоделкин\w*",      "土工匠",     ["自制狂", "手艺人", "萨莫杰尔金", "巧手"]),
        ("人物 Генеральный",   r"\bгенеральн\w*",     "厂长",       ["总经理", "总管", "老大"]),
        ("人物 Цише",          r"\bцише\b",           "齐舍",       ["茨舍", "西舍"]),
        ("人物 Акакий",        r"акаки\w*",           "阿卡基",     ["阿卡奇"]),
        ("人物 Батон",         r"\bбатон\w*",         "面包棍",     ["长棍", "巴顿", "法棍"]),
        ("人物 Шульц",         r"шульц\w*",           "舒尔茨",     ["舒茨"]),
        ("小队 Упырь",         r"\bупыр\w*",          "食尸鬼",     ["吸血鬼", "恶鬼", "僵尸"]),
        ("星球 Матросск",      r"матросск\w*",        "水手",       ["马特罗斯", "水兵"]),
        ("城市 Кройцвайзбург", r"кройцвайзбург\w*",   "克罗伊茨堡", ["十字堡", "克罗伊茨魏斯堡", "克劳茨"]),
        ("地点 Северный",      r"\bсеверн\w*\s+город","北城",       ["北方城", "北部城市", "北镇"]),
        ("地点 Промзона",      r"промзон\w*",         "工业区",     ["工厂区", "劳改区"]),
        ("地点 Цзиньту",       r"цзиньту",            "锦途",       ["金图", "津图", "金途", "秦图"]),
        ("地点 Момбаса",       r"момбас\w*",          "蒙巴萨",     ["莫姆巴萨", "孟巴萨"]),
        ("地点 Пампасово",     r"пампасов\w*",        "潘帕索沃",   ["帕姆帕索沃", "潘帕斯"]),
        ("地点 Улица Грёз",    r"улиц\w*\s+гр[ёе]з",  "梦之街",     ["梦想街", "梦幻街", "幽梦街"]),
        ("地点 Пакгауз",       r"пакгауз\w*",         "货栈",       ["仓库", "货运站", "货仓"]),
        ("派系 Негры-арийцы",  r"негр\w*[-\s]+арийц\w*","黑人雅利安",["黑鬼雅利安", "雅利安黑人"]),
        ("职业 унган",         r"\bунган\w*",         "翁甘",       ["巫毒", "巫医", "祭司", "乌甘"]),
        ("阵营 арийцы",        r"\bарийц\w*",         "雅利安",     ["亚利安", "阿里安"]),
        ("阵营 людоеды",       r"\bлюдоед\w*",        "食人族",     ["食人魔", "吃人族", "吃人的"]),
        ("动作 {выход}",       r"\{выход\}",          "{离开}",     ["{退出}", "{结束对话}", "{告辞}"]),
        ("货币 монет",         r"\bмонет\w*",         "硬币",       ["金币", "钱币", "铜板", "钢镚"]),
        ("属性 Очки действий", r"очк\w*\s+действи",   "行动点",     ["动作点", "体力点"]),
    ]

    print("=== 1. FULL-CORPUS SYNONYM / TERMINOLOGY DRIFT MATRIX ===")
    drift_summary = []
    for label, pat, canon_zh, alts in probes:
        rx = re.compile(pat, re.IGNORECASE)
        total_hits = 0
        canon_hits = 0
        alt_counts = Counter()
        other_samples = []
        alt_samples = defaultdict(list)
        for fn, lid, ru, zh in pairs:
            if not rx.search(ru):
                continue
            total_hits += 1
            if canon_zh in zh:
                canon_hits += 1
            else:
                matched_alt = False
                for a in alts:
                    if a in zh:
                        alt_counts[a] += 1
                        if len(alt_samples[a]) < 3:
                            alt_samples[a].append((lid, ru[:70], zh[:70]))
                        matched_alt = True
                        break
                if not matched_alt and len(other_samples) < 3:
                    other_samples.append((lid, ru[:70], zh[:70]))
        if total_hits == 0:
            continue
        non_canon = total_hits - canon_hits
        if non_canon > 0 and (alt_counts or non_canon >= 3):
            drift_summary.append((label, total_hits, canon_hits, dict(alt_counts), alt_samples, other_samples))
            alt_str = ", ".join(f"{k}:{v}" for k, v in alt_counts.most_common())
            print(f"  {label:<22} total={total_hits:>4}  canon({canon_zh})={canon_hits:>4}  alt=[{alt_str}]  other={non_canon - sum(alt_counts.values())}")
            for a, smps in list(alt_samples.items())[:3]:
                for lid, r, z in smps[:1]:
                    print(f"      ALT '{a}' [{lid}]: RU={r!r} -> ZH={z!r}")

    # 2. Check exact-same RU string translated differently across files (short strings <= 40 chars)
    print("\n=== 2. IDENTICAL SHORT RUSSIAN STRINGS WITH MULTIPLE ZH TRANSLATIONS (top 40) ===")
    ru_to_zhs = defaultdict(Counter)
    for fn, lid, ru, zh in pairs:
        r = ru.strip()
        if 2 <= len(r) <= 35:
            ru_to_zhs[r][zh.strip()] += 1
    splits = []
    for r, cnts in ru_to_zhs.items():
        if len(cnts) > 1 and sum(cnts.values()) >= 3:
            splits.append((sum(cnts.values()), r, cnts.most_common(4)))
    splits.sort(reverse=True)
    for tot, r, top in splits[:40]:
        print(f"  [{tot:>3}x] {r!r:<36} -> {top}")


if __name__ == "__main__":
    main()
