#!/usr/bin/env python3
"""
Strict Round 2 Final QA Verification across all 840 built text files + original Steam game dir.
Checks every P0/P1/P2 fix from Round 1 & Round 2, all 4 Codex gpt-6.3-astra (high) rulings,
German gibberish zero-residue, Reich-vs-Empire separation, brace balance, Cyrillic zero-leakage,
and 60+ confirmed drift terms across the full corpus.
"""
import pa_paths
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILT = os.path.join(ROOT, "work", "built_files")
ORIG = os.path.join(ROOT, "orig_ru", "files")
GAME_DIR = str(pa_paths.GAME_DIR)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import pa_csv

CYR_RE = re.compile(r"[А-Яа-яЁё]")
FAILS = []


def read_csv_rows(rel_path: str, base_dir=BUILT, enc="utf-8-sig", delim=None):
    p = os.path.join(base_dir, rel_path.replace("/", os.sep))
    raw = open(p, "rb").read().decode(enc)
    if delim is None:
        first_ln = raw.splitlines()[0] if raw else ""
        delim = ";" if (";" in first_ln and "," not in first_ln) else ","
    return pa_csv.parse_pa_csv_text(raw, delim)


def find_col(hdr, col_name):
    for i, h in enumerate(hdr):
        if h.strip().lower() == col_name.lower():
            return i
    if col_name.lower() == "phrase":
        for cand in ("text", "phrase", "rus", "name2"):
            for i, h in enumerate(hdr):
                if h.strip().lower() == cand:
                    return i
    raise ValueError(f"Column {col_name!r} not in header {hdr!r}")


def check_cell(rel_path: str, file_line: int, col_name: str, must_contain=None, must_not_contain=None):
    rows = read_csv_rows(rel_path)
    cidx = find_col(rows[0], col_name)
    val = rows[file_line - 1][cidx]
    ok = True
    if must_contain:
        for s in (must_contain if isinstance(must_contain, list) else [must_contain]):
            if s not in val:
                FAILS.append(f"[MISS] {rel_path}:{file_line}:{col_name} missing {s!r} | got={val!r}")
                ok = False
    if must_not_contain:
        for s in (must_not_contain if isinstance(must_not_contain, list) else [must_not_contain]):
            if s in val:
                FAILS.append(f"[FORBIDDEN] {rel_path}:{file_line}:{col_name} still has {s!r} | got={val!r}")
                ok = False
    if ok:
        print(f"  [OK] {rel_path}:{file_line}:{col_name} -> {val[:85]!r}")


