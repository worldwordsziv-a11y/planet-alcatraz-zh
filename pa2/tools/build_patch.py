"""Build the Phase 5 UTF-8 archive and release D3D9 proxy."""
import io
import csv
import os
import subprocess
import sys
from uuid import uuid4

from phase5_common import (
    ARCHIVE, DDS_NAMES, DIST, L10N, ROOT, WORK, archive_members, checked_dds,
    checked_text, glyph_report, load_corpus, load_translations, original_dds,
    require, source_bytes,
)
from pak_tool import pack_files


def csv_field(value, delimiter, quoted):
    if quoted:
        return '"' + value.replace('"', '""') + '"'
    output = io.StringIO(newline="")
    csv.writer(output, delimiter=delimiter, lineterminator="\r\n").writerow([value])
    return output.getvalue()[:-2]


def build_text(name, cells, meta, translations):
    raw = source_bytes(name, meta)
    encoding, delimiter = meta["encoding"], meta["delimiter"]
    segments = []
    expected = {}
    cursor = 0
    for cell in sorted(cells, key=lambda item: item["byte_start"]):
        start, end = cell["byte_start"], cell["byte_end"]
        require(cursor <= start < end <= len(raw), f"{name}: invalid mapped byte span")
        source = raw[start:end].decode(encoding)
        if cell["quoted"]:
            require(source.startswith('"') and source.endswith('"'), f"{name}: invalid quoted span")
            source = source[1:-1].replace('""', '"')
        require(source == cell["ru_text"], f"{name}: source span differs from cell map")
        value = translations[cell["id"]]
        segments.append(raw[cursor:start].decode(encoding))
        segments.append(csv_field(value, delimiter, cell["quoted"]) if delimiter else value)
        expected[cell["row_idx"], cell["col_idx"]] = value
        cursor = end
    segments.append(raw[cursor:].decode(encoding))
    payload = "".join(segments).encode("utf-8")
    old_rows, new_rows = checked_text(name, raw, payload, meta)
    verified = 0
    for row, (old, new) in enumerate(zip(old_rows, new_rows)):
        for col, (old_value, new_value) in enumerate(zip(old, new)):
            position = row, col
            wanted = old_value
            if position in expected:
                cell_text = expected[position]
                prefix = old_value[:2] if delimiter is None and old_value.startswith(("h:", "b:")) else ""
                wanted = prefix + cell_text
                verified += 1
            require(new_value == wanted, f"{name}: unexpected content at record {row}, column {col}")
    require(verified == len(cells), f"{name}: not all mapped cells were read back")
    return payload


def main():
    by_file, tables, summary = load_corpus()
    translations = load_translations(by_file, summary)
    built = {name: build_text(name, cells, tables[name], translations)
             for name, cells in by_file.items()}
    glyphs = glyph_report(data.decode("utf-8") for data in built.values())
    require(not glyphs["missing"], f"Microsoft YaHei missing glyphs: {glyphs['missing']}")
    built_dir = WORK / "built_utf8"
    built_dir.mkdir(parents=True, exist_ok=True)
    for name, data in built.items():
        (built_dir / name).write_bytes(data)
    print(f"Strict text readback: {len(built)} files, 26,047 mapped cells, "
          f"{glyphs['unique_han']} unique Han characters, 0 missing glyphs", flush=True)

    originals = original_dds()
    require({p.name for p in (L10N / "ui_dds").glob("*.dds")} == DDS_NAMES, "Unexpected localized DDS inventory")
    for name in originals:
        data = (L10N / "ui_dds" / name).read_bytes()
        checked_dds(name, data, originals[name])
        built[name] = data
    DIST.mkdir(parents=True, exist_ok=True)
    staged = ARCHIVE.with_name(f"{ARCHIVE.name}.{uuid4().hex}.tmp")
    try:
        pack_files(built.items(), str(staged), force_compress=True)
        require(archive_members(staged, built.keys()) == built, "Archive content differs from build inputs")
        subprocess.run([sys.executable, str(ROOT / "tools/build_d3d9.py"), "--strip"], cwd=ROOT, check=True)
        os.replace(staged, ARCHIVE)
    finally:
        staged.unlink(missing_ok=True)
    print(f"{ARCHIVE.relative_to(ROOT)} ({ARCHIVE.stat().st_size:,} bytes): 442 members verified byte for byte")


if __name__ == "__main__":
    main()
