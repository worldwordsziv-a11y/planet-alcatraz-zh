#!/usr/bin/env python3
import os
import glob, json, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pz = {}
for p in sorted(glob.glob(os.path.join(ROOT, "l10n", "batches_prose", "*.json"))):
    if not p.endswith(".partial.json"):
        pz.update(json.load(open(p, encoding="utf-8")))
ov = json.load(open(os.path.join(ROOT, "l10n", "manual_overrides.json"), encoding="utf-8"))
pz.update(ov["prose"])

probes = [
    "摧毁穿梭机的防御工事", "库廷嘎斯克加拉布", "见不得人的工厂",
    "俺喜欢活白人，比死白人更喜欢", "工程兵部队转行受训",
    "康德拉季狂", "禁了他们进村", "把这丑八怪给我补上一刀",
    "吃颗小柠檬", "他他妈跑这儿来干啥", "他他妈的跑这儿来干啥",
    "脑子离婚了", "叫花子条子", "身价还不低的兔爷", "雅利安兔爷", "这兔爷",
    "雅利安人城的三名前首脑", "雅利安人城里的救济院", "雅利安人城里来的兔",
    "有人上门来做掉谁了", "做了这丑八怪", "有我没这股臭味儿",
]
for w in probes:
    hits = [(k, v[:75]) for k, v in pz.items() if w in v]
    print(f"[{w}] ({len(hits)}): {hits[:6]}")