print("=== 1. VERIFYING ROUND 1 + ROUND 2 P0/P1/P2 TARGET CELLS ===")
# Round 1 fixes
check_cell("r_cannibals.csv", 93, "fun3", must_not_contain=["А", "а", "О", "о"])
check_cell("upgrade_item_q_collection4.csv", 30, "phrase", must_contain=["“狂风”冲锋枪", "“飓风”步枪"])
check_cell("upgrade_item_q_collection4.csv", 41, "phrase", must_contain=["“狂风”冲锋枪", "“飓风”突击步枪"])
check_cell("guver.csv", 300, "phrase", must_contain="土工匠", must_not_contain="土工匠匠")
check_cell("text.csv", 239, "NAME2", must_contain="“魅力”", must_not_contain="“威慑力”")
check_cell("text.csv", 244, "NAME2", must_contain="“体质”", must_not_contain="“健康”")
# Round 2 P0 fixes
check_cell("items.csv", 94, "NAME2", must_contain="电磁轨道炮", must_not_contain="电磁电磁")
check_cell("items.csv", 106, "NAME2", must_contain="电磁轨道炮弹", must_not_contain="电磁电磁")
check_cell("text.csv", 146, "NAME2", must_contain="电磁轨道炮", must_not_contain="电磁电磁")
check_cell("lucyliu.csv", 30, "phrase", must_contain="他妈的", must_not_contain="{他妈的}")
check_cell("lucyliu.csv", 105, "phrase", must_contain="他妈的", must_not_contain="{他妈的}")
check_cell("spicecake.csv", 62, "phrase", must_contain="{指着黑人女子}")
check_cell("blackskin.csv", 44, "phrase", must_not_contain="！！！？")
check_cell("square.csv", 8, "phrase", must_contain="画食物的油画", must_not_contain="画吃的的")
check_cell("quests.csv", 449, "NAME2", must_contain="谢廖尼亚", must_not_contain="塞雷娜")
check_cell("quests.csv", 450, "NAME2", must_contain="烟屁股", must_not_contain="小牛犊")
check_cell("quests.csv", 470, "NAME2", must_contain="斜眼", must_not_contain="镰刀")
check_cell("items.csv", 381, "DESC2", must_contain="斜眼", must_not_contain="千把块")
check_cell("quests.csv", 471, "NAME2", must_contain="提成", must_not_contain="分一成")
check_cell("hans.csv", 157, "phrase", must_contain="号子", must_not_contain="窑子")
check_cell("r_s_yellow.csv", 42, "phrase1", must_contain="夫人，您受伤啦")
check_cell("video_ynorth_arest.csv", 15, "text", must_contain="王玉立", must_not_contain="王玉丽")
check_cell("text.csv", 281, "NAME2", must_contain="伤势严重", must_not_contain="身负重伤")
check_cell("text.csv", 291, "NAME2", must_contain="身负重伤")
check_cell("text.csv", 535, "NAME2", must_contain="拿手技能", must_not_contain="专长技能")
check_cell("text.csv", 595, "NAME2", must_contain="分配专长点", must_not_contain="分配能力点")
check_cell("text.csv", 510, "NAME2", must_contain="治安警决定", must_not_contain="条子决定")
check_cell("text.csv", 194, "NAME2", must_contain=" 号口径", must_not_contain="号径")
check_cell("items.csv", 147, "NAME2", must_contain="“歇菜”伏特加", must_not_contain="没戏")
check_cell("items.csv", 311, "NAME2", must_contain="“歇菜”伏特加", must_not_contain="没戏")
check_cell("tcatckes.csv", 62, "phrase", must_contain="液态变速箱", must_not_contain="传动液")
check_cell("ottoguttenberg.csv", 56, "phrase", must_contain="第四帝国的高速飞船")
check_cell("ottoguttenberg.csv", 53, "phrase", must_contain="第四帝国总理")
check_cell("test.csv", 2, "phrase", must_contain="帝国与银河第四帝国", must_not_contain="莱希")
check_cell("albertgunner.csv", 2, "phrase", must_contain="我的命令", must_not_contain="迈因")
check_cell("albertgunner.csv", 11, "phrase", must_contain="战友", must_not_contain=["尼希特", "卡梅拉德"])
check_cell("aryancent_q_white_sekretar.csv", 9, "phrase", must_contain="奥夫特拉格", must_not_contain="古滕塔格")
check_cell("aryancent_q_white_sekretar.csv", 32, "phrase", must_contain="奥夫拉格")
check_cell("aryancent_q_white_sekretar.csv", 24, "phrase", must_contain="第四帝国军官")
check_cell("fondenitc.csv", 23, "phrase", must_contain="___________")
check_cell("fondenitc.csv", 72, "phrase", must_contain="穿梭机正在", must_not_contain="飞机正在")
check_cell("chansingo.csv", 21, "phrase", must_contain="你运气很好", must_not_contain="大大的")
check_cell("chinsi.csv", 3, "phrase", must_contain="这不是小刀", must_not_contain="不系")
check_cell("gunterklein.csv", 64, "phrase", must_contain="我说，君特——操你妈七遍——克莱因")
check_cell("headlight.csv", 5, "phrase", must_contain="好让轨道上的人看不清", must_not_contain="省得轨道上")
check_cell("headlight.csv", 13, "phrase", must_contain="为的就是让这架飞机没法减速", must_not_contain="免得飞机没法减速")
check_cell("goodwin.csv", 24, "phrase", must_contain="独眼“巧克力”", must_not_contain="巧克力妞")

