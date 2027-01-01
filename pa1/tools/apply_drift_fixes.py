#!/usr/bin/env python3
"""
Round 2 Comprehensive Post-Audit Drift, Style & Quality Unification.
Incorporates:
  - Round 1 + Round 2 Gemini Neon (High) critic findings (all P0/P1/P2 bugs & 45+ drift clusters)
  - Round 1 user decisions (A1-A4) & Round 2 Codex gpt-6.3-astra (high) rulings:
      1. Рейх -> 第四帝国 (never 莱希 or bare 帝国)
      2. Aryan German transliteration cleanup (30 files) with limited whitelist + sekretar exception
      3. Водка "Облом" -> “歇菜”伏特加; Казино "Счастливое очко" -> “幸运屁眼”赌场
      4. fondenitc.csv:23 underscores preserved; Chinese NPCs -> clipped syntax, zero 大大的/粤普/天津腔
Outputs l10n/manual_overrides.json strictly conditioned on RU source strings.
"""
import glob
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

with open(os.path.join(ROOT, "l10n", "core_zh", "all_core_flat.json"), encoding="utf-8") as f:
    core_zh = json.load(f)
with open(os.path.join(ROOT, "l10n", "extracted", "core_dedup.json"), encoding="utf-8") as f:
    core_dedup = json.load(f)
with open(os.path.join(ROOT, "l10n", "r2_handcrafted_rewrites.json"), encoding="utf-8") as f:
    r2_hand = json.load(f)
with open(os.path.join(ROOT, "l10n", "r4_polish_overrides.json"), encoding="utf-8") as f:
    r4_pol = json.load(f)
with open(os.path.join(ROOT, "l10n", "r5_polish_overrides.json"), encoding="utf-8") as f:
    r5_pol = json.load(f)
with open(os.path.join(ROOT, "l10n", "r6_polish_overrides.json"), encoding="utf-8") as f:
    r6_pol = json.load(f)

prose_zh = {}
for p in sorted(glob.glob(os.path.join(ROOT, "l10n", "batches_prose", "*.json"))):
    if p.endswith(".partial.json"):
        continue
    with open(p, encoding="utf-8") as f:
        prose_zh.update(json.load(f))

core_ru = {}
for fn, items in core_dedup.items():
    for it in items:
        core_ru[it["id"]] = it["ru"]

prose_ru = {}
with open(os.path.join(ROOT, "l10n", "extracted", "dialogues.json"), encoding="utf-8") as f:
    for d in json.load(f):
        for e in d["entries"]:
            prose_ru[e["id"]] = e["ru"]

with open(os.path.join(ROOT, "l10n", "extracted", "cutscenes.json"), encoding="utf-8") as f:
    cuts = json.load(f)
with open(os.path.join(ROOT, "l10n", "extracted", "cutscene_dedup_map.json"), encoding="utf-8") as f:
    cut_dedup = json.load(f)
for c in cuts:
    for e in c["entries"]:
        cid = cut_dedup.get(e["id"])
        if cid and cid not in prose_ru:
            prose_ru[cid] = e["ru"]

with open(os.path.join(ROOT, "l10n", "extracted", "barks.json"), encoding="utf-8") as f:
    barks = json.load(f)
with open(os.path.join(ROOT, "l10n", "extracted", "bark_dedup_map.json"), encoding="utf-8") as f:
    bark_dedup = json.load(f)
for b in barks:
    for e in b["entries"]:
        bid = bark_dedup.get(e["id"])
        if bid and bid not in prose_ru:
            prose_ru[bid] = e["ru"]

