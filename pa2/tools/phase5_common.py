"""Shared Phase 5 inputs, format checks, and archive readback."""
import csv
import hashlib
import io
import os
import re
import struct
import unicodedata
from collections import defaultdict
from pathlib import Path

from extract_all_texts import L10N, ROOT, SOURCE, STAGES, read_json
from pak_tool import ENTRY_SIZE, read_entry_bytes, read_index

DIST = ROOT / "dist"
WORK = ROOT / "work"
GAME = Path(r"D:\steam\steamapps\common\PlanetAlcatraz2")
ARCHIVE = DIST / "media99.bm"
DDS_NAMES = frozenset(f"{stem}.dds" for stem in (
    "mainmenu", "gui_char", "startsplash", "logo_corner",
    "minigames_21", "minigames_bones", "minigames_roulette",
))
NEWLINES = re.compile(r"\r\n|\r|\n")
HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_corpus():
    extracted = L10N / "extracted"
    summary = read_json(extracted / "extract_summary.json")
    tables = read_json(extracted / "column_audit.json")["files"]
    cells = read_json(extracted / "cell_map.json")["cells"]
    by_file = defaultdict(list)
    coordinates = set()
    for cell in cells:
        name = cell["file"]
        coordinate = name, cell["row_idx"], cell["col_idx"]
        require(Path(name).name == name and coordinate not in coordinates,
                f"Invalid or duplicate mapping: {coordinate}")
        coordinates.add(coordinate)
        by_file[name].append(cell)
    require(len(cells) == summary["total_translatable_cells"] == 26047, "Unexpected mapped cell count")
    require(len(by_file) == summary["translated_files"] == 435, "Unexpected text file count")
    require(by_file.keys() == {name for name, meta in tables.items() if meta["status"] == "translate"},
            "Cell map and column audit list different text files")
    return by_file, tables, summary


def load_translations(by_file, summary):
    translations = {}
    batches = 0
    for stage in STAGES:
        paths = sorted((L10N / f"zh_{stage}").glob("*.json"))
        expected = summary["stages"][stage]["batches"]
        require([p.stem for p in paths] == [f"{stage}_{i:04d}" for i in range(1, expected + 1)],
                f"Unexpected translation batch inventory: {stage}")
        for path in paths:
            batches += 1
            for entry in read_json(path):
                key, value = entry["id"], entry["zh"]
                require(key.startswith(stage + "-") and key not in translations,
                        f"{path.name}: invalid or duplicate ID {key}")
                require(isinstance(value, str) and value.strip(), f"{key}: empty translation")
                translations[key] = value
    expected_ids = {cell["id"] for group in by_file.values() for cell in group}
    require(batches == 206 and translations.keys() == expected_ids,
            "Translation IDs or batch count differ from the cell map")
    overrides = read_json(L10N / "manual_overrides.json")["overrides"]
    require(len(overrides) == 2630 and overrides.keys() <= translations.keys(),
            "Unexpected final override inventory")
    for key, entry in overrides.items():
        value = entry["zh"]
        require(isinstance(value, str) and value.strip(), f"{key}: empty final override")
        translations[key] = value
    return translations


def source_bytes(name, meta):
    raw = (SOURCE / name).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == meta["source_sha256"], f"{name}: original snapshot changed")
    return raw


def records(text, delimiter):
    stream = io.StringIO(text, newline="")
    if delimiter is None:
        return [[line.rstrip("\r\n")] for line in stream]
    require(delimiter in {",", ";"}, f"Unexpected CSV delimiter {delimiter!r}")
    return list(csv.reader(stream, delimiter=delimiter, strict=True))


def checked_text(name, original, payload, meta):
    require(not payload.startswith(b"\xef\xbb\xbf"), f"{name}: UTF-8 BOM")
    before = original.decode(meta["encoding"])
    after = payload.decode("utf-8")
    require('\\"' not in after, f"{name}: C-style quote escape")
    require(NEWLINES.findall(before) == NEWLINES.findall(after), f"{name}: physical line endings differ")
    old_rows = records(before, meta["delimiter"])
    new_rows = records(after, meta["delimiter"])
    require(len(old_rows) == len(new_rows), f"{name}: record count differs")
    for index, (old, new) in enumerate(zip(old_rows, new_rows)):
        require(len(old) == len(new), f"{name}: record {index} has {len(new)} columns, expected {len(old)}")
    return old_rows, new_rows


