#!/usr/bin/env python3
"""
Select ~2,550-2,650 physical lines (~2.5x Round 3's 1,020 lines) of FRESH, non-overlapping CSVs
into 3 balanced shards (~850-900 lines each) for parallel Codex gpt-6.3-astra (high) Round 4 P1/P2 audit.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILT = os.path.join(ROOT, "work", "built_files")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import pa_csv

# Exclude files already deeply read in Round 3 (15 blind-spot files + core tables) and clones
R3_ALREADY_READ = {
    "sullen.csv", "demon.csv", "marta.csv", "mirza.csv", "rafi12_margaritka.csv",
    "rodent.csv", "lace.csv", "academic.csv", "herpes.csv", "sardanapal.csv",
    "toljan.csv", "yoke.csv", "ulrichbek.csv", "final_final_fonbek.csv", "r_crashsite.csv",
    # Round 3 Round-2 verification files
    "albertgunner.csv", "aryancent_q_white_sekretar.csv", "aryancent_q_white_koznachey.csv",
    "aryancent_q_white_officer_zagovor.csv", "final_final_reflector.csv", "r_aryan.csv",
    "test.csv", "aryan_a_walker03.csv", "ottoguttenberg.csv", "yoganvayce.csv",
    "chansingo.csv", "chinsi.csv", "norcity_q_yellow_stealmaster.csv",
    "items.csv", "quests.csv", "text.csv", "tcatckes.csv", "lucyliu.csv", "spicecake.csv",
    # Core tables (already 100% read in Round 2)
    "humans.csv", "buildings.csv", "objects.csv", "static.csv", "locations.csv",
    "monsters.csv", "skills.csv", "attacks.csv", "players.csv", "tag_to_phrase.csv",
}

clones = set(json.load(open(os.path.join(ROOT, "l10n", "extracted", "dialogue_clones.json"), encoding="utf-8")).keys())

def count_lines(fn):
    p = os.path.join(BUILT, fn)
    raw = open(p, "rb").read().decode("utf-8-sig")
    first = raw.splitlines()[0] if raw else ""
    delim = ";" if (";" in first and "," not in first) else ","
    rows = pa_csv.parse_pa_csv_text(raw, delim)
    return max(0, len(rows) - 1)

# Curated thematic pools of rich, high-player-visibility dialogue/cutscene/bark files not read in Round 3
SHARD_A_CANDIDATES = [
    "andre.csv", "alice.csv", "round.csv", "fantik.csv", "crust.csv", "gershelvatman.csv", "haim.csv",
    "boyl.csv", "bucket.csv", "chucha.csv", "darkblue.csv", "edge.csv", "gonduras.csv", "homemade.csv",
    "iceman.csv", "kid.csv", "omopo.csv", "otto.csv", "rasul.csv", "snowball.csv", "validol.csv", "yozef.csv",
    "moisha.csv", "kaban.csv", "rodriges.csv", "man.csv", "square.csv", "fur.csv", "smoked.csv", "billybob.csv",
]

SHARD_B_CANDIDATES = [
    "lumumba.csv", "mamba.csv", "mgonzo.csv", "legbajunior.csv", "zvongendaba.csv", "gazdrubal.csv",
    "kruger.csv", "nyamba.csv", "abubakar.csv", "arbi.csv", "agronom.csv", "wargun.csv",
    "gunterklein.csv", "clausschultz.csv", "aryancent_q_white_conrabandist.csv", "aryantown_barb_weapon_guard.csv",
    "aryaneast_q_black_na_glavae_adolf.csv", "aryaneast_q_black_alkash.csv",
    "aryannor_q_black_na_glavan.csv", "aryanwest_q_black_na_glavaw.csv", "aryanwest_f_black_roma.csv",
    "blvill_f_planter.csv", "blvill_q_black_spor2.csv", "bldance_f_2_watchman.csv",
    "upgrade_item_q_collection1.csv", "upgrade_item_q_collection2.csv", "upgrade_item_q_collection3.csv",
    "upgrade_item_q_collection4.csv", "upgrade_item_q_collection5.csv",
    "training_q_add_stats.csv", "training_q_bar.csv", "training_q_bigg.csv", "training_q_rep.csv",
    "apumba.csv", "jimbob.csv",
]

SHARD_C_CANDIDATES = [
    "norcity_q_yellow_killmaster.csv", "norcity_q_black_aungar.csv", "norcity_q_black_narkot.csv",
    "norcity_q_helpern.csv", "norcity_black_oldman.csv", "sod_sou_q_navod.csv",
    "aryannor_q_yellow_klient.csv", "aryanwest_q_yellow_hi_torgash.csv", "yelvill_q_yellow_kuznes.csv",
    "ilin.csv", "tsishe.csv", "u_u.csv", "yharbor_yellow_bich01.csv",
    "nor_a_croupier01.csv", "nor_a_walker04.csv", "nor_a_woman_walker01.csv", "nor_a_black_woman_walker01.csv",
    "prod_a_black_hammer01.csv", "prod_a_fur_ghoust.csv", "q_prodzone_workerou.csv",
    "dep_ammo_q_medikit.csv", "bich_b_01.csv", "bich_d_01.csv", "bich_k_01.csv", "bich_s_01.csv",
    "arrival_to_steller_island.csv", "delivery_boar_to_prodzone.csv", "prichastije.csv",
    "guttenberg_game_over.csv", "boar_stroibat.csv", "convoy_through_works.csv",
    "crashsite_crashsite_start.csv", "shipcave_consgrou_start.csv", "final_final_start.csv", "final_final_killall.csv",
    "r_prodzone.csv", "r_cannibals.csv", "r_forest_willage.csv", "r_n_black.csv", "r_n_yellow.csv",
    "r_s_black.csv", "r_s_yellow.csv", "r_npc.csv", "r_white.csv",
]

def build_shard(candidates, target_lines=880):
    chosen = []
    total = 0
    for fn in candidates:
        if fn in R3_ALREADY_READ or fn in clones:
            continue
        p = os.path.join(BUILT, fn)
        if not os.path.exists(p):
            continue
        n = count_lines(fn)
        if n == 0:
            continue
        if total + n > target_lines + 160 and total >= target_lines - 80:
            continue
        chosen.append((fn, n))
        total += n
        if total >= target_lines:
            break
    return chosen, total

sa, ta = build_shard(SHARD_A_CANDIDATES, 860)
sb, tb = build_shard(SHARD_B_CANDIDATES, 880)
sc, tc = build_shard(SHARD_C_CANDIDATES, 860)

out = {"shard_a": sa, "shard_b": sb, "shard_c": sc, "totals": [ta, tb, tc], "grand_total": ta + tb + tc}
os.makedirs(os.path.join(ROOT, "work", "r4_codex"), exist_ok=True)
json.dump(out, open(os.path.join(ROOT, "work", "r4_codex", "shards.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print(f"Shard A: {len(sa)} files, {ta} lines")
print(f"Shard B: {len(sb)} files, {tb} lines")
print(f"Shard C: {len(sc)} files, {tc} lines")
print(f"GRAND TOTAL: {len(sa)+len(sb)+len(sc)} fresh files, {ta+tb+tc} physical lines (~{(ta+tb+tc)/1020:.2f}x Round 3)")