# Ordered context-gated rules: (rule_name, ru_must_match_or_None, ru_must_not_match_or_None, [(old_zh, new_zh), ...])
RULES = [
    # --- Round 1 verified rules ---
    ("leak_ungan_paren",     None,                      None,          [("巫毒祭司（翁甘）", "巫毒祭司"), ("（翁甘）", "")]),
    ("leak_mandarin_paren",  None,                      None,          [("大人（满大人）", "满大人")]),
    ("street_of_dreams",     r"улиц\w*\s+гр[ёе]з",      None,          [("梦想街", "梦之街"), ("梦幻街", "梦之街"), ("美梦街", "梦之街")]),
    ("dai_los",              r"дай[-\s]?лос",           None,          [("戴洛斯", "大佬")]),
    ("saint_kondraty",       r"кондрат|ЦСК",            None,          [("孔德拉提", "康德拉季"), ("孔德拉季", "康德拉季"), ("孔德拉特", "康德拉季"), ("康德拉特", "康德拉季"), ("康德拉托曼十字架", "康德拉季教十字架")]),
    ("ammo_factory",         r"патрон\w*",              None,          [("子弹厂", "弹药厂")]),
    ("space_shuttle",        r"челнок",                 None,          [("航天飞机", "穿梭机")]),
    ("orbital_cannon",       r"орбитальн\w*\s+пушк",    None,          [("轨道炮", "轨道火炮")]),
    ("railgun_unify",        r"рэйлган",                None,          [("电磁轨道枪", "电磁轨道炮")]),
    ("gun_shkval",           r"шквал\w*",               None,          [("疾风", "狂风")]),
    ("gun_uragan",           r"ураган\w*",              r"шквал\w*",   [("狂风", "飓风")]),
    ("gun_polnaya_truba",    r"полн\w*\s+труб\w*",      None,          [("“彻底完蛋”", "“要命钢管”"), ("“大管子”", "“要命钢管”"), ("“全完”", "“要命钢管”"), ("“完蛋”", "“要命钢管”"), ("“全套管子”", "“要命钢管”"), ("“满管”", "“要命钢管”")]),
    ("armor_polny_pe",       r"полн\w*\s+п[эе]\b",      None,          [("彻底完蛋", "彻底完犊子"), ("彻底玩完", "彻底完犊子")]),
    ("yellow_district",      r"ж[её]лт\w*\s+район",     None,          [("黄区", "黄人区")]),
    ("gloomy_mountains",     r"мрачн\w*\s+гор",         None,          [("阴暗山脉", "阴森山脉")]),
    ("negro_aryans",         r"негр\w*[-\s]+арийц",     None,          [("黑人雅利安人", "黑人雅利安党")]),
    ("validol",              r"валидол\w*",             None,          [("瓦利多尔", "救心丸"), ("速效救心丸", "救心丸")]),
    ("legba_typo",           r"легб\w*",                None,          [("勒格巴", "莱格巴")]),
    ("tattoo_unify",         r"тату|наколк",            None,          [("文身", "纹身")]),
    ("yuni_yan",             r"юни",                    None,          [("尤尼扬", "严尤尼"), ("尤妮·严", "严尤尼"), ("尤妮的手下", "严尤尼的手下"), ("尤妮", "严尤尼")]),
    ("hiro_ichijo",          r"ичидж|хиро",             None,          [("一条宏", "一条弘"), ("一条广", "一条弘")]),
    ("ninja_master",         r"ниндз",                  None,          [("忍术大师", "忍者大师")]),
    ("double_de_typo",       None,                      None,          [("管事的的眼睛", "管事的眼睛")]),
    ("sturmbannfuhrer",      r"штурмбан\w*",            None,          [("突击队少校", "突击队大队长"), ("冲锋队大队长", "突击队大队长"), ("党卫军少校", "突击队大队长")]),
    ("schnell",              r"шнель",                  None,          [("施奈尔", "施内尔")]),
    ("cannibals",            r"\bлюдоед\w*",            None,          [("食人魔", "食人族")]),
    ("samodelkin",           r"самоделкин\w*",          None,          [("萨莫杰尔金", "土工匠"), ("巧手匠", "土工匠"), ("巧手", "土工匠")]),
    ("idiom_hotwaterbag",    r"грелк",                  None,          [("像撕热水袋一样把咱们撕得稀碎", "像撕张破纸一样把咱们撕个稀巴烂")]),
    ("okno_cerberus",        r"ОКНО",                   None,          [("OKNO“地狱犬”", "“地狱犬”号轨道监控站"), ("OKNO", "轨道监控站")]),
    ("aryan_sieg_heil",      r"зиг\s+хайль",            None,          [("胜利万岁", "齐格海尔")]),
    ("aryan_kamerad",        r"камрад\w*",              None,          [("卡麦拉德", "卡梅拉德"), ("卡梅拉登", "卡梅拉德"), ("卡默拉登", "卡梅拉德")]),
    ("latin_german_barks",   r"фройляйн|ахтунг|швайн|камрад", None,    [
        ("Fräulein，komm zu mir", "小姐，快过来呀"),
        ("Achtung！", "阿赫通！"),
        ("Schwein！", "猪猡！"),
        ("Kameraden", "卡梅拉德"),
    ]),
    ("latin_rrrr_shout",     r"Урррр|Аррр",             None,          [("呜rrrr拉明加斯基", "呜——拉明加斯基"), ("啊rrrr鲁巴尔汗", "啊——鲁巴尔汗")]),

    # --- Round 2 P0/P1/P2 systematic rules ---
    ("r2_blevanton_spot",    r"пятнист\w*\s+блеван?тон", None,         [("斑点呕吐兽", "花斑狂吐菇"), ("“花斑吐个够”菇", "花斑狂吐菇"), ("斑点狂吐菇", "花斑狂吐菇"), ("花斑呕吐王", "花斑狂吐菇")]),
    ("r2_blevanton",         r"блеван?тон",             None,          [("“吐个够”菇", "狂吐菇"), ("呕吐兽", "狂吐菇"), ("呕吐雷", "狂吐菇"), ("呕吐菇", "狂吐菇"), ("呕吐果", "狂吐菇"), ("呕吐草", "狂吐菇"), ("这坨呕吐物", "这朵狂吐菇"), ("rafi14专用狂吐菇", "狂吐菇")]),
    ("r2_kislyak",           r"кисляк",                 None,          [("酸菇", "酸溜菇"), ("酸果", "酸溜菇"), ("酸溜溜草", "酸溜菇"), ("打酸怪", "采酸溜菇")]),
    ("r2_sinyak_mush",       r"гриб\w*[-\s]+синяк|синяк", None,        [("变蓝蘑菇", "淤青菇"), ("青肿菇", "淤青菇"), ("乌青菇", "淤青菇")]),
    ("r2_kozyrnaya",         r"козырн\w*\s+поганк",     None,          [("极品毒菇", "王牌毒菇")]),
    ("r2_shlyapnik",         r"шляпник",                None,          [("大帽菇", "“帽匠”菇")]),
    ("r2_drugs_dive",        r"срочн\w*\s+погруж",      None,          [("紧急深潜", "紧急下潜")]),
    ("r2_drugs_descent",     r"скоростн\w*\s+спуск",    None,          [("“速降”", "“极速下坡”")]),
    ("r2_alisa",             r"алис\w*",                None,          [("爱丽丝", "阿丽萨"), ("阿莉萨", "阿丽萨")]),
    ("r2_iceman",            r"айсман",                 None,          [("艾斯曼", "冰人")]),
    ("r2_ilin",              r"\bи\s+лин",              None,          [("伊林", "易林")]),
    ("r2_vanka",             r"ваньк\w*[-\s]+встаньк",  None,          [("金枪不倒", "不倒翁")]),
    ("r2_valkyrie",          r"валькир",                None,          [("瓦尔基里", "女武神"), ("女武神之飞", "女武神升空")]),
    ("r2_guttenberg",        r"гуттенберг",             None,          [("古滕贝格", "古滕堡")]),
    ("r2_gun_durak",         r"дурак",                  None,          [("“蠢货”手枪", "“傻逼”手枪")]),
    ("r2_gun_krysa",         r"крыс",                   None,          [("“老鼠”冲锋枪零件", "“耗子”冲锋枪零件"), ("“老鼠”自动步枪", "“耗子”冲锋枪")]),
    ("r4_northtown_dup",     None,                      None,          [("@northtown城", "@northtown"), ("@NorthTown城", "@NorthTown")]),
    ("r5_svinobyk",          None,                      None,          [("公猪牛", "猪牛")]),
    ("r2_krugly",            r"кругл",                  None,          [("圆胖子", "圆滚滚")]),
    ("r2_yu_yu",             r"ю-ю",                    None,          [("尤尤", "悠悠")]),
    ("r2_lu_wun_yan",        r"лу\s+вун",               None,          [("卢文扬", "卢文彦")]),
    ("r2_vasai_bo",          r"васай\s+бо",             None,          [("瓦赛·博", "瓦赛波")]),
    ("r2_biao_ji",           r"бяо[-\s]?дж",            None,          [("彪吉", "彪志")]),
    ("r2_jackson_sr",        r"джексон.*старш|старш.*джексон", None,   [("老杰克逊", "大杰克逊")]),
    ("r2_scheisse",          r"шай[зс]",                None,          [("沙伊瑟", "操"), ("沙伊塞", "操"), ("沙伊泽", "操")]),
    ("r2_tag_german_core",   r"майн|абг[ие]махт|швайн|капут", None,    [("迈因戈特", "我的天"), ("阿布格马赫特", "搞定"), ("你个脏屁股的施瓦因", "你这头脏屁股猪猡"), ("施瓦因", "猪猡"), ("全得卡普特了", "全完蛋了")]),
    ("r2_lyuptke",           r"люптке",                 None,          [("柳普特克", "吕普特克")]),
    ("r2_albert_gunner",     r"альберт\w*\s+гуннер",    None,          [("阿尔贝特·贡纳", "阿尔伯特·贡纳")]),
    ("r2_gershel",           r"гершел",                 None,          [("赫尔舍尔", "赫舍尔")]),
    ("r2_lumbasa",           r"лумбас",                 None,          [("卢姆巴斯", "卢姆巴萨")]),
    ("r2_anya_magic",        r"ан\w+\s+волшебн",        None,          [("“魔法安妮娅”", "魔女安娅")]),
    ("r2_shersten",          r"шерст\w*",               None,          [("舍尔斯滕", "毛蜂"), ("谢尔斯坚", "毛蜂")]),
    ("r2_dan_do",            r"дан-до",                 None,          [("丹多师傅", "丹道大师")]),
    ("r2_mgonzo",            r"мгон[гз]о",              None,          [("姆贡戈", "姆贡佐")]),
    ("r2_gorilloid",         r"гориллоид",              None,          [("类猩猩", "猩猩怪"), ("猩猩人", "猩猩怪")]),
    ("r2_kumar_grass",       r"кумар",                  None,          [("迷幻草", "迷魂草")]),
    ("r2_bank_konkretny",    r"конкретн",               None,          [("“实在”银行", "“硬茬”银行")]),
    ("r2_venue_mutny",       r"мутн\w+\s+глаз",         None,          [("“浑眼”酒吧", "“浑眼珠”酒吧")]),
    ("r2_venue_shmarovoz",   r"шмаровоз",               None,          [("“婊子车”", "“婊子专列”"), ("“骚货车”", "“婊子专列”")]),
    ("r2_venue_centryak",    r"центряк",                None,          [("“中心”会所", "“中心”妓院"), ("“大中心”妓院", "“中心”妓院"), ("“中心楼”老板", "“中心”妓院老板"), ("“中心楼”", "“中心”妓院")]),
    ("r3_regenerator",       r"регенератор",            None,          [("再生仪", "再生器"), ("再生舱", "再生器")]),
    ("r3_german_leftovers",  r"хилфе|уберахтунг|шнел",  None,          [("希尔费！希尔费！！！", "救命！救命啊！！！"), ("希尔费！救命啊！！！", "救命！救命啊！！！"), ("超级阿赫通！超级阿赫通！", "特级警报！特级警报！"), ("施内勒！", "施内尔！")]),
    ("r2_venue_restoracia",  r"рестораци",              None,          [("“大饭庄”", "“大饭馆”餐厅")]),
    ("r2_venue_parovoz",     r"бан\w+.*паровоз|паровоз.*бан", None,    [("“蒸汽机车”澡堂", "“蒸汽火车头”澡堂")]),
    ("r2_foundry",           r"литейк",                 None,          [("铸造厂", "铸造车间")]),
    ("r2_black_roba",        r"ч[ёе]рн\w+\s+роб",       None,          [("黑袍", "黑工装")]),
    ("r2_last_supper",       r"тайн\w+\s+вечер",        None,          [("最后晚餐见证会", "最后的晚餐见证人")]),
    ("r2_transmission",      r"трансмисс",              None,          [("装着传动装置的桶", "装着液态变速箱的桶"), ("传动液", "液态变速箱")]),
    ("r2_dushman",           r"душман",                 None,          [("圣战游击队", "杜什曼匪徒"), ("圣战分子", "杜什曼匪徒"), ("山地游击队员", "杜什曼匪徒"), ("山地悍匪", "杜什曼匪徒"), ("游击匪徒", "杜什曼匪徒"), ("山里的游击队", "山里的杜什曼匪徒"), ("杜什曼人", "杜什曼匪徒")]),
    ("r2_reich_fallback",    r"рейх",                   r"импери",     [("银河莱希", "银河第四帝国"), ("莱希", "第四帝国")]),
    ("r6_banzai",            r"банзай",                 None,          [("板载！", "万岁！")]),
    ("r6_brain_gourd",       r"дыню\s+раскол",          None,          [("脑瓜瓢让你们这帮死基佬给开了", "脑瓜子让你们这帮死基佬给开瓢了")]),
    ("r6_mochat_tu",         r"мочат",                  None,          [("在屠咱们弟兄", "在宰咱们弟兄"), ("在屠咱们", "要把咱们杀光")]),
    ("r6_saryn_bow",         r"сарынь",                 None,          [("喽啰们，都给老子滚到船头去！！！", "小的们，都给老子抄家伙上啊！！！"), ("喽啰们，统统滚到船头去！！！", "小的们，统统给我杀上去！！！"), ("喽啰们，都滚到船头去！！！", "小的们，都给我杀上去！！！")]),
    ("r6_prodzone_robe",     r"промзоновск\w*\s+роб",   None,          [("工业区这身囚服", "工业区这身工装")]),
]

