from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import struct
import subprocess
from uuid import uuid4
from pathlib import Path

import pefile

from sp2_paths import ROOT, ZIG


SOURCE = ROOT / "hook_d3d9" / "sp2_zh_d3d9.c"
DEFINITION = SOURCE.with_name("d3d9.def")
WORK = ROOT / "work"
EXPECTED_EXPORTS = {b"Direct3DCreate9"}

HOOK_ABI = {
    "CBMFont::Load": ("__thiscall", 12),
    "CBMFont::CalcRect": ("__thiscall", 12),
    "CBMFont::DrawStringSimple": ("__thiscall", 28),
    "CBMFont::DrawTextRect": ("__thiscall", 24),
    "SetMovieDialogFile": ("__thiscall", 4),
    "RenderTheoraTexture_c::DeletingDtor": ("__thiscall", 4),
    "DrawVideoYuvQuad": ("__cdecl", 0),
}


def source_bytes(text: str) -> bytes:
    return bytes(int(part.strip(), 16) for part in text.split(","))


def verify_engine_entries() -> None:
    report_path = WORK / "sp2_re_report.json"
    if not report_path.is_file():
        print("[note] work/sp2_re_report.json not found; skipping offline RE fingerprint cross-check")
        return
    report = json.loads(report_path.read_text(encoding="utf-8"))
    functions = {
        record["name"]: record
        for section in ("font", "renderer", "video")
        for record in report[section]["functions"]
    }
    source = SOURCE.read_text(encoding="utf-8")
    constants = dict(re.findall(r"^#define\s+(VA_\w+)\s+(0x[0-9A-F]+)u", source, re.M))

    mapped_file = WORK / "sp2_mem.bin"
    mapped = mapped_file.read_bytes() if mapped_file.is_file() else None
    if mapped is not None and hashlib.sha256(mapped).hexdigest() != report["image"]["sha256"]:
        raise ValueError("Mapped SP2 image differs from the reverse-engineering report")
    base = int(report["image"]["base"], 16)

    def verify_prefix(name: str, va: str, encoded: str):
        record = functions[name]
        prefix = source_bytes(encoded)
        address = int(va, 16)
        if address != int(record["va"], 16) or prefix != bytes.fromhex(record["first_16_bytes"]):
            raise ValueError(f"{name}: source VA or fingerprint differs from the report")
        offset = address - base
        if mapped is not None and mapped[offset:offset + len(prefix)] != prefix:
            raise ValueError(f"{name}: mapped bytes differ")
        return record, prefix

    hook_pattern = r'HOOK\("([^"]+)", (0x[0-9A-F]+)u, (\d+), (-?\d+), \w+, \w+,\s*([\s0-9A-Fx,]+)\)'
    hooks = re.findall(hook_pattern, source)
    if len(hooks) != len(HOOK_ABI) or {hook[0] for hook in hooks} != HOOK_ABI.keys():
        raise ValueError("Unexpected engine hook set")

    for name, va, length, rel, encoded in hooks:
        record, prefix = verify_prefix(name, va, encoded)
        length, rel = int(length), int(rel)
        if length != record["whole_instruction_prefix_for_5_bytes"] or length not in record["instruction_boundaries"]:
            raise ValueError(f"{name}: incorrect trampoline length")
        abi = record["calling_convention"], record["callee_cleanup_bytes"]
        if abi != HOOK_ABI[name]:
            raise ValueError(f"{name}: unsupported calling convention or stack cleanup")
        transfers = record["prefix_control_transfer"]
        if rel >= 0:
            address = int(va, 16)
            target = (address + rel + 5 + struct.unpack_from("<i", prefix, rel + 1)[0]) & 0xffffffff
            expected = f"{address + rel:#010x}", f"{target:#x}"
            if (len(transfers) != 1 or prefix[rel] not in (0xE8, 0xE9) or rel + 5 > length
                    or not transfers[0].lower().startswith(expected[0] + " ")
                    or not transfers[0].lower().endswith(" " + expected[1])):
                raise ValueError(f"{name}: relative control transfer differs from the report")
        elif transfers:
            raise ValueError(f"{name}: missing trampoline relocation")

    renderer_pattern = r'ENTRY\("([^"]+)", (VA_\w+),\s*([\s0-9A-Fx,]+)\)'
    entries = re.findall(renderer_pattern, source)
    if len(entries) != 11 or len({item[0] for item in entries}) != 11:
        raise ValueError("Expected 11 renderer entry guards")
    for name, constant, encoded in entries:
        verify_prefix(name, constants[constant], encoded)

    for name in ("g_clip_rect", "g_z_depth_int", "g_z_bias_flt", "g_quad_count", "g_d3d_device"):
        expected = report["renderer"]["globals"][name]["va"]
        if int(constants["VA_" + name[2:].upper()], 16) != int(expected, 16):
            raise ValueError(f"{name}: incorrect renderer global address")
    if int(constants["VA_THEORA_VTABLE"], 16) != int(report["video"]["theora_vtable_va"], 16):
        raise ValueError("Incorrect Theora vtable address")
    origin = " + mapped image" if mapped is not None else ""
    print(f"SP2 guard check: 7 hook prefixes, 11 renderer entry fingerprints{origin}")


