from __future__ import annotations

import csv
import io
import os
from uuid import uuid4
from collections import Counter
from pathlib import Path

from pak_tool import pack_files, read_entry_bytes, read_index


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "orig_ru" / "merged" / "text.csv"
OUTPUT = ROOT / "work" / "smoke_media99.bm"
PATCHES = {
    "NewGame": ("Новая игра", "新游戏"),
    "LoadGameTitle": ("Загрузка игры", "载入游戏"),
    "LoadingMap": ("Загружается карта", "正在载入地图"),
}


def parse(data: bytes):
    # Latin-1 is a reversible byte mapping for CSV framing across CP1251 and UTF-8.
    stream = io.StringIO(data.decode("latin-1"), newline="")
    reader = csv.reader(stream, dialect="excel", strict=True)
    while True:
        start = stream.tell()
        row = next(reader, None)
        if row is None:
            break
        yield row, data[start:stream.tell()]


def generate(data: bytes):
    records = list(parse(data))
    if not records or records[0][0] != ["STRID", "NAME1", "NAME2", "NAME3", "NAME4"]:
        raise ValueError("Unexpected original text.csv header")
    if any(len(row) not in (3, 5) for row, _ in records):
        raise ValueError("Unexpected original text.csv column count")

    expected_rows = []
    payload = []
    changed = set()
    for row, raw in records:
        key = row[0]
        if key in PATCHES:
            old, new = PATCHES[key]
            if key in changed or row[2].encode("latin-1").decode("cp1251") != old:
                raise ValueError(f"Unexpected or duplicate Russian text for {key}")
            row = row.copy()
            row[2] = new.encode("utf-8").decode("latin-1")
            stream = io.StringIO(newline="")
            csv.writer(stream, dialect="excel", lineterminator="\r\n").writerow(row)
            raw = stream.getvalue().encode("latin-1")
            changed.add(key)
        payload.append(raw)
        expected_rows.append(row)

    if changed != PATCHES.keys():
        raise ValueError(f"Missing original text IDs: {PATCHES.keys() - changed}")
    return b"".join(payload), expected_rows


def main() -> None:
    original = SOURCE.read_bytes()
    payload, expected_rows = generate(original)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    staged = OUTPUT.with_name(f"{OUTPUT.name}.{uuid4().hex}.tmp")
    try:
        pack_files([("text.csv", payload)], str(staged))
        entries, reserved = read_index(str(staged))
        if reserved != 0 or [entry["name_bytes"] for entry in entries] != [b"text.csv"]:
            raise ValueError("Unexpected archive directory")
        unpacked = read_entry_bytes(str(staged), entries[0])
        rows = [row for row, _ in parse(unpacked)]
        if unpacked != payload or rows != expected_rows:
            raise ValueError("Archive payload or strict CSV readback differs")
        before = list(parse(original))
        after = list(parse(unpacked))
        if len(before) != len(after) or any(len(a[0]) != len(b[0]) for a, b in zip(before, after)):
            raise ValueError("CSV record count or row widths changed")
        if {a[0][0] for a, b in zip(before, after) if a[1] != b[1]} != PATCHES.keys():
            raise ValueError("CSV records outside the smoke test changed")
        os.replace(staged, OUTPUT)
    finally:
        staged.unlink(missing_ok=True)

    counts = Counter(map(len, rows))
    print(f"{OUTPUT.relative_to(ROOT)} ({OUTPUT.stat().st_size:,} bytes): 1 member, text.csv")
    print(f"Strict CSV and PAK readback: {len(rows)} records, {counts[3]} x 3 columns, {counts[5]} x 5 columns")
    print(f"Changed UTF-8 fields: {', '.join(PATCHES)}")


if __name__ == "__main__":
    main()