OFFICER_ZAGOVOR_REPS = [
    ("，乌恩特，", "，还有，"),
    ("！乌恩特，", "！而且，"),
    ("乌恩特，", "而且，"),
    ("那图尔利希", "那当然"),
    ("布鲁德", "兄弟"),
]

# User Choice A2: broken-Russian "我的/你的 + verb" -> natural colloquial "俺/你"
# ONLY applied to Black/African NPCs (NEVER Aryan/White or Chinese/Yellow NPCs!)
RE_RU_BROKEN = re.compile(r"\b(?:моя|твоя|ма[яй])\b", re.I)
SKIP_A2_PREFIXES = (
    "aryancent_q_white_", "albertgunner.csv:", "aryannor_q_black_na_glavan.csv:",
    "aryanwest_q_black_na_glavaw.csv:", "aryannor_q_yellow_", "aryanwest_q_yellow_",
    "norcity_q_yellow_", "yelvill_", "chinsi.csv:", "chansingo.csv:", "cut_u",
    "homemade.csv:", "upgrade_item_q_collection2.csv:", "man.csv:", "norcity_q_black_narkot.csv:",
)
BLACK_ACCENT_REGEX_FIXES = [
    (re.compile(r"我的(要|不|没|很|非常|知道|看见|听|说|讲|去|来|给|帮|找|买|卖|打|杀|活|死|赢|输|怕|想|觉得|喜欢|讨厌|劝|建议|告诉|问|拿|干|能|会|可以|应该|必须|已经|正在|一直|曾经|以后|现在|刚才|得|把|跟|和|还|也|就|只|都|再|快|早|先|正|好|一|有|是|住|走|跑|站|坐|等|看|用|做|带|让|叫|被|从|在|到|进|出|回|留|送|交|借|欠|挣|赚|花|偷|抢|藏|放|扔|踢|揍|砸|烧|挖|种|吃|喝|抽|睡|醒|哭|笑|求|谢|认|懂|信|忘|记|丢|捡|收|换|治|救|守|护|管|查|试|学|当|算|真|太|更|最|挺|蛮|差|发)"), r"俺\1"),
    (re.compile(r"(给|帮|跟|向|对|让|叫|把|拿|替|离|怕|恨|骂|打|杀|骗|问|找|求|谢|信|听|看|管|放过|饶了|告诉|卖给|还给|交给|留给)我的(?![的朋家老兄姐弟妹父母亲儿女妻子伴伙手脚头眼脸嘴心命钱货草药刀枪剑棍船桥屋房门地盘区村城事话名字东西衣物鞋帽])"), r"\1俺"),
    (re.compile(r"你的(要|不|没|别|快|赶紧|去|来|给|帮|找|买|卖|打|杀|说|讲|听|看|拿|干|能|会|可以|应该|必须|最好|已经|刚才|现在|得|把|跟|和|还|也|就|只|都|再|先|正|好|有|是|住|走|跑|站|坐|等|看|用|做|带|让|叫|从|在|到|进|出|回|留|送|交|借|欠|挣|赚|花|偷|抢|藏|放|扔|吃|喝|抽|睡|醒|哭|笑|求|谢|认|懂|信|忘|记|丢|捡|收|换|治|救|守|护|管|查|试|学|当|算|真|太|更|最|肯|敢|愿|配|值|像|比|找到)"), r"你\1"),
    (re.compile(r"(谢|求|帮|给|叫|让|带|劝|告|问|找|看|听|怕|恨|杀|打|卖给|还给|交给|留给|感谢|谢谢|告诉)你的(?![的朋家老兄姐弟妹父母亲儿女妻子伴伙手脚头眼脸嘴心命钱货草药刀枪剑棍船桥屋房门地盘区村城事话名字东西衣物鞋帽帮])"), r"\1你"),
]

