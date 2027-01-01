#!/usr/bin/env python3
"""
Pre-pack validator, property-based formatter fuzzer, zero-missing-glyph checker,
UTF-8 CSV rebuilder, and media99.bm patch builder for Planet Alcatraz ZH.
"""
import csv
import glob
import json
import os
import re
import struct
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pa_csv
import pak_tool
import codex_worker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIG_DIR = os.path.join(ROOT, "orig_ru", "files")
BUILD_CSV_DIR = os.path.join(ROOT, "work", "built_files")
DIST_DIR = os.path.join(ROOT, "dist")

RE_INTERNAL_DIALOG = re.compile(r"^dialog\s+[A-Za-z0-9_]+$", re.IGNORECASE)
RE_PRINTF_TOKEN = re.compile(r"%(?:\d+\$)?[-+#0 ]*(?:\d+|\*)?(?:\.(?:\d+|\*))?[hlL]?([diuoxXfFeEgGaAcspn%])")


def fuzz_printf_string(s: str):
    """Property-based dry-run fuzzing of printf-style format strings with edge-case arguments."""
    specs = []
    for m in RE_PRINTF_TOKEN.finditer(s):
        conv = m.group(1)
        if conv != "%":
            specs.append((m.group(0), conv))
    if not specs:
        return None

    # Convert C printf spec to Python-compatible % format for dry-run check
    py_fmt = re.sub(r"%(?:\d+\$)?([-+#0 ]*(?:\d+)?(?:\.\d+)?)[hlL]?([diuoxXfFeEgGaAcs])", r"%\1\2", s)
    # Test 5 boundary argument tuples
    edge_sets = [
        {"i": 0, "f": 0.0, "s": ""},
        {"i": -999, "f": -99.9, "s": "测试"},
        {"i": 99999999, "f": 99999.95, "s": "超长角色名字测试测试测试"},
        {"i": 1, "f": 50.5, "s": "50% <tag> {test}"},
        {"i": 42, "f": 3.14, "s": "野猪"},
    ]
    for es in edge_sets:
        args = []
        for _, conv in specs:
            if conv in "diuoxX":
                args.append(es["i"])
            elif conv in "fFeEgGaA":
                args.append(es["f"])
            elif conv == "c":
                args.append("A")
            else:
                args.append(es["s"])
        try:
            _ = py_fmt % tuple(args)
        except Exception as ex:
            return f"printf_fuzz_failed({ex}): {s!r}"
    return None


def load_ttf_cmap(font_path: str) -> set:
    """Parse TrueType/TTC cmap (format 4 & 12) to collect all supported Unicode codepoints."""
    with open(font_path, "rb") as f:
        data = f.read()
    cps = set()

    def parse_sfnt(offset):
        num_tables = struct.unpack_from(">H", data, offset + 4)[0]
        cmap_off = None
        for i in range(num_tables):
            rec = offset + 12 + i * 16
            tag = data[rec : rec + 4]
            if tag == b"cmap":
                cmap_off = struct.unpack_from(">I", data, rec + 8)[0]
                break
        if cmap_off is None:
            return
        num_sub = struct.unpack_from(">H", data, cmap_off + 2)[0]
        for i in range(num_sub):
            sr = cmap_off + 4 + i * 8
            pid, eid, sub_off = struct.unpack_from(">HHI", data, sr)
            if not ((pid == 3 and eid in (1, 10)) or pid == 0):
                continue
            p = cmap_off + sub_off
            fmt = struct.unpack_from(">H", data, p)[0]
            if fmt == 4:
                seg_cnt = struct.unpack_from(">H", data, p + 6)[0] // 2
                end_off = p + 14
                start_off = end_off + seg_cnt * 2 + 2
                delta_off = start_off + seg_cnt * 2
                range_off = delta_off + seg_cnt * 2
                for s in range(seg_cnt):
                    ec = struct.unpack_from(">H", data, end_off + s * 2)[0]
                    sc = struct.unpack_from(">H", data, start_off + s * 2)[0]
                    delta = struct.unpack_from(">h", data, delta_off + s * 2)[0]
                    ro = struct.unpack_from(">H", data, range_off + s * 2)[0]
                    if sc == 0xFFFF and ec == 0xFFFF:
                        continue
                    for c in range(sc, ec + 1):
                        if ro == 0:
                            gid = (c + delta) & 0xFFFF
                        else:
                            g_addr = range_off + s * 2 + ro + (c - sc) * 2
                            gid = struct.unpack_from(">H", data, g_addr)[0]
                            if gid:
                                gid = (gid + delta) & 0xFFFF
                        if gid != 0:
                            cps.add(c)
            elif fmt == 12:
                ng = struct.unpack_from(">I", data, p + 12)[0]
                for g in range(ng):
                    sc, ec, _ = struct.unpack_from(">III", data, p + 16 + g * 12)
                    for c in range(sc, min(ec + 1, 0x110000)):
                        cps.add(c)

    if data[:4] == b"ttcf":
        nfonts = struct.unpack_from(">I", data, 8)[0]
        for i in range(nfonts):
            foff = struct.unpack_from(">I", data, 12 + i * 4)[0]
            parse_sfnt(foff)
    else:
        parse_sfnt(0)
    return cps