print("\n=== 2. FULL-CORPUS ZERO-TOLERANCE SCAN (839 CSVs + credits.txt) ===")
BANNED_TERMS = [
    # Round 1 banned drifts
    "孔德拉提", "康德拉特", "子弹厂", "航天飞机", "瓦利多尔", "薇姬", "王玉丽",
    "尤尼扬", "一条宏", "帕普拉", "勒格巴", "忍术大师", "管事的的眼睛", "文身",
    "黑人雅利安人", "卡麦拉德", "卡梅拉登", "土工匠匠", "大号暖水袋",
    # Round 2 P0/P1 banned regressions & drifts
    "电磁电磁", "{他妈的}", "画吃的的", "塞雷娜", "小牛犊", "抢了镰刀", "千把块",
    "申玉旺", "雅库扎桑", "花斑呕吐王", "斑点呕吐兽", "呕吐兽", "呕吐雷", "呕吐菇",
    "呕吐果", "呕吐草", "打酸怪", "酸溜溜草", "变蓝蘑菇", "青肿菇", "乌青菇",
    "极品毒菇", "大帽菇", "紧急深潜", "“速降”", "一条广", "艾斯曼", "金枪不倒",
    "瓦尔基里", "女武神之飞", "古滕贝格", "“蠢货”手枪", "“老鼠”冲锋枪零件",
    "圆胖子", "尤尤", "尤妮·严", "尤妮的手下", "卢文扬", "瓦赛·博", "彪吉",
    "老杰克逊", "柳普特克", "阿尔贝特·贡纳", "赫尔舍尔", "卢姆巴斯", "魔法安妮娅",
    "舍尔斯滕", "车灯的钥匙", "速效救心丸的钥匙", "丹多师傅", "姆贡戈", "类猩猩",
    "猩猩人", "迷幻草", "“实在”银行", "“浑眼”酒吧", "“婊子车”", "“中心”会所",
    "“大饭庄”", "“蒸汽机车”澡堂", "最后晚餐见证会", "党卫军少校", "rafi14专用",
    "“没戏”伏特加", "彻底玩完", "传动液", "装着传动装置的桶", "银河莱希",
    # Round 2 German gibberish zero-residue
    "迈因", "迈内", "达斯伊斯特", "奥夫·维德泽恩", "奥菲德泽因", "泽尔古特",
    "布拉泽", "尼希特", "奈因", "伊希宾", "维尔辛德", "温德舍恩", "德莱秒钟",
    "茨瓦伊", "古滕塔克", "丹克舍恩", "施普雷希", "阿拉姆", "卡默拉登",
    "阿勒斯", "阿布格马赫特", "施拉芬", "施魏因", "施瓦因", "救护瓦根",
    "卡普特", "弗罗伊莱因", "沙伊塞", "沙伊瑟", "希尔弗曼", "弗伦德们", "楚吕克",
    # Round 2 Chinese accent cleanup
    "大大的好", "大大的厚", "大大的狠", "大大滴错误", "不系小刀", "为森么", "介里", "快快地换",
    # Round 3 Codex 6.3-astra (high) final polish bans
    "中心楼", "“大中心”妓院", "“骚货车”", "元首的后宫", "忍者大师肯出大价钱",
    "再生仪", "再生舱", "陪我喝两杯，比特", "伊希可不晓得", "阿尔伯特又是弗劳",
    "丹克顺", "古滕塔格", "希尔费", "超级阿赫通", "施内勒", "一小瓶瓶",
    "松懈屁眼儿", "脱了两层皮", "多得跟泥巴似的", "欠我一条人情", "真家伙火车头",
    "第一个NPC看到第三个NPC",
    # Round 4 3-shard Codex 6.3-astra (high) bans
    "莱格巴·朱尼尔", "听着，朱尼尔", "千斤顶瓦莉卡", "“69”会所", "@northtown城",
    "抽一小份成", "五分大钱", "递上签名表", "艾内·克莱内", "那杜尔利希", "纳蒂尔利希",
    "“老鼠”自动步枪", "“剥皮者”", "红裤衩子", "第四帝国议会大厦二楼", "蒙特基",
    "还记得的嘛", "掉了个个儿", "大把滴钱", "奥托滴日记", "没系，我就系路过",
    "我跟你没话嗦", "赫歇尔", "“黄金蟒”商店", "重心偏移的大锤", "正宗帝国医疗包",
    "吃颗小柠檬", "库廷嘎斯克加拉布", "禁了他们进村", "康德拉季狂", "脑子离婚了",
    "摧毁穿梭机的防御工事", "是你的啊", "卢亚普塔递给你2000枚硬币", "大大有效",
    "对外侦察主管", "条子上的罪", "沙丁纳帕尔姆",
    # Round 5 4-shard Codex 6.3-astra (high) 100%-coverage bans
    "独眼巧克力妞", "省得轨道上看不清", "免得飞机没法减速", "泽尔古德",
    "蹦猪儿", "呼噜尤苏", "呜呼噜祖", "萨滕乌外塞", "施普雷兴齐多伊奇",
    "杜油斯皮克英格利什", "帕勒乌", "明白滴干活", "大大滴要紧", "俺的学问，大大地管用",
    "度过日", "全盘托出都告诉你了", "纯种热核弹", "公猪牛", "烟草香烟",
    "锯短猎枪", "翁甘手下", "阿米戈", "贾姆舍特", "糊了一油脸", "偏巧翁甘",
    "狂飙”自动步枪", "撒由那拉", "跟你嗦话", "跟你嗦嗦", "没什么好跟你嗦",
    "15000块硬币", "10000块硬币", "指条金玉良言", "良心大大地好", "把你当小受给办了",
    "蘑菇打酬", "白活啊，神医", "比现在小了足足三倍",
    # Round 6 4-shard Codex 6.3-astra (high) 100%-cutscenes & reflectors bans
    "汉德霍赫", "福尔韦茨", "舍伊瑟", "板载！", "谢尔斯坚", "自油色会万碎",
    "偶们", "冲粗去", "我系黑带", "童鞋……同志", "到底系什么人", "我的老盆友",
    "TAG_PHRASE_CALLSURVIVE_08", "TAG_PHRASE_CALLSURVIVE_09",
    "往稻草人身上洒", "脏屁股的德国猪", "脑瓜瓢", "脑瓜子打瓢了", "脑瓜子都打瓢了",
    "来针麻醉的", "来剂麻醉", "在屠咱们", "冲上船头", "杀上船头", "滚到船头去",
    "前往通往", "干什么的干活", "开溜的干活", "换阵地，快快的", "工业区这身囚服",
    "我们打败了，快派援兵", "老子捅烂你那对奶子", "老子捣烂你那对奶子",
    "老子捅穿你那对奶子", "老子顶烂你那对奶子", "老子捅爆你的奶子", "你俩奶子捅个对穿",
    # v1.1.3 full idiomatic cleanup of the 4 German loanwords
    "施内尔", "卡梅拉德", "阿赫通", "齐格海尔",
]