# Exact pinned core overrides
PINNED_CORE = {
    "attacks.csv:1:NAME2":      [("单发点射", "单发射击")],
    "text.csv:54:NAME2":        [("牢头", "江湖大佬")],
    "text.csv:142:NAME2":       [("小黑狗", "旺财")],
    "text.csv:144:NAME2":       [("尖锥", "锥子")],
    "text.csv:173:NAME2":       [("一瞬间", "“瞬间”")],
    "text.csv:174:NAME2":       [("小猪", "“小猪仔”")],
    "text.csv:193:NAME2":       [(" 号径", " 号口径")],
    "text.csv:238:NAME2":       [("“威慑力”", "“魅力”")],
    "text.csv:243:NAME2":       [("“健康”", "“体质”")],
    "text.csv:280:NAME2":       [("%s身负重伤", "%s伤势严重")],
    "text.csv:281:NAME2":       [("%s身负重伤", "%s伤势严重")],
    "text.csv:509:NAME2":       [("条子决定", "治安警决定")],
    "text.csv:534:NAME2":       [("专长技能", "拿手技能")],
    "text.csv:594:NAME2":       [("分配能力点", "分配专长点")],
    "text.csv:716:NAME2":       [("“小雏菊”茅房", "“洋甘菊”茅坑")],
    "text.csv:718:NAME2":       [("“小雏菊”茅房", "“洋甘菊”茅坑")],
    "items.csv:92:NAME2":       [("E-95“小狗崽”爆能枪", "E-95“旺财”爆能枪")],
    "items.csv:106:DESC2":      [("“礼物”", "“大礼”")],
    "items.csv:146:NAME2":      [("“没戏”伏特加", "“歇菜”伏特加")],
    "items.csv:257:DESC2":      [("玻璃和婊子穿的玩意儿。堂堂空降兵，穿这个丢人。", "搞基的和婊子穿的玩意儿。堂堂空降兵，穿上它都嫌丢人。")],
    "items.csv:308:DESC2":      [("完全没有口服的欲望。", "压根不想往嘴里送。")],
    "items.csv:310:NAME2":      [("“没戏”伏特加", "“歇菜”伏特加")],
    "items.csv:326:NAME2":      [("车灯的钥匙", "大灯的钥匙")],
    "items.csv:346:DESC2":      [("同性恋和婊子穿的玩意儿。堂堂空降兵穿这个，丢不起那人。", "搞基的和婊子穿的玩意儿。堂堂空降兵，穿上它都嫌丢人。")],
    "items.csv:347:DESC2":      [("同性恋和婊子穿的玩意儿。堂堂空降兵穿这个，丢不起那人。", "搞基的和婊子穿的玩意儿。堂堂空降兵，穿上它都嫌丢人。")],
    "items.csv:380:DESC2":      [("千把块", "斜眼")],
    "quests.csv:27:NAME2":      [("薇姬", "维基")],
    "quests.csv:88:NAME2":      [("就能把我们弄出这颗星球", "就能帮人离开这颗星球")],
    "quests.csv:294:NAME2":     [("康特", "镶边")],
    "quests.csv:309:NAME2":     [("尤尼扬", "严尤尼")],
    "quests.csv:434:NAME2":     [("阿林", "林")],
    "quests.csv:448:NAME2":     [("塞雷娜", "谢廖尼亚")],
    "quests.csv:449:NAME2":     [("小牛犊", "烟屁股")],
    "quests.csv:469:NAME2":     [("抢了镰刀。", "抢了斜眼。")],
    "quests.csv:470:NAME2":     [("给踩点的分一成。", "把提成分给踩点的。")],
    "quests.csv:482:NAME2":     [("老大的住处", "管事的住处")],
    "quests.csv:483:NAME2":     [("老大的住处", "管事的住处")],
    "credits.txt:209":          [("彻底玩完", "彻底完犊子")],
}