def sanitize_zh_quotes(zh: str) -> str:
    """Ensure raw ASCII double quotes in prose are converted cleanly to Chinese quotes, preserving tags."""
    if '"' not in zh:
        return zh
    # Pairwise replace ASCII " with “ and ”
    out = []
    open_q = True
    for ch in zh:
        if ch == '"':
            out.append("“" if open_q else "”")
            open_q = not open_q
        else:
            out.append(ch)
    return "".join(out)


def load_all_translations():
    with open(os.path.join(ROOT, "l10n", "core_zh", "all_core_flat.json"), encoding="utf-8") as f:
        core_zh = json.load(f)

    prose_zh = {}
    for p in sorted(glob.glob(os.path.join(ROOT, "l10n", "batches_prose", "*.json"))):
        if p.endswith(".partial.json"):
            continue
        with open(p, encoding="utf-8") as f:
            prose_zh.update(json.load(f))

    # Optional manual local polish overrides (applied last, highest priority)
    override_path = os.path.join(ROOT, "l10n", "manual_overrides.json")
    if os.path.exists(override_path):
        with open(override_path, encoding="utf-8") as f:
            ov = json.load(f)
        core_zh.update(ov.get("core", {}))
        prose_zh.update(ov.get("prose", {}))

    return core_zh, prose_zh


