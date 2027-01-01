#!/usr/bin/env python3
"""
Extract ALL translatable Russian text from Planet Alcatraz (RU Steam Depot 289422)
using exact pa_csv parser (handles C-style \" and RFC "" escapes with 0 errors).
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pa_csv

ORIG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'orig_ru', 'files')
OUT_DIR  = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'l10n', 'extracted')
os.makedirs(OUT_DIR, exist_ok=True)


def read_cp1251(fn):
    with open(os.path.join(ORIG_DIR, fn), "rb") as f:
        return f.read().decode("cp1251")


def load_humans_meta():
    rows = pa_csv.parse_pa_csv_text(read_cp1251("humans.csv"), ",")
    hdr = rows[0]
    idx_id  = hdr.index("STRID")
    idx_loc = hdr.index("LOC")
    idx_sex = hdr.index("SEX")
    idx_n1  = hdr.index("NAME1")
    idx_n2  = hdr.index("NAME2")
    meta = {}
    for r in rows[1:]:
        if len(r) <= idx_n2:
            continue
        sid = r[idx_id].strip()
        if sid:
            meta[sid.lower()] = {
                "strid": sid,
                "loc": r[idx_loc].strip(),
                "sex": r[idx_sex].strip(),
                "name_en": r[idx_n1].strip(),
                "name_ru": r[idx_n2].strip(),
            }
    return meta


def parse_erd(fn):
    path = os.path.join(ORIG_DIR, fn)
    if not os.path.isfile(path):
        return {}
    with open(path, "rb") as f:
        lines = f.read().decode("cp1251", "replace").splitlines()
    cur_begn = None
    nodes = {}
    cur_node = None
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if ln.startswith("BEGN "):
            cur_begn = ln[5:].strip()
            cur_node = None
        elif ln.startswith("NODE "):
            rest = ln[5:]
            parts = rest.rsplit(",", 1)
            nid = parts[0].strip()
            ntype = parts[1].strip() if len(parts) == 2 else ""
            full_id = f"{cur_begn}_{nid}" if cur_begn is not None else nid
            role = "PLAYER" if ntype == "0" else ("NPC" if ntype == "4" else f"T{ntype}")
            nodes[full_id] = {"role": role, "next": []}
            cur_node = full_id
        elif ln.startswith("LINK ") and cur_node:
            tgt = ln[5:].strip()
            if cur_begn is not None:
                nodes[cur_node]["next"].append(f"{cur_begn}_{tgt}")
    return nodes


def main():
    humans = load_humans_meta()
    csvs = sorted(f for f in os.listdir(ORIG_DIR) if f.lower().endswith(".csv"))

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

    core_items = []
    for fn, (cols, delim) in core_specs.items():
        rows = pa_csv.parse_pa_csv_text(read_cp1251(fn), delim)
        hdr = rows[0]
        col_indices = [(c, hdr.index(c)) for c in cols]
        for r_idx, r in enumerate(rows[1:], start=1):
            sid = r[0].strip() if r else ""
            for cname, cidx in col_indices:
                if cidx < len(r) and r[cidx].strip():
                    val = r[cidx]
                    if not sid and fn in ("items.csv", "monsters.csv", "buildings.csv", "humans.csv", "objects.csv", "static.csv"):
                        continue
                    if fn == "static.csv" and val.strip().lower() == "x":
                        continue
                    core_items.append({
                        "id": f"{fn}:{r_idx}:{cname}",
                        "file": fn,
                        "row": r_idx,
                        "col": cname,
                        "strid": sid,
                        "en_ref": r[hdr.index("NAME1")].strip() if "NAME1" in hdr and hdr.index("NAME1") < len(r) else "",
                        "ru": val,
                    })

    with open(os.path.join(OUT_DIR, "core_tables.json"), "w", encoding="utf-8") as f:
        json.dump(core_items, f, ensure_ascii=False, indent=1)

    # Deduplicated core lookup items (for entity-first translation)
    by_file = {}
    for it in core_items:
        by_file.setdefault(it["file"], []).append(it)
    core_dedup = {}
    for fn, items in by_file.items():
        if fn in ("humans.csv", "buildings.csv", "objects.csv", "static.csv", "monsters.csv"):
            mp = {}
            for it in items:
                k = (it["col"], it["ru"])
                if k not in mp:
                    mp[k] = {
                        "id": f"{fn}|u{len(mp)}",
                        "file": fn,
                        "col": it["col"],
                        "ru": it["ru"],
                        "en_ref": it["en_ref"],
                        "sample_strids": [it["strid"]],
                        "count": 1,
                    }
                else:
                    mp[k]["count"] += 1
                    if len(mp[k]["sample_strids"]) < 3:
                        mp[k]["sample_strids"].append(it["strid"])
            core_dedup[fn] = list(mp.values())
        else:
            core_dedup[fn] = items
    with open(os.path.join(OUT_DIR, "core_dedup.json"), "w", encoding="utf-8") as f:
        json.dump(core_dedup, f, ensure_ascii=False, indent=1)

    # Dialogues
    dlg_files = []
    for fn in csvs:
        if fn.lower() in core_specs or fn.lower() == "_backup.csv":
            continue
        raw = read_cp1251(fn)
        first = raw.splitlines()[0].strip() if raw.splitlines() else ""
        if first != "STRID,TEXT":
            continue
        rows = pa_csv.parse_pa_csv_text(raw, ",")
        base = os.path.splitext(fn)[0]
        erd = parse_erd(base + ".erd")
        hmeta = humans.get(base.lower(), {})
        entries = []
        for r_idx, r in enumerate(rows[1:], start=1):
            if len(r) < 2 or not r[1].strip():
                continue
            sid = r[0].strip()
            entries.append({
                "id": f"{fn}:{r_idx}",
                "row": r_idx,
                "strid": sid,
                "role": erd.get(sid, {}).get("role", "UNKNOWN"),
                "next": erd.get(sid, {}).get("next", [])[:2],
                "ru": r[1],
            })
        if entries:
            dlg_files.append({
                "file": fn,
                "npc_id": base,
                "npc_name_ru": hmeta.get("name_ru", ""),
                "npc_sex": hmeta.get("sex", ""),
                "npc_loc": hmeta.get("loc", ""),
                "count": len(entries),
                "chars": sum(len(e["ru"]) for e in entries),
                "entries": entries,
            })
    with open(os.path.join(OUT_DIR, "dialogues.json"), "w", encoding="utf-8") as f:
        json.dump(dlg_files, f, ensure_ascii=False, indent=1)

    # Cutscenes
    cut_files = []
    for fn in csvs:
        raw = read_cp1251(fn)
        first = raw.splitlines()[0].strip() if raw.splitlines() else ""
        if first != "CHAR;PHRASE;TEXT":
            continue
        rows = pa_csv.parse_pa_csv_text(raw, ";")
        entries = []
        for r_idx, r in enumerate(rows[1:], start=1):
            if len(r) < 3 or not r[2].strip():
                continue
            ch = r[0].strip()
            hm = humans.get(ch.lower(), {})
            entries.append({
                "id": f"{fn}:{r_idx}",
                "row": r_idx,
                "char": ch,
                "char_ru": hm.get("name_ru", ""),
                "char_sex": hm.get("sex", ""),
                "phrase_id": r[1].strip(),
                "ru": r[2],
            })
        if entries:
            cut_files.append({"file": fn, "count": len(entries), "entries": entries})
    with open(os.path.join(OUT_DIR, "cutscenes.json"), "w", encoding="utf-8") as f:
        json.dump(cut_files, f, ensure_ascii=False, indent=1)

    # Barks
    bark_files = []
    for fn in csvs:
        if not fn.lower().startswith("r_"):
            continue
        rows = pa_csv.parse_pa_csv_text(read_cp1251(fn), ",")
        hdr = rows[0]
        p_cols = [(c, i) for i, c in enumerate(hdr) if c.lower().startswith("phrase")]
        cond_cols = [(c, i) for i, c in enumerate(hdr) if not c.lower().startswith(("phrase", "fun"))]
        entries = []
        for r_idx, r in enumerate(rows[1:], start=1):
            conds = [c for c, i in cond_cols if i < len(r) and r[i].strip()]
            for cname, cidx in p_cols:
                if cidx < len(r) and r[cidx].strip():
                    entries.append({
                        "id": f"{fn}:{r_idx}:{cname}",
                        "row": r_idx,
                        "col": cname,
                        "conds": conds,
                        "ru": r[cidx],
                    })
        if entries:
            bark_files.append({"file": fn, "count": len(entries), "entries": entries})
    with open(os.path.join(OUT_DIR, "barks.json"), "w", encoding="utf-8") as f:
        json.dump(bark_files, f, ensure_ascii=False, indent=1)

    print(f"Re-extracted cleanly with pa_csv! Core={len(core_items)}, Dlgs={len(dlg_files)} files, Cuts={len(cut_files)} files, Barks={len(bark_files)} files")


if __name__ == "__main__":
    main()