# Exact pinned prose overrides
PINNED_PROSE = {
    "andre.csv:37":             [("瘦子", "瘦猴")],
    "andre.csv:46":             [("瘦子", "瘦猴")],
    "andre.csv:57":             [("瘦子", "瘦猴")],
    "blackskin.csv:8":          [("你最近总的来说过得怎么样？", "你最近混得怎么样？")],
    "blackskin.csv:43":         [("请允许我将功赎罪！！！？", "请允许我将功赎罪！！！")],
    "blackskin.csv:180":        [("瘦子", "瘦猴")],
    "chinsi.csv:12":            [("金币", "硬币")],
    "apumba.csv:28":            [("帕普拉", "帕普卢")],
    "hans.csv:113":             [("给我滚出视线！！！", "赶紧从我眼前滚蛋！！！")],
    "hans.csv:156":             [("窑子", "号子")],
    "wolf.csv:36":              [("抗议这帮混账行径", "抗议这套混账行径")],
    "ulrichbek.csv:2":          [("我们这儿的规矩是进来收一块，出去收两块。", "咱们这儿进门容易出门难——进来收一块，出去收两块。")],
    "lucyliu.csv:29":           [("{他妈的}", "他妈的")],
    "lucyliu.csv:104":          [("{他妈的}", "他妈的")],
    "spicecake.csv:61":         [("指着黑人女子}", "{指着黑人女子}")],
    "square.csv:7":             [("画吃的的油画", "画食物的油画")],
    "fondenitc.csv:71":         [("飞机正在某处岩层深处建造", "穿梭机正在某处岩层深处建造")],
    "tcatckes.csv:15":          [("治安署", "管理处")],
    "herpes.csv:4":             [("乌青", "淤青")],
    "herpes.csv:5":             [("乌青", "淤青")],
    "herpes.csv:22":            [("乌青", "淤青")],
    "mgonzo.csv:2":             [("大大危险", "大危险")],
    "bark_r_s_yellow_0088":     [("老爷，您受伤啦", "夫人，您受伤啦")],
    "cut_u5098":                [("王玉丽！我的，得了", "王玉立！我得了")],
    # Round 3 Codex 6.3-astra (high) final P1 + P2 polish
    "demon.csv:1":              [("元首的后宫", "总理的后宫")],
    "norcity_q_yellow_stealmaster.csv:60": [("忍者大师肯出大价钱", "神偷大师肯出大价钱")],
    "aryancent_q_white_officer_zagovor.csv:6":  [("我的，随时奉陪！而且，我这里还有一小瓶瓶伏特加！", "我随时奉陪！而且我这儿还有一小瓶伏特加！")],
    "aryancent_q_white_officer_zagovor.csv:15": [("胜利万岁，卡梅拉德！到我这儿来。陪我喝两杯，比特。\\n我的，有件小喜事。今天我的，要喝酒。我的差事干得很好，还有，我的，升官啦！喝酒！！我的，请客！", "齐格海尔，卡梅拉德！快过来，请陪我喝两杯。\\n我有件小喜事，今天必须痛饮！我差事干得漂亮，升官啦！喝酒！！我请客！")],
    "aryancent_q_white_officer_zagovor.csv:17": [("雅！那当然！干这他妈的破差事，我的，升官啦！现在我的，是大长官，管那些小兵的！今天我的，要喝他个死去活来", "对！那当然！干这他妈的破差事，我升官啦！现在我是大长官，管那些小兵的！今天我要喝他个死去活来")],
    "aryancent_q_white_officer_zagovor.csv:40": [("我的，随时奉陪！而且，我这里还有一小瓶瓶伏特加！", "我随时奉陪！而且我这儿还有一小瓶伏特加！")],
    "aryantown_barb_weapon_guard.csv:7": [("阿尔伯特又是弗劳", "阿尔伯特又得当女人")],
    "nyamba.csv:42":            [("多谢啦，丹克顺！", "多谢啦！")],
    "training_q_bigg.csv:11":   [("古滕塔格，小伙子。", "日安，小伙子。"), ("关于大口径重型枪械的，古德？", "关于大口径重型枪械的，怎么样？")],
    "cut_u2945":                [("伊希可不晓得", "我可不知道")],
    "cut_u4885":                [(" # 第一个NPC看到第三个NPC死亡时说的台词。", "")],
    "sullen.csv:1":             [("但这可不是松懈屁眼儿的时候", "不过可别他妈一高兴就松了菊花")],
    "sullen.csv:4":             [("简直跟脱了两层皮似的", "那可真是光屁股光了个彻底")],
    "sullen.csv:9":             [("这星球上野兽多得跟泥巴似的", "这破星球上遍地都是野兽")],
    "sardanapal.csv:3":         [("欠我一条人情", "欠我一个人情")],
    "sardanapal.csv:77":        [("先听女人的话，然后反着来", "听女人把话说完，然后照自己的主意办")],
    "yoke.csv:17":              [("真家伙火车头", "货真价实的火车头")],
    "herpes.csv:23":            [("{怀着莫大的快感，终于把癣疤狠狠海扁了一顿}", "{痛痛快快地把癣疤狠揍一顿}")],
}

