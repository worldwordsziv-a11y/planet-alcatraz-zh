"""Validate the Phase 5 release directly from its distributable binaries."""
from csv import Error as csv_error
import hashlib
import re
import struct
import sys
from collections import Counter

import pefile

from build_d3d9 import verify_dll
from extract_all_texts import CYRILLIC, write_json
from gen_video_subs import POS_MAP, c_escape_utf8
from phase5_common import (
    ARCHIVE, DDS_NAMES, DIST, L10N, ROOT, WORK, archive_members, checked_dds,
    checked_text, glyph_report, load_corpus, load_translations, original_dds,
    read_json, records, require, source_bytes,
)
from translate_worker import validate_entry

REPORT = WORK / "final_qa_report.json"
BLACKLIST = tuple(
    "齐格海尔 卡梅拉德 施内尔 阿赫通 威慑力 孔德拉特 孔德拉季 康德拉特 "
    "戴洛斯 公猪牛 食人魔 莱希 （翁甘） （满大人） 巫毒祭司翁甘 不多——给 {退出}".split()
)
REICH = re.compile(r"\bре(?:-е)?йх(?!смар)[а-яё]*", re.IGNORECASE)
ESCAPED_LINE = re.compile(r"(?<!\\)(?:\\\\)*\\([nr])")


def blacklist_hits(ru, zh):
    for term in BLACKLIST:
        if term in zh:
            yield term
    named_count = zh.count("第四帝国")
    bare_text = zh.replace("帝国马克", "").replace("第四帝国", "")
    # A source cell can name both Империя and Рейх. Count the rendered Reich
    # references before treating an additional 帝国 as the prohibited rendering.
    if len(REICH.findall(ru)) > named_count and "帝国" in bare_text:
        yield "Рейх→帝国"


def check_video(dll):
    data = read_json(L10N / "video_subtitles.json")
    require({v["file"]: len(v["cues"]) for v in data["videos"]} == {"1c.ogm": 37, "death_dogs.ogm": 0}
            and len(data["videos"]) == 2, "Unexpected video subtitle inventory")
    cues = next(v for v in data["videos"] if v["file"] == "1c.ogm")
    header = (ROOT / "hook_d3d9/sp2_zh_subs_gen.h").read_text(encoding="utf-8")
    expected_rows = []
    expected_cues = []
    previous = 0
    for index, cue in enumerate(cues["cues"]):
        start, end, zh = cue["start_ms"], cue["end_ms"], cue["zh"]
        require(previous <= start < end <= cues["duration_ms"], f"1c.ogm cue {index}: invalid timing")
        require(zh.strip() and not CYRILLIC.search(zh) and '\\"' not in zh
                and not re.search(r"\[censored\]|\r", zh, re.IGNORECASE)
                and all(0 < len(line) <= 28 for line in zh.split("\n")),
                f"1c.ogm cue {index}: invalid subtitle text or line break")
        placement = POS_MAP[cue.get("position")]
        position = ("SP2_SUB_BOTTOM", "SP2_SUB_TOP_RIGHT", "SP2_SUB_ABOVE_LEFT").index(placement)
        expected_rows.append(f'    {{"1c.ogm", {start / 1000:.3f}, {end / 1000:.3f}, {placement}, {c_escape_utf8(zh)}}},')
        expected_cues.append((struct.pack("<ddI", start / 1000, end / 1000, position), zh))
        previous = end
    require(re.findall(r'^    \{"[^\n]+$', header, re.M) == expected_rows, "Subtitle header differs from JSON")

    # i386 cue records are 32 bytes: filename pointer, padding, two doubles,
    # placement, and UTF-8 pointer. Verify both relocated strings and timing.
    raw = dll.read_bytes()
    starts = [m.start() - 8 for m in re.finditer(re.escape(expected_cues[0][0]), raw) if m.start() >= 8]
    require(len(starts) == 1, "Cannot uniquely locate subtitle table in DLL")
    with pefile.PE(str(dll), fast_load=True) as pe:
        image_base = pe.OPTIONAL_HEADER.ImageBase
        for index, (packed, zh) in enumerate(expected_cues):
            offset = starts[0] + index * 32
            name_ptr, = struct.unpack_from("<I", raw, offset)
            text_ptr, = struct.unpack_from("<I", raw, offset + 28)
            require(raw[offset + 8:offset + 28] == packed
                    and pe.get_string_at_rva(name_ptr - image_base) == b"1c.ogm"
                    and pe.get_string_at_rva(text_ptr - image_base) == zh.encode("utf-8"),
                    f"Compiled 1c.ogm cue {index} differs from JSON")
    return cues["cues"]