def original_dds():
    pak = str(GAME / "gui.pak")
    index, _ = read_index(pak)
    selected = {entry["name"]: entry for entry in index if entry["name"] in DDS_NAMES}
    require(selected.keys() == DDS_NAMES, "Original gui.pak is missing UI textures")
    return {name: read_entry_bytes(pak, entry) for name, entry in selected.items()}


def checked_dds(name, payload, original):
    require(len(payload) == len(original), f"{name}: DDS size differs from gui.pak")
    require(payload[:128] == original[:128] and payload[:4] == b"DDS "
            and payload[84:88] in {b"DXT1", b"DXT5"}, f"{name}: unexpected DDS header")


def archive_members(path, expected_names):
    entries, reserved = read_index(str(path))
    names = {entry["name"] for entry in entries}
    require(reserved == 0 and len(entries) == len(names) == 442 and names == expected_names,
            "Unexpected media99.bm directory")
    result = {}
    next_offset = 8 + len(entries) * ENTRY_SIZE
    for entry in entries:
        name = entry["name"]
        require(entry["offset"] == next_offset and entry["comp"] == 1,
                f"{name}: invalid archive entry layout")
        data = read_entry_bytes(str(path), entry)
        require(len(data) == entry["usize"], f"{name}: archive unpacked size differs")
        result[name] = data
        next_offset += entry["csize"]
    require(next_offset == path.stat().st_size, "Archive contains trailing data")
    return result


def font_covers(path, characters):
    """Check Microsoft YaHei's first TTC face using Unicode cmap formats 4 and 12."""
    data = path.read_bytes()

    def u16(offset):
        return struct.unpack_from(">H", data, offset)[0]

    def u32(offset):
        return struct.unpack_from(">I", data, offset)[0]

    face = u32(12) if data[:4] == b"ttcf" else 0
    tables = {data[p:p + 4]: u32(p + 8)
              for p in range(face + 12, face + 12 + 16 * u16(face + 4), 16)}
    cmap = tables[b"cmap"]
    missing = {ord(char) for char in characters}
    for entry in range(cmap + 4, cmap + 4 + 8 * u16(cmap + 2), 8):
        platform, encoding, offset = struct.unpack_from(">HHI", data, entry)
        if platform != 0 and (platform, encoding) not in {(3, 1), (3, 10)}:
            continue
        start = cmap + offset
        if u16(start) == 4:
            count = u16(start + 6) // 2
            ends = start + 14
            starts = ends + count * 2 + 2
            deltas = starts + count * 2
            offsets = deltas + count * 2
            for i in range(count):
                step = 2 * i
                low, high = u16(starts + step), u16(ends + step)
                delta, offset = u16(deltas + step), u16(offsets + step)
                for point in range(low, high + 1):
                    glyph = u16(offsets + step + offset + 2 * (point - low)) if offset else point
                    if glyph and (glyph + delta) & 0xffff:
                        missing.discard(point)
        elif u16(start) == 12:
            for i in range(u32(start + 12)):
                low, high, glyph = struct.unpack_from(">III", data, start + 16 + 12 * i)
                missing.difference_update(range(low + (glyph == 0), high + 1))
        if not missing:
            break
    return sorted(map(chr, missing))


def glyph_report(texts):
    printable = {char for text in texts for char in text
                 if unicodedata.category(char)[0] not in {"C", "Z"}}
    fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    font = next((fonts / name for name in ("msyh.ttc", "msyhbd.ttc") if (fonts / name).is_file()), None)
    require(font is not None, "Microsoft YaHei TTC is missing")
    missing = font_covers(font, printable)
    return {"font": str(font), "unique_han": sum(bool(HAN.fullmatch(c)) for c in printable),
            "unique_printable": len(printable), "missing_glyphs": len(missing), "missing": missing}
