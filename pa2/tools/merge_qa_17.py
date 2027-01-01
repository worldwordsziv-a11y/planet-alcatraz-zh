#!/usr/bin/env python3
"""
Merge Layer 0 deterministic cleanups + 17 completed Codex `gpt-6.3-astra (high)` QA reviews
into:
  - l10n/manual_overrides.json (cleanly attributed by source)
  - l10n/working_baseline_17/<shard_id>.json (ready for Strategy 2 Layer 1 Gemini Neon High cross-family review)

Enforces all user-confirmed rules:
  1. Filters/fixes the 4+1 qa_core_01 pre-R4C legacy-anchor regressions
     (Charisma, Constitution keeping 打手->战士, Crazy2, GameAwards1_e, GameAwards5_e).
  2. Keeps the 3 [censored] validator rejections blocked.
  3. Locks upgrade_item_q_collection4.csv:teach_process.345 to 250000硬币 (verified via .csx).
  4. Context-aware full Chinese translation of all German 4-word transliterations
     (齐格海尔/卡梅拉德/施内尔/阿赫通) with 0 "注意！注意！" duplication and weapon "Ахтунг" -> "警戒".
  5. Safe Layer 0 cleanups across QA-17 ({退出}->{离开}, 威慑力->魅力, 孔德拉/康德拉特->康德拉季,
     戴洛斯->大佬, 公猪牛->猪牛, 食人魔->食人族, 不多——给->不多给).
"""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from translate_worker import validate_entry

ROOT = Path(r"d:\Gemini\PlanetAlcatraz2-ZH")
L10N = ROOT / "l10n"
SHARD_DIR = L10N / "qa_shards"
REV_DIR = L10N / "qa_reviews"
BASE17_DIR = L10N / "working_baseline_17"
OVERRIDES_PATH = L10N / "manual_overrides.json"

GERMAN_4 = ["齐格海尔", "卡梅拉德", "施内尔", "阿赫通"]

# Exact surgical overrides for the 4+1 qa_core_01 regressions + verified .csx 250000 + specific German-4 tricky sentences
EXACT_SURGICAL = {
    # qa_core_01 legacy anchor fixes (user confirmed 4+1)
    "core-6c3030a601d130345b47a55c": (
        "战士的魅力。影响他的威望。",
        "qa_core_01_filter: 剔除威慑力回退，锁定魅力",
    ),
    "core-6bc249b0955db95a89daa915": (
        "战士的体质。影响生命值、毒素抗性、护甲值和防御值。",
        "qa_core_01_filter: 保留打手→战士，剔除健康状况回退并锁定体质",
    ),
    "core-9169717170e53a53dc5a536a": (
        "帝国“骷髅头”特种侦察破坏部队有个外号叫@hero的队员，消受不起以圣康德拉季命名的圣饮所赐的恩泽，精神出了毛病。@hero率领的“食尸鬼”侦察破坏小队又找了一阵子穿梭机。可惜在这位脑子有病的队长指挥下，怎么找也没找着。结果，整支小队被从“水手寂静”监狱星召回，送到建筑兵部队改行学盖房子去了。至于@hero本人，则领到了一张疗养券，去“卡纳奇科夫别墅”封闭式疗养院度假。此人后来命运如何，编剧也不知道。",
        "qa_core_01_filter: 保留建筑兵部队与小队全称修订，统一圣康德拉季",
    ),
    "core-32f746c1b6ec5d8e51f282e0": (
        "{反康德拉季证明书}\\n\\n一张盖了章的脏纸条，上面写着：“兹证明，持此证明者确系本人的第一使徒。反康德拉季。”\\n\\n这张证明书是自封为反康德拉季的帕夫努季神父开给我的。有关反康德拉季降临的预言，条条都有我帮忙才得以应验。",
        "qa_core_01_filter: 剔除反孔德拉特回退，统一反康德拉季证明书",
    ),
    "core-cfb5c4faf6e266fd9e88eea2": (
        "{康德拉季教金十字架}\\n\\n一个大金十字架，上面刻着“求主拯救，求主抱抱”。\\n\\n我巩固了圣康德拉季教会在“水手寂静”监狱星上的地位，阿纳托利神父为此给了我这份奖赏。",
        "qa_core_01_filter: 统一圣康德拉季教会与康德拉季教金十字架",
    ),
    # Verified .csx deduction = 250000 (not 250000 тысяч)
    "dialogs-d359dcb97e607c8bace372ec": (
        "{花250000硬币提升突击步枪维修技能}",
        "csx_verified: upgrade_item_q_collection4.csx teachPerksPrice[0][1]=250000",
    ),
    # Tricky German-4 sentences from QA-17 new_zh (exact natural phrasing)
    "dialogs-e1c39831f708fd92a46e2e1f": (
        "我的元首，我虽说不是医务兵，可咱们的医疗用品怕是要告急了，简直是一团糟还得拉警报！绷带没有，连绿药水也没有！必须立即补齐，否则咱们就得那个了……失血过多而死，或者死得更惨！！！",
        "german4_clean: караул напополам с ахтунгом 意译，去阿赫通",
    ),
    "dialogs-b6691ca96c9eac664e9e2f1b": (
        "奶奶的！！！拳、拳头，霰、霰弹枪，机、机枪！队长，我、我当年在拳击台上可没少揍人，你、你知道吧？嗯、嗯，要是真打起来，收、收拾小混混我就拿把用、用惯了的“丑八怪”或者“食人族”。要是对付有、有两下子的狠角色，那、那还得数雅利安人的“警戒”好、好使！",
        "german4_clean: 武器名 Ахтунг→“警戒”、Чучундра→“丑八怪”、Людоед→“食人族”",
    ),
    "dialogs-d13d6fea24d681fdbf5eb67d": (
        "也祝你胜利万岁，头号大师傅！！！",
        "german4_clean: 齐格海尔→胜利万岁",
    ),
}