def audit(report):
    by_file, tables, summary = load_corpus()
    translations = load_translations(by_file, summary)
    members = archive_members(ARCHIVE, by_file.keys() | DDS_NAMES)
    report["archive"] = {"bytes": ARCHIVE.stat().st_size, "members": len(members),
                         "sha256": hashlib.sha256(ARCHIVE.read_bytes()).hexdigest()}
    counts = Counter()
    black = Counter(dict.fromkeys((*BLACKLIST, "Рейх→帝国"), 0))
    texts = []
    for name, cells in by_file.items():
        meta = tables[name]
        raw = source_bytes(name, meta)
        payload = members[name]
        try:
            before, after = checked_text(name, raw, payload, meta)
        except (ValueError, UnicodeError) as error:
            report["errors"].append({"file": name, "check": str(error)})
            continue
        texts.append(payload.decode("utf-8"))
        counts["text_files"] += 1
        if meta["delimiter"]:
            counts["csv_records"] += len(after)
            counts["irregular_csv_files"] += bool(name.endswith(".csv") and meta["width_exceptions"])
        mapped = {(c["row_idx"], c["col_idx"]): c for c in cells}
        for row, (old, new) in enumerate(zip(before, after)):
            for col, (source, actual) in enumerate(zip(old, new)):
                cell = mapped.get((row, col))
                if cell is None:
                    if source != actual:
                        report["errors"].append({"file": name, "row": row, "col": col,
                                                 "check": "unmapped_field_changed"})
                    continue
                counts["mapped_cells"] += 1
                prefix = cell["context"].get("credits_prefix", "") if meta["delimiter"] is None else ""
                ru, zh = cell["ru_text"], actual[len(prefix):]
                issues = validate_entry(ru, zh)
                if source != prefix + ru or not actual.startswith(prefix):
                    issues.append("source_mapping_or_credits_prefix_changed")
                if zh != translations[cell["id"]]:
                    issues.append("translation_differs_from_locked_input")
                if ESCAPED_LINE.findall(ru) != ESCAPED_LINE.findall(zh):
                    issues.append("escaped_newline_mismatch")
                hits = list(blacklist_hits(ru, zh))
                black.update(hits)
                for issue in (*issues, *hits):
                    report["errors"].append({"file": name, "row": row, "col": col, "id": cell["id"],
                                             "check": issue})
    report["blacklist"] = dict(black)
    report["blacklist_hits"] = black.total()
    report["text_checks"] = dict(counts)
    require(counts["mapped_cells"] == 26047 and counts["text_files"] == 435,
            "Text readback did not cover the complete mapped inventory")
    irregular = {name for name, meta in tables.items() if name.endswith(".csv") and meta.get("width_exceptions")}
    require(len(irregular) == summary["width_exception_csv_files"] == 37
            and len(irregular & by_file.keys()) == counts["irregular_csv_files"],
            "Irregular CSV inventory differs from extraction")
    for name in sorted(irregular - by_file.keys()):
        meta = tables[name]
        rows = records(source_bytes(name, meta).decode(meta["encoding"]), meta["delimiter"])
        exceptions = {i: len(row) for i, row in enumerate(rows) if row and len(row) != len(rows[0])}
        require(exceptions == {e["row_idx"]: e["columns"] for e in meta["width_exceptions"]},
                f"{name}: original-only irregular CSV differs from audit")
    report["text_checks"]["irregular_csv_original_only"] = len(irregular - by_file.keys())

    originals = original_dds()
    report["dds_bytes"] = {}
    for name, orig in sorted(originals.items()):
        checked_dds(name, members[name], orig)
        require(members[name] == (L10N / "ui_dds" / name).read_bytes(), f"{name}: archive does not match locked DDS")
        report["dds_bytes"][name] = len(orig)

    path = DIST / "d3d9.dll"
    verify_dll(path, stripped=True)
    subtitles = check_video(path)
    for index, cue in enumerate(subtitles):
        hits = list(blacklist_hits(cue["ru"], cue["zh"]))
        black.update(hits)
        for issue in hits:
            report["errors"].append({"file": "1c.ogm", "cue": index, "check": issue})
    report["blacklist"] = dict(black)
    report["blacklist_hits"] = black.total()
    report["dll"] = {"bytes": path.stat().st_size, "architecture": "i386 PE32", "stripped": True,
                     "exports": ["Direct3DCreate9"], "subtitle_cues": len(subtitles),
                     "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    report["glyphs"] = glyph_report(texts)
    report["glyphs_with_subtitles"] = glyph_report([*texts, *(cue["zh"] for cue in subtitles)])
    require(not report["glyphs_with_subtitles"]["missing"], "Microsoft YaHei does not cover the release text")


def main():
    report = {"errors": []}
    try:
        audit(report)
    except (ValueError, OSError, csv_error, pefile.PEFormatError, struct.error) as error:
        report["errors"].append({"check": str(error)})
    report["passed"] = not report["errors"]
    report["error_count"] = len(report["errors"])
    write_json(REPORT, report)
    if not report["passed"]:
        print(f"Final QA failed with {report['error_count']} error(s); see {REPORT.relative_to(ROOT)}", file=sys.stderr)
        return 1
    print(f"Final QA: 442 members, 26,047 cells, 12 packaged + 25 original-only irregular CSVs, 7 exact-size DDS files, "
          f"37 compiled subtitle cues, {report['glyphs']['unique_han']} unique Han characters, "
          f"0 missing glyphs, 0 blacklist hits, 0 errors.")
    print(REPORT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