def main():
    os.makedirs(BUILD_CSV_DIR, exist_ok=True)
    os.makedirs(DIST_DIR, exist_ok=True)

    core_zh, prose_zh = load_all_translations()

    with open(os.path.join(ROOT, "l10n", "extracted", "core_dedup.json"), encoding="utf-8") as f:
        core_dedup = json.load(f)
    with open(os.path.join(ROOT, "l10n", "extracted", "dialogues.json"), encoding="utf-8") as f:
        dlgs = json.load(f)
    with open(os.path.join(ROOT, "l10n", "extracted", "dialogue_clones.json"), encoding="utf-8") as f:
        clone_map = json.load(f)
    with open(os.path.join(ROOT, "l10n", "extracted", "cutscenes.json"), encoding="utf-8") as f:
        cuts = json.load(f)
    with open(os.path.join(ROOT, "l10n", "extracted", "cutscene_dedup_map.json"), encoding="utf-8") as f:
        cut_dedup = json.load(f)
    with open(os.path.join(ROOT, "l10n", "extracted", "barks.json"), encoding="utf-8") as f:
        barks = json.load(f)
    with open(os.path.join(ROOT, "l10n", "extracted", "bark_dedup_map.json"), encoding="utf-8") as f:
        bark_dedup = json.load(f)

    hard_errors = []
    all_zh_chars = set()
    built_files = {}  # arc_name -> utf8 bytes

    # --- 1. Rebuild 13 Core CSVs ---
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

    # Build lookup for deduped core tables: (fn, col, ru) -> zh
    dedup_lookup = {}
    for fn in ("humans.csv", "buildings.csv", "objects.csv", "static.csv", "monsters.csv"):
        for it in core_dedup[fn]:
            if it["id"] in core_zh:
                dedup_lookup[(fn, it["col"], it["ru"])] = core_zh[it["id"]]

    for fn, (cols, delim) in core_specs.items():
        orig_raw = open(os.path.join(ORIG_DIR, fn), "rb").read().decode("cp1251")
        rows = pa_csv.parse_pa_csv_text(orig_raw, delim)
        hdr = rows[0]
        col_indices = [(c, hdr.index(c)) for c in cols]
        out_lines = [delim.join(pa_csv.format_pa_csv_field(c, delim, use_bs_quote=False) for c in hdr)]

        for r_idx, r in enumerate(rows[1:], start=1):
            new_r = list(r)
            sid = r[0].strip() if r else ""
            for cname, cidx in col_indices:
                if cidx < len(r) and r[cidx].strip():
                    ru = r[cidx]
                    if not sid and fn in ("items.csv", "monsters.csv", "buildings.csv", "humans.csv", "objects.csv", "static.csv"):
                        continue
                    if fn == "static.csv" and ru.strip().lower() == "x":
                        continue
                    if fn in ("humans.csv", "buildings.csv", "objects.csv", "static.csv", "monsters.csv"):
                        zh = dedup_lookup.get((fn, cname, ru))
                    else:
                        zh = core_zh.get(f"{fn}:{r_idx}:{cname}")
                    if not zh:
                        hard_errors.append(f"MISSING_CORE: {fn}:{r_idx}:{cname} ru={ru[:40]!r}")
                        continue
                    zh = sanitize_zh_quotes(zh)
                    errs = codex_worker.validate_entry(ru, zh)
                    if errs:
                        hard_errors.append(f"VAL_CORE {fn}:{r_idx}:{cname}: {errs}")
                    fz = fuzz_printf_string(zh)
                    if fz:
                        hard_errors.append(f"FUZZ_CORE {fn}:{r_idx}:{cname}: {fz}")
                    new_r[cidx] = zh
                    all_zh_chars.update(zh)
            out_lines.append(delim.join(pa_csv.format_pa_csv_field(cell, delim, use_bs_quote=False) for cell in new_r))

        content = "\r\n".join(out_lines) + "\r\n"
        # Strict RFC-4180 csv.reader round-trip check against original RU table
        orig_rfc = list(csv.reader(orig_raw.splitlines(), delimiter=delim))
        new_rfc = list(csv.reader(content.splitlines(), delimiter=delim))
        if len(orig_rfc) != len(new_rfc):
            hard_errors.append(f"CSV_RFC_ROWCOUNT {fn}: {len(new_rfc)} != {len(orig_rfc)}")
        else:
            for ri, (oa, nb) in enumerate(zip(orig_rfc, new_rfc), start=1):
                if len(oa) != len(nb):
                    hard_errors.append(f"CSV_RFC_COLCOUNT {fn}:L{ri}: {len(nb)} != {len(oa)}")
                    break
        rt_rows = pa_csv.parse_pa_csv_text(content, delim)
        if len(rt_rows) != len(rows):
            hard_errors.append(f"CSV_RT_ROWCOUNT {fn}: {len(rt_rows)} != {len(rows)}")
        built_files[fn] = content.encode("utf-8")

    # --- 2. Rebuild credits.txt ---
    orig_credits = open(os.path.join(ORIG_DIR, "credits.txt"), "rb").read().decode("cp1251").splitlines()
    out_credits = []
    for idx, ln in enumerate(orig_credits):
        if ln.strip():
            zh = core_zh.get(f"credits.txt:{idx}")
            if not zh:
                hard_errors.append(f"MISSING_CREDITS: line {idx}")
                zh = ln
            out_credits.append(zh)
            all_zh_chars.update(zh)
        else:
            out_credits.append("")
    built_files["credits.txt"] = ("\r\n".join(out_credits) + "\r\n").encode("utf-8")

    # --- 3. Rebuild 374 Dialogue CSVs ---
    # Map canonical file's (strid -> zh) so clones get exact 1:1 translation
    canon_strid_zh = {}
    for d in dlgs:
        fn = d["file"]
        if fn in clone_map:
            continue
        mp = {}
        for e in d["entries"]:
            if RE_INTERNAL_DIALOG.match(e["ru"].strip()):
                continue
            if e["id"] in prose_zh:
                mp[e["strid"]] = prose_zh[e["id"]]
        canon_strid_zh[fn] = mp

    for d in dlgs:
        fn = d["file"]
        orig_raw = open(os.path.join(ORIG_DIR, fn), "rb").read().decode("cp1251")
        rows = pa_csv.parse_pa_csv_text(orig_raw, ",")
        out_lines = ["STRID,TEXT"]
        src_fn = clone_map.get(fn, fn)
        for r_idx, r in enumerate(rows[1:], start=1):
            if len(r) < 2:
                out_lines.append(",".join(r))
                continue
            sid, ru = r[0], r[1]
            if not ru.strip() or RE_INTERNAL_DIALOG.match(ru.strip()):
                out_lines.append(f'{sid},{pa_csv.format_pa_csv_field(ru, ",", force_quote=True)}')
                continue
            zh = prose_zh.get(f"{fn}:{r_idx}") if fn not in clone_map else canon_strid_zh.get(src_fn, {}).get(sid.strip())
            if not zh:
                hard_errors.append(f"MISSING_DLG: {fn}:{r_idx} ({sid}) ru={ru[:40]!r}")
                zh = ru
            else:
                zh = sanitize_zh_quotes(zh)
                errs = codex_worker.validate_entry(ru, zh)
                if errs:
                    hard_errors.append(f"VAL_DLG {fn}:{r_idx}: {errs}")
                fz = fuzz_printf_string(zh)
                if fz:
                    hard_errors.append(f"FUZZ_DLG {fn}:{r_idx}: {fz}")
                all_zh_chars.update(zh)
            out_lines.append(f'{sid},{pa_csv.format_pa_csv_field(zh, ",", force_quote=True)}')
        content = "\r\n".join(out_lines) + "\r\n"
        rt_rows = pa_csv.parse_pa_csv_text(content, ",")
        if len(rt_rows) != len(rows):
            hard_errors.append(f"CSV_RT_DLG {fn}: {len(rt_rows)} != {len(rows)}")
        built_files[fn] = content.encode("utf-8")

    # --- 4. Rebuild 441 Cutscene CSVs (CHAR;PHRASE;TEXT) ---
    for c in cuts:
        fn = c["file"]
        orig_raw = open(os.path.join(ORIG_DIR, fn), "rb").read().decode("cp1251")
        rows = pa_csv.parse_pa_csv_text(orig_raw, ";")
        out_lines = ["CHAR;PHRASE;TEXT"]
        for r_idx, r in enumerate(rows[1:], start=1):
            if len(r) < 3 or not r[2].strip():
                out_lines.append(";".join(r))
                continue
            ch, ph, ru = r[0], r[1], r[2]
            cid = cut_dedup.get(f"{fn}:{r_idx}")
            zh = prose_zh.get(cid) if cid else None
            if not zh:
                hard_errors.append(f"MISSING_CUT: {fn}:{r_idx} cid={cid}")
                zh = ru
            else:
                zh = sanitize_zh_quotes(zh)
                # Ensure no raw ASCII semicolon breaks CHAR;PHRASE;TEXT
                zh = zh.replace(";", "；")
                errs = codex_worker.validate_entry(ru, zh)
                if errs:
                    hard_errors.append(f"VAL_CUT {fn}:{r_idx}: {errs}")
                all_zh_chars.update(zh)
            out_lines.append(f"{ch};{ph};{zh}")
        content = "\r\n".join(out_lines) + "\r\n"
        rt_rows = pa_csv.parse_pa_csv_text(content, ";")
        if len(rt_rows) != len(rows):
            hard_errors.append(f"CSV_RT_CUT {fn}: {len(rt_rows)} != {len(rows)}")
        built_files[fn] = content.encode("utf-8")

    # --- 5. Rebuild 11 Bark CSVs (r_*.csv) ---
    for b in barks:
        fn = b["file"]
        orig_raw = open(os.path.join(ORIG_DIR, fn), "rb").read().decode("cp1251")
        rows = pa_csv.parse_pa_csv_text(orig_raw, ",")
        hdr = rows[0]
        p_cols = [(c, i) for i, c in enumerate(hdr) if c.lower().startswith("phrase")]
        out_lines = [",".join(hdr)]
        for r_idx, r in enumerate(rows[1:], start=1):
            new_r = list(r)
            for cname, cidx in p_cols:
                if cidx < len(r) and r[cidx].strip():
                    ru = r[cidx]
                    bid = bark_dedup.get(f"{fn}:{r_idx}:{cname}")
                    zh = prose_zh.get(bid) if bid else None
                    if not zh:
                        hard_errors.append(f"MISSING_BARK: {fn}:{r_idx}:{cname}")
                        continue
                    zh = sanitize_zh_quotes(zh)
                    errs = codex_worker.validate_entry(ru, zh)
                    if errs:
                        hard_errors.append(f"VAL_BARK {fn}:{r_idx}:{cname}: {errs}")
                    new_r[cidx] = zh
                    all_zh_chars.update(zh)
            # Also handle original Russian dev typo where spoken bark landed in fun3 (r_cannibals.csv:92)
            for cidx, cell in enumerate(new_r):
                cname = hdr[cidx] if cidx < len(hdr) else ""
                if not cname.lower().startswith("phrase") and any("\u0400" <= ch <= "\u04ff" for ch in cell):
                    ov_key = f"{fn}:{r_idx}:{cname}"
                    zh_ov = prose_zh.get(ov_key)
                    if zh_ov:
                        new_r[cidx] = sanitize_zh_quotes(zh_ov)
                        all_zh_chars.update(new_r[cidx])
                    else:
                        hard_errors.append(f"UNTRANSLATED_BARK_OTHER_COL: {ov_key} -> {cell!r}")
            out_lines.append(",".join(pa_csv.format_pa_csv_field(cell, ",", use_bs_quote=False) for cell in new_r))
        content = "\r\n".join(out_lines) + "\r\n"
        rt_rows = pa_csv.parse_pa_csv_text(content, ",")
        if len(rt_rows) != len(rows):
            hard_errors.append(f"CSV_RT_BARK {fn}: {len(rt_rows)} != {len(rows)}")
        built_files[fn] = content.encode("utf-8")

    # --- 6. Zero-Missing-Glyph Check against Windows Microsoft YaHei + Verdana ---
    font_cps = set()
    for fp in [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\verdana.ttf", r"C:\Windows\Fonts\simhei.ttf"]:
        if os.path.exists(fp):
            font_cps |= load_ttf_cmap(fp)
    missing_glyphs = sorted(
        c for c in all_zh_chars
        if ord(c) > 0x20 and ord(c) not in font_cps
    )
    if missing_glyphs:
        hard_errors.append(f"MISSING_GLYPHS ({len(missing_glyphs)}): {''.join(missing_glyphs[:30])}")

    # --- 7. Include localized baked UI DDS textures if present ---
    ui_dir = os.path.join(ROOT, "l10n", "ui_dds")
    ui_added = []
    if os.path.isdir(ui_dir):
        for fn in sorted(os.listdir(ui_dir)):
            if fn.lower().endswith(".dds"):
                with open(os.path.join(ui_dir, fn), "rb") as f:
                    built_files[fn] = f.read()
                ui_added.append(fn)

    print(f"=== BUILD & VALIDATION REPORT ===")
    print(f"Total files prepared: {len(built_files)} (UI DDS: {ui_added})")
    print(f"Unique rendered characters: {len(all_zh_chars)}, Missing glyphs: {len(missing_glyphs)}")
    print(f"Hard validation errors: {len(hard_errors)}")
    if hard_errors:
        with open(os.path.join(ROOT, "work", "build_errors.log"), "w", encoding="utf-8") as ef:
            ef.write("\n".join(hard_errors))
        for e in hard_errors[:30]:
            print("  ERR:", e)
        print("BLOCKED EXPORT due to hard validation errors (see work/build_errors.log)")
        sys.exit(1)

    # Write individual built files for inspection + pack media99.bm
    for fn, data in built_files.items():
        with open(os.path.join(BUILD_CSV_DIR, fn), "wb") as f:
            f.write(data)

    out_bm = os.path.join(DIST_DIR, "media99.bm")
    cnt, sz = pak_tool.pack_files(list(built_files.items()), out_bm, compress=True)
    print(f"SUCCESS! Packed {cnt} files -> {out_bm} ({sz/1024:.1f} KB)")


if __name__ == "__main__":
    main()
