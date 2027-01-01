#!/usr/bin/env python3
"""
PAK / BM archive tool for Planet Alcatraz (Санитары подземелий).
Format (verified against data.pak, media01.bm, media03.bm):
  Header (8 bytes):
    uint32 file_count
    uint32 reserved (0)
  Directory (file_count * 156 bytes):
    char   name[128]      (cp1251, NUL-padded)
    uint32 uncompressed_size
    uint32 compressed_size
    uint64 offset
    uint64 filetime       (Windows FILETIME, 100ns since 1601-01-01)
    uint32 is_compressed  (0 = raw, 1 = zlib level 9)
  Payload:
    Raw or zlib-compressed file blobs at their respective offsets.
"""

import argparse
import os
import struct
import sys
import time
import zlib

ENTRY_FMT = "<128sIIQQI"
ENTRY_SIZE = struct.calcsize(ENTRY_FMT)
assert ENTRY_SIZE == 156


def unix_to_filetime(ts: float) -> int:
    return int((ts + 11644473600.0) * 10_000_000)


def read_index(pak_path: str):
    entries = []
    with open(pak_path, "rb") as f:
        hdr = f.read(8)
        if len(hdr) < 8:
            raise ValueError(f"Truncated archive header: {pak_path}")
        count, reserved = struct.unpack("<II", hdr)
        raw = f.read(count * ENTRY_SIZE)
        if len(raw) != count * ENTRY_SIZE:
            raise ValueError(f"Truncated directory in {pak_path}")
        for i in range(count):
            name_raw, usize, csize, offset, ftime, comp = struct.unpack_from(
                ENTRY_FMT, raw, i * ENTRY_SIZE
            )
            name = name_raw.split(b"\x00", 1)[0].decode("cp1251", "replace")
            entries.append(
                {
                    "name": name,
                    "name_bytes": name_raw.split(b"\x00", 1)[0],
                    "usize": usize,
                    "csize": csize,
                    "offset": offset,
                    "ftime": ftime,
                    "comp": comp,
                }
            )
    return entries, reserved


def read_entry_bytes(pak_path: str, entry: dict) -> bytes:
    with open(pak_path, "rb") as f:
        f.seek(entry["offset"])
        blob = f.read(entry["csize"])
    if len(blob) != entry["csize"]:
        raise ValueError(f"Truncated payload for {entry['name']}")
    if entry["comp"]:
        data = zlib.decompress(blob)
        if len(data) != entry["usize"]:
            raise ValueError(
                f"Decompressed size mismatch for {entry['name']}: {len(data)} != {entry['usize']}"
            )
        return data
    return blob


def pack_files(file_pairs, out_path: str, compress: bool = True, filetime_map=None, *,
               force_compress: bool = False):
    """
    file_pairs: list of (archive_name_str, raw_bytes)
    """
    # Sort case-insensitively like original archives
    sorted_pairs = sorted(file_pairs, key=lambda x: x[0].lower())
    count = len(sorted_pairs)
    data_offset = 8 + count * ENTRY_SIZE
    now_ft = unix_to_filetime(time.time())

    dir_chunks = []
    blobs = []
    cur_off = data_offset

    for arc_name, raw in sorted_pairs:
        name_b = arc_name.encode("cp1251")
        if len(name_b) >= 128:
            raise ValueError(f"Archive entry name too long (>=128 bytes): {arc_name}")
        name_padded = name_b.ljust(128, b"\x00")
        usize = len(raw)
        if compress and (usize > 0 or force_compress):
            cblob = zlib.compress(raw, 9)
            if force_compress or len(cblob) < usize:
                blob = cblob
                comp = 1
            else:
                blob = raw
                comp = 0
        else:
            blob = raw
            comp = 0
        csize = len(blob)
        ft = filetime_map.get(arc_name.lower(), now_ft) if filetime_map else now_ft
        dir_chunks.append(
            struct.pack(ENTRY_FMT, name_padded, usize, csize, cur_off, ft, comp)
        )
        blobs.append(blob)
        cur_off += csize

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(struct.pack("<II", count, 0))
        for ch in dir_chunks:
            f.write(ch)
        for b in blobs:
            f.write(b)
    return count, cur_off


