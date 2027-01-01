#!/usr/bin/env python3
import os
import glob, json, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
cz = json.load(open(os.path.join(ROOT, "l10n", "core_zh", "all_core_flat.json"), encoding="utf-8"))
pz = {}
for p in sorted(glob.glob(os.path.join(ROOT, "l10n", "batches_prose", "*.json"))):
    if not p.endswith(".partial.json"):
        pz.update(json.load(open(p, encoding="utf-8")))
ov = json.load(open(os.path.join(ROOT, "l10n", "manual_overrides.json"), encoding="utf-8"))
cz.update(ov["core"])
pz.update(ov["prose"])

checks = [
    "窑子", "塞雷娜", "小牛犊", "抢了镰刀", "千把块", "给踩点的分一成",
    "王玉丽", "身负重伤", "专长技能", "分配能力点", "号径", "一瞬间",
    "花斑呕吐王", "彻底玩完", "飞机正在", "总的来说", "画吃的的",
    "请允许我将功赎罪", "老爷，您受伤", "党卫军少校", "搞基的和婊子",
    "玻璃和婊子", "同性恋和婊子", "rafi14", "“实在”银行", "“浑眼”酒吧",
    "“婊子车”", "“中心”会所", "“大饭庄”", "“蒸汽机车”澡堂", "治安署",
    "黑袍", "最后晚餐见证会", "大帽菇", "极品毒菇", "紧急深潜", "迷幻草",
    "丹多师傅", "阿林", "舍尔斯滕", "康特", "车灯的钥匙", "速效救心丸的钥匙",
    "类猩猩", "猩猩人", "魔法安妮娅", "卢姆巴斯", "赫尔舍尔", "柳普特克",
    "阿尔贝特", "一条广", "李贺", "艾斯曼", "圆胖子", "尤尤", "卢文扬",
    "彪吉", "“蠢货”手枪", "“老鼠”冲锋枪零件", "女武神之飞", "瓦尔基里",
    "伊林", "金枪不倒", "爱丽丝", "阿莉萨", "尤妮", "老杰克逊", "姆贡戈",
    "治安警", "条子决定", "小猪", "铸造厂", "就能把我们弄出"
]
for w in checks:
    hits = [(k, v[:60]) for d in (cz, pz) for k, v in d.items() if w in v]
    print(f"[{w}] ({len(hits)}): {hits[:4]}")