# Core deduped humans.csv exact RU -> ZH fixes
HUMAN_EXACT_RU_FIX = {
    "Юли Ван":             "王玉立",
    "Юни Янь":             "严尤尼",
    "Человек Юни Яня":     "严尤尼的手下",
    "Человек Хиро Ичиджо": "一条弘的手下",
    "Мастер ниндзя":       "忍者大师",
    "Ли Хо":               "李浩",
    "Мгонго":              "姆贡佐",
}

RE_RAILGUN_BARE = re.compile(r"(?<!电磁)轨道炮")
compiled_rules = [
    (n, re.compile(pm, re.I) if pm else None, re.compile(pnm, re.I) if pnm else None, reps)
    for n, pm, pnm, reps in RULES
]
stats = {}


def apply_rules(zh_dict, ru_dict, pinned_map=None, hand_map=None, r4_pairs=None, r5_pairs=None, r6_exact=None, is_core=False):
    overrides = {}
    r4_misses = []
    r5_misses = []
    r6_misses = []
    for iid, zh in zh_dict.items():
        ru = ru_dict.get(iid, "")
        new_zh = zh

        # 0. Exact humans.csv dedup fixes (including Тренер -> 教官 unification)
        if is_core and iid.startswith("humans.csv|"):
            if ru.strip() in HUMAN_EXACT_RU_FIX:
                target_zh = HUMAN_EXACT_RU_FIX[ru.strip()]
                if new_zh != target_zh:
                    new_zh = target_zh
                    stats["human_exact_fix"] = stats.get("human_exact_fix", 0) + 1
            if "тренер" in ru.lower() and "教练" in new_zh:
                new_zh = new_zh.replace("教练", "教官")
                stats["r2_trener_unify"] = stats.get("r2_trener_unify", 0) + 1

        # 1. Negative-lookbehind railgun unification (NEVER creates 电磁电磁轨道炮!)
        if re.search(r"рэйлган", ru, re.I) and RE_RAILGUN_BARE.search(new_zh):
            new_zh = RE_RAILGUN_BARE.sub("电磁轨道炮", new_zh)
            stats["railgun_unify_safe"] = stats.get("railgun_unify_safe", 0) + 1

        # 2. Context-gated rules
        for rname, rx_m, rx_nm, reps in compiled_rules:
            if rx_m is not None and not rx_m.search(ru):
                continue
            if rx_nm is not None and rx_nm.search(ru):
                continue
            for old, new in reps:
                if old in new_zh:
                    new_zh = new_zh.replace(old, new)
                    stats[rname] = stats.get(rname, 0) + 1

        if not is_core and iid.startswith("aryancent_q_white_officer_zagovor.csv:"):
            for old, new in OFFICER_ZAGOVOR_REPS:
                if old in new_zh:
                    new_zh = new_zh.replace(old, new)
                    stats["officer_zagovor_a1"] = stats.get("officer_zagovor_a1", 0) + 1

        # 3. User Choice A2: broken-Russian 我的/你的 -> 俺/你 (STRICTLY Black/African NPCs only!)
        if not is_core and not iid.startswith(SKIP_A2_PREFIXES) and RE_RU_BROKEN.search(ru):
            before = new_zh
            for rx_b, repl in BLACK_ACCENT_REGEX_FIXES:
                new_zh = rx_b.sub(repl, new_zh)
            new_zh = new_zh.replace("只求你的帮帮我", "只求你帮帮俺").replace("求你的帮忙", "求你帮帮忙")
            if new_zh != before:
                stats["black_accent_a2"] = stats.get("black_accent_a2", 0) + 1

        # 4. Exact pinned replacements
        if pinned_map and iid in pinned_map:
            for old, new in pinned_map[iid]:
                if old in new_zh:
                    new_zh = new_zh.replace(old, new)
                    stats["pinned_row"] = stats.get("pinned_row", 0) + 1

        # 5. Round 2 handcrafted literary rewrites (German, Chinese, Reich)
        if hand_map and iid in hand_map:
            new_zh = hand_map[iid]
            stats["r2_handcrafted"] = stats.get("r2_handcrafted", 0) + 1

        # 6. Round 4 surgical P0/P1/P2 & accent polish pairs (from 3-shard Codex 6.3-astra high audit)
        if r4_pairs and iid in r4_pairs:
            for old, new in r4_pairs[iid]:
                if old in new_zh:
                    new_zh = new_zh.replace(old, new)
                    stats["r4_polish"] = stats.get("r4_polish", 0) + 1
                else:
                    r4_misses.append((iid, old, new_zh[:90]))

        # 7. Round 5 surgical P0/P1/P2 & rhetoric polish pairs (from 4-shard Codex 6.3-astra high 100%-coverage audit)
        if r5_pairs and iid in r5_pairs:
            for old, new in r5_pairs[iid]:
                if old in new_zh:
                    new_zh = new_zh.replace(old, new)
                    stats["r5_polish"] = stats.get("r5_polish", 0) + 1
                else:
                    r5_misses.append((iid, old, new_zh[:90]))

        # 8. Round 6 full-corpus cutscene & combat reflector polish (from 4-shard Codex 6.3-astra high 100%-coverage audit)
        if r6_exact and iid in r6_exact:
            new_zh = r6_exact[iid]
            stats["r6_polish"] = stats.get("r6_polish", 0) + 1

        if new_zh != zh:
            overrides[iid] = new_zh

    if r4_pairs:
        for k in r4_pairs:
            if k not in zh_dict:
                r4_misses.append((k, "<KEY_NOT_FOUND>", ""))
    if r5_pairs:
        for k in r5_pairs:
            if k not in zh_dict:
                r5_misses.append((k, "<KEY_NOT_FOUND>", ""))
    if r6_exact:
        for k in r6_exact:
            if k not in zh_dict:
                r6_misses.append((k, "<KEY_NOT_FOUND>", ""))
    if r4_misses:
        print(f"\n[WARN] {len(r4_misses)} Round 4 polish misses:")
        for m in r4_misses:
            print("  !", m)
    if r5_misses:
        print(f"\n[WARN] {len(r5_misses)} Round 5 polish misses:")
        for m in r5_misses:
            print("  !", m)
    if r6_misses:
        print(f"\n[WARN] {len(r6_misses)} Round 6 polish misses:")
        for m in r6_misses:
            print("  !", m)
    return overrides