def verify_dll(path: Path, *, stripped: bool = False) -> None:
    with pefile.PE(str(path), fast_load=True) as pe:
        if (pe.FILE_HEADER.Machine != 0x014C or pe.OPTIONAL_HEADER.Magic != 0x010B
                or not pe.FILE_HEADER.Characteristics & 0x2000):
            raise ValueError("Output is not an i386 PE32 DLL")
        if stripped:
            debug = pe.OPTIONAL_HEADER.DATA_DIRECTORY[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DEBUG"]]
            if (pe.FILE_HEADER.PointerToSymbolTable or pe.FILE_HEADER.NumberOfSymbols
                    or debug.VirtualAddress or debug.Size
                    or any(section.Name.startswith(b".debug") for section in pe.sections)):
                raise ValueError("Release DLL has COFF symbols or debug information")
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_EXPORT"]])
        export = pe.DIRECTORY_ENTRY_EXPORT
        symbols = export.symbols
        if (export.struct.NumberOfFunctions != len(EXPECTED_EXPORTS)
                or len(symbols) != len(EXPECTED_EXPORTS)
                or {symbol.name for symbol in symbols} != EXPECTED_EXPORTS
                or any(symbol.forwarder or not symbol.address for symbol in symbols)):
            raise ValueError(f"Unexpected export table: {[symbol.name for symbol in symbols]}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build and verify the SP2 i386 Direct3D9 proxy")
    parser.add_argument("--strip", action="store_true", help="Build the stripped dist/d3d9.dll")
    args = parser.parse_args()

    verify_engine_entries()
    output = ROOT / ("dist" if args.strip else "work") / "d3d9.dll"
    output.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["ZIG_LOCAL_CACHE_DIR"] = str(WORK / "zig-cache" / "local")
    env["ZIG_GLOBAL_CACHE_DIR"] = str(WORK / "zig-cache" / "global")
    directory = output.parent / f"d3d9-build-{uuid4().hex}"
    directory.mkdir()
    staged = directory / "d3d9.dll"
    try:
        command = [
            str(ZIG), "cc", "-target", "x86-windows-gnu", "-std=c11",
            "-shared", "-O2", "-Wall", "-Wextra", "-Werror",
            str(SOURCE), str(DEFINITION),
            "-lgdi32", "-luser32", "-o", str(staged),
        ]
        command.append("-s" if args.strip else "-g")
        subprocess.run(command, cwd=ROOT, env=env, check=True)
        verify_dll(staged, stripped=args.strip)
        os.replace(staged, output)
    finally:
        staged.unlink(missing_ok=True)
        staged.with_suffix(".pdb").unlink(missing_ok=True)
        staged.with_suffix(".lib").unlink(missing_ok=True)
        (directory / (SOURCE.stem + ".lib")).unlink(missing_ok=True)
        directory.rmdir()
    print(f"{output.relative_to(ROOT)} ({output.stat().st_size:,} bytes): PE32 i386, export Direct3DCreate9")


if __name__ == "__main__":
    main()