def clean_german4_contextual(ru: str, zh: str) -> str:
    """Context-aware cleanup of German 4-word transliterations with zero duplicate '注意！注意！'."""
    s = zh
    # 1. Weapon name "Ахтунг" (gun context: 机枪 / 毫米 / “阿赫通”) -> “警戒”
    if "阿赫通" in s:
        if any(k in s for k in ["机枪", "毫米", "口径", "武器", "扫射", "重武器", "该隐"]) or re.search(r"пулем[её]т|калибр|мм", ru, re.I):
            s = s.replace("阿赫通", "警戒")
        else:
            # Exclamation / alarm context: avoid "注意！注意！" duplication
            s = re.sub(r"阿赫通([！!。，,]*)\s*阿赫通", "警报！注意", s)
            s = re.sub(r"注意([！!，,]*)\s*阿赫通", "注意！警报", s)
            s = re.sub(r"阿赫通([！!，,]*)\s*注意", "警报！注意", s)
            s = s.replace("阿赫通", "警报" if ("注意" in s or "小心" in s) else "注意")
    # 2. 齐格海尔 -> 胜利万岁
    s = s.replace("齐格海尔", "胜利万岁")
    # 3. 卡梅拉德 -> 战友
    s = s.replace("卡梅拉德", "战友")
    # 4. 施内尔 -> 快点 / 快走 (avoid 快点！快点！ repetition if adjacent)
    if "施内尔" in s:
        s = re.sub(r"快点([！!，,]*)\s*施内尔", "快点！动作麻利点", s)
        s = re.sub(r"施内尔([！!，,]*)\s*快点", "快点！动作麻利点", s)
        s = s.replace("施内尔", "快点")
    return s


def apply_layer0_rules(ru: str, zh: str) -> tuple[str, list[str]]:
    s = zh
    reasons = []
    # 1. {выход} {退出} -> {离开}
    if "{退出}" in s and re.search(r"\{выход\}", ru, re.I):
        s = s.replace("{退出}", "{离开}")
        reasons.append("exit_brace")
    # 2. German 4-word contextual translation
    if any(w in s for w in GERMAN_4):
        ns = clean_german4_contextual(ru, s)
        if ns != s:
            s = ns
            reasons.append("german4_clean")
    # 3. Legacy pre-R4C drifts
    for old, new, tag in [
        ("威慑力", "魅力", "attr_charisma"),
        ("孔德拉特", "康德拉季", "kondraty"),
        ("孔德拉季", "康德拉季", "kondraty"),
        ("康德拉特", "康德拉季", "kondraty"),
        ("戴洛斯", "大佬", "dailos"),
        ("公猪牛", "猪牛", "pigbull"),
        ("食人魔", "食人族", "cannibal_shotgun"),
        ("不多——给", "不多给", "dash_split_fix"),
    ]:
        if old in s:
            s = s.replace(old, new)
            reasons.append(tag)
    # 4. Eliminate accidental "注意！注意！" if introduced
    if "注意！注意！" in s and not re.search(r"ахтунг.*ахтунг|внимание.*внимание", ru, re.I):
        s = s.replace("注意！注意！", "注意！警报！")
        reasons.append("dedup_attention")
    return s, reasons