core_ov = apply_rules(core_zh, core_ru, PINNED_CORE, r2_hand.get("core", {}), r4_pol.get("core_pairs", {}), r5_pol.get("core_pairs", {}), None, is_core=True)
prose_ov = apply_rules(prose_zh, prose_ru, PINNED_PROSE, r2_hand.get("prose", {}), r4_pol.get("prose_pairs", {}), r5_pol.get("prose_pairs", {}), r6_pol.get("prose_exact", {}), is_core=False)

# Hard Bug #1 (Round 1): untranslated Russian phrase sitting in r_cannibals.csv:92:fun3
prose_ov["r_cannibals.csv:92:fun3"] = "垃圾堆里除了面具就没别的可捡了吗？"
stats["r_cannibals_fun3_fix"] = 1

out_path = os.path.join(ROOT, "l10n", "manual_overrides.json")
with open(out_path, "w", encoding="utf-8") as f:
    json.dump({"core": core_ov, "prose": prose_ov}, f, ensure_ascii=False, indent=2)

print(f"Wrote {out_path}: {len(core_ov)} core overrides, {len(prose_ov)} prose overrides")
for k, v in sorted(stats.items(), key=lambda x: -x[1]):
    print(f"  {k:<24}: {v} replacements")

# Verify EVERY pinned core target fired!
misses = []
print("\n=== VERIFY PINNED CORE TARGETS ===")
for k, reps in sorted(PINNED_CORE.items()):
    orig = core_zh.get(k, "<MISSING_KEY>")
    new = core_ov.get(k, "<UNCHANGED>")
    if new == "<UNCHANGED>":
        misses.append(f"CORE {k} orig={orig!r}")
    print(f"  {k:<24} -> {new[:70]!r}")

print("\n=== VERIFY PINNED PROSE TARGETS ===")
for k, reps in sorted(PINNED_PROSE.items()):
    orig = prose_zh.get(k, "<MISSING_KEY>")
    new = prose_ov.get(k, "<UNCHANGED>")
    if new == "<UNCHANGED>":
        misses.append(f"PROSE {k} orig={orig!r}")
    print(f"  {k:<24} -> {new[:70]!r}")

if misses:
    print(f"\n[WARN] {len(misses)} PINNED TARGETS DID NOT CHANGE:")
    for m in misses:
        print("  !", m)
else:
    print("\nALL PINNED CORE & PROSE TARGETS FIRED 100%!")