banned_hits = {t: [] for t in BANNED_TERMS}
cyr_hits = []
brace_hits = []
reich_bare_hits = []
total_csv = 0

for dirpath, _, filenames in os.walk(BUILT):
    for fn in sorted(filenames):
        fp = os.path.join(dirpath, fn)
        rel = os.path.relpath(fp, BUILT).replace("\\", "/")
        if fn.endswith(".txt"):
            txt = open(fp, "r", encoding="utf-8-sig").read()
            if CYR_RE.search(txt):
                cyr_hits.append((rel, 0, "txt", txt[:60]))
            for t in BANNED_TERMS:
                if t in txt:
                    banned_hits[t].append((rel, 0, "txt"))
            continue
        if not fn.endswith(".csv"):
            continue
        total_csv += 1
        rows = read_csv_rows(rel)
        orig_rows = read_csv_rows(rel, base_dir=ORIG, enc="cp1251")
        if not rows:
            continue
        hdr = rows[0]
        for r_i, row in enumerate(rows[1:], start=2):
            if fn == "items.csv" and (not row or not row[0].strip()):
                continue
            orig_row = orig_rows[r_i - 1] if r_i - 1 < len(orig_rows) else []
            for c_i, val in enumerate(row):
                col = hdr[c_i] if c_i < len(hdr) else f"c{c_i}"
                is_display = (
                    col.upper() in ("NAME2", "DESC2", "TEXT", "RUS")
                    or (fn.startswith("r_") and (col.lower().startswith("phrase") or col.lower().startswith("fun")))
                )
                if not is_display:
                    continue
                if CYR_RE.search(val):
                    cyr_hits.append((rel, r_i, col, val[:60]))
                if val.count("{") != val.count("}"):
                    brace_hits.append((rel, r_i, col, val[:70]))
                for t in BANNED_TERMS:
                    if t in val:
                        banned_hits[t].append((rel, r_i, col, val[:65]))
                # Verify zero bare 帝国 left when RU has Рейх and NOT Империя
                ru_val = orig_row[c_i] if c_i < len(orig_row) else ""
                if re.search(r"рейх", ru_val, re.I) and not re.search(r"импери", ru_val, re.I):
                    if re.search(r"(?<!第四)帝国", val):
                        reich_bare_hits.append((rel, r_i, col, val[:80]))

print(f"Scanned {total_csv} CSVs + credits.txt:")
print(f"  Cyrillic leaks in rendered columns : {len(cyr_hits)}")
print(f"  Unbalanced {{...}} braces            : {len(brace_hits)}")
print(f"  Bare '帝国' for RU 'Рейх'          : {len(reich_bare_hits)}")
for h in cyr_hits[:5]:
    FAILS.append(f"[CYRILLIC] {h}")
for h in brace_hits[:5]:
    FAILS.append(f"[BRACE] {h}")
for h in reich_bare_hits[:10]:
    FAILS.append(f"[REICH_BARE] {h}")
    print("   ! REICH_BARE:", h)

hit_terms = 0
for t, hits in banned_hits.items():
    if hits:
        hit_terms += 1
        print(f"  [HIT] {t!r}: {len(hits)}x, e.g. {hits[:2]}")
        FAILS.append(f"[BANNED] {t!r}: {len(hits)} hits")
print(f"  Zero-hit banned terms              : {len(BANNED_TERMS) - hit_terms}/{len(BANNED_TERMS)}")

print("\n=== 3. VERIFY STEAM GAME DIR UNTOUCHED ===")
for suspect in ["d3d9.dll", "media99.bm", "pa_zh_debug.log"]:
    sp = os.path.join(GAME_DIR, suspect)
    if os.path.exists(sp):
        FAILS.append(f"[DIRTY_GAME_DIR] {sp}")
    else:
        print(f"  [OK] Clean (absent): {suspect}")

print("\n=== FINAL VERDICT ===")
if FAILS:
    print(f"FAILED with {len(FAILS)} issue(s):")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
else:
    print("ALL ROUND 2 CHECKS PASSED 100%! ZERO FAILURES, ZERO CYRILLIC, ZERO BRACE ERRORS, ZERO BARE REICH, ZERO BANNED TERMS!")