def encode_preserving_layout(directory, entries, pairs, compressed_members, out_path):
    """Encode unchanged entries using the original directory and storage choices."""
    with open(out_path, "wb") as output:
        output.write(directory)
        for entry, (name, decoded) in sorted(
            zip(entries, pairs), key=lambda pair: pair[0]["offset"]
        ):
            if output.tell() != entry["offset"] or name != entry["name"]:
                raise ValueError(f"Unexpected archive layout at {name}")
            # DEFLATE has multiple representations for the same payload.
            stored = compressed_members[entry["offset"]] if entry["comp"] else decoded
            if len(stored) != entry["csize"] or len(decoded) != entry["usize"]:
                raise ValueError(f"Invalid entry size at {name}")
            if entry["comp"] and zlib.decompress(stored) != decoded:
                raise ValueError(f"Original compressed representation differs at {name}")
            output.write(stored)


def verify_roundtrip(pak_path: str, tmp_out: str, *, preserve_layout: bool = False):
    entries, _ = read_index(pak_path)
    pairs = []
    ft_map = {}
    orig_map = {}
    compressed_members = {}
    with open(pak_path, "rb") as f:
        directory = f.read(8 + len(entries) * ENTRY_SIZE) if preserve_layout else b""
        for e in entries:
            f.seek(e["offset"])
            blob = f.read(e["csize"])
            data = zlib.decompress(blob) if e["comp"] else blob
            if preserve_layout and e["comp"]:
                compressed_members[e["offset"]] = blob
            pairs.append((e["name"], data))
            ft_map[e["name"].lower()] = e["ftime"]
            orig_map[e["name"].lower()] = data

    if preserve_layout:
        encode_preserving_layout(directory, entries, pairs, compressed_members, tmp_out)
    else:
        pack_files(pairs, tmp_out, compress=True, filetime_map=ft_map)
    re_entries, _ = read_index(tmp_out)
    if len(re_entries) != len(entries):
        raise ValueError("Entry count mismatch")
    with open(tmp_out, "rb") as f:
        for e in re_entries:
            f.seek(e["offset"])
            blob = f.read(e["csize"])
            data = zlib.decompress(blob) if e["comp"] else blob
            if data != orig_map[e["name"].lower()]:
                raise ValueError(f"Content mismatch: {e['name']}")
    return len(re_entries)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ls = sub.add_parser("list")
    p_ls.add_argument("pak")

    p_ex = sub.add_parser("extract")
    p_ex.add_argument("pak")
    p_ex.add_argument("out_dir")
    p_ex.add_argument("--exts", default="", help="Comma-separated extensions e.g. .csv,.erd,.txt,.efn")

    p_pk = sub.add_parser("pack")
    p_pk.add_argument("src_dir")
    p_pk.add_argument("out_pak")
    p_pk.add_argument("--no-compress", action="store_true")

    p_rt = sub.add_parser("verify-rt")
    p_rt.add_argument("pak")
    p_rt.add_argument("tmp_out")
    p_rt.add_argument("--preserve-layout", action="store_true")

    args = ap.parse_args()
    if args.cmd == "list":
        ents, _ = read_index(args.pak)
        for e in ents:
            print(f"{e['name']}\t{e['usize']}\t{e['csize']}\tcomp={e['comp']}")
    elif args.cmd == "extract":
        exts = {x.strip().lower() for x in args.exts.split(",") if x.strip()}
        ents, _ = read_index(args.pak)
        os.makedirs(args.out_dir, exist_ok=True)
        n = 0
        with open(args.pak, "rb") as f:
            for e in ents:
                ext = os.path.splitext(e["name"])[1].lower()
                if exts and ext not in exts:
                    continue
                f.seek(e["offset"])
                blob = f.read(e["csize"])
                data = zlib.decompress(blob) if e["comp"] else blob
                out_p = os.path.join(args.out_dir, e["name"])
                os.makedirs(os.path.dirname(out_p), exist_ok=True)
                with open(out_p, "wb") as outf:
                    outf.write(data)
                n += 1
        print(f"Extracted {n} files from {args.pak} -> {args.out_dir}")
    elif args.cmd == "pack":
        pairs = []
        for fn in os.listdir(args.src_dir):
            fp = os.path.join(args.src_dir, fn)
            if os.path.isfile(fp):
                with open(fp, "rb") as f:
                    pairs.append((fn, f.read()))
        cnt, sz = pack_files(pairs, args.out_pak, compress=not args.no_compress)
        print(f"Packed {cnt} files -> {args.out_pak} ({sz} bytes)")
    elif args.cmd == "verify-rt":
        n = verify_roundtrip(args.pak, args.tmp_out, preserve_layout=args.preserve_layout)
        print(f"ROUND-TRIP OK: {n} files verified byte-identical in {args.tmp_out}")


if __name__ == "__main__":
    main()