def main():
    BASE17_DIR.mkdir(parents=True, exist_ok=True)
    reviews = sorted(REV_DIR.glob("*.json"))
    assert len(reviews) == 17, f"Expected 17 completed reviews, found {len(reviews)}"

    overrides = {}
    stats = {
        "shards": 0,
        "entries": 0,
        "astra_applied": 0,
        "surgical_overridden": 0,
        "layer0_only_fixed": 0,
        "layer0_post_astra_fixed": 0,
        "rejected_preserved": 0,
    }

    for rf in reviews:
        rev = json.loads(rf.read_text(encoding="utf-8"))
        shard = json.loads((SHARD_DIR / rf.name).read_text(encoding="utf-8"))
        sid = rev["shard_id"]
        stats["shards"] += 1
        stats["rejected_preserved"] += len(rev.get("rejected_fixes", []))

        astra_map = {fx["id"]: fx for fx in rev.get("fixes", [])}
        merged_items = []

        for it in shard["items"]:
            iid = it["id"]
            ru = it["ru"]
            orig_zh = it["zh"]
            cur_zh = orig_zh
            source_tags = []
            reason_parts = []

            if iid in EXACT_SURGICAL:
                cur_zh, s_rsn = EXACT_SURGICAL[iid]
                source_tags.append("surgical_override")
                reason_parts.append(s_rsn)
                stats["surgical_overridden"] += 1
            elif iid in astra_map:
                fx = astra_map[iid]
                cur_zh = fx["new_zh"]
                source_tags.append(f"astra_high:{sid}:{fx.get('severity','P1')}")
                reason_parts.append(fx.get("reason", ""))
                stats["astra_applied"] += 1

            # Apply Layer 0 deterministic rules on top (except already-exact surgical items which are already clean)
            if iid not in EXACT_SURGICAL:
                after_l0, l0_reasons = apply_layer0_rules(ru, cur_zh)
                if after_l0 != cur_zh:
                    if source_tags:
                        stats["layer0_post_astra_fixed"] += 1
                    else:
                        stats["layer0_only_fixed"] += 1
                    cur_zh = after_l0
                    source_tags.append("layer0:" + ",".join(sorted(set(l0_reasons))))
                    reason_parts.append("Layer0清洗(" + ",".join(sorted(set(l0_reasons))) + ")")

            errs = validate_entry(ru, cur_zh)
            assert not errs, f"Validation failed on {sid}/{iid}: {errs}\nRU={ru}\nZH={cur_zh}"

            # Verify zero German-4 / legacy drift leakage
            for w in GERMAN_4 + ["威慑力", "孔德拉特", "孔德拉季", "康德拉特", "戴洛斯", "公猪牛", "食人魔", "不多——给"]:
                assert w not in cur_zh, f"Residual forbidden term {w!r} in {sid}/{iid}: {cur_zh}"
            if re.search(r"\{выход\}", ru, re.I):
                assert "{退出}" not in cur_zh, f"Residual {{退出}} in {sid}/{iid}: {cur_zh}"

            if cur_zh != orig_zh:
                for aid in it["all_ids"]:
                    overrides[aid] = {
                        "shard": sid,
                        "ctx": it["ctx"],
                        "ru": ru,
                        "orig_zh": orig_zh,
                        "zh": cur_zh,
                        "source": " + ".join(source_tags),
                        "reason": "；".join(p for p in reason_parts if p),
                    }

            merged_items.append({
                "id": iid,
                "all_ids": it["all_ids"],
                "ctx": it["ctx"],
                "ru": ru,
                "orig_zh": orig_zh,
                "zh": cur_zh,
                "changed_by_astra_or_l0": (cur_zh != orig_zh),
                "source": " + ".join(source_tags) if source_tags else "first_pass",
            })
            stats["entries"] += 1

        (BASE17_DIR / f"{sid}.json").write_text(
            json.dumps({"shard_id": sid, "group": shard["group"], "items": merged_items}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    out_ovr = {
        "meta": {
            "stage": "strategy2_qa17_merged_pre_neon",
            "total_overrides": len(overrides),
            "stats": stats,
        },
        "overrides": overrides,
    }
    OVERRIDES_PATH.write_text(json.dumps(out_ovr, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("=== MERGE QA-17 COMPLETE (0 ERRORS, 0 RESIDUALS) ===")
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    print(f"Total overrides written to {OVERRIDES_PATH}: {len(overrides)}")


if __name__ == "__main__":
    main()
