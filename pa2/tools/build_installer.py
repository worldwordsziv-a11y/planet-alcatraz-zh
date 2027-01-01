"""Compile and test the single-file i386 Windows installer."""
import hashlib
import os
import re
import struct
import subprocess
from uuid import uuid4

import pefile

from build_d3d9 import ZIG
from phase5_common import ARCHIVE, DIST, GAME, ROOT, WORK, read_json, require

SOURCE = ROOT / "installer/sp2_zh_installer.c"
OUTPUT = DIST / "地牢清洁工2_简体中文汉化补丁_v1.0.1.exe"


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(command, env):
    result = subprocess.run(command, env=env, cwd=ROOT, capture_output=True, timeout=120)
    diagnostic = (result.stdout + result.stderr).decode("utf-8", errors="replace")
    require(result.returncode == 0, f"{command[1]} exited {result.returncode}\n{diagnostic}")
    require(not re.search(r"\bwarning\s*:", diagnostic, re.I), f"Build produced warnings\n{diagnostic}")
    if diagnostic.strip():
        print(diagnostic.strip())


def check_installer(path, payloads):
    with pefile.PE(str(path), fast_load=True) as pe:
        entry = pe.OPTIONAL_HEADER.DATA_DIRECTORY[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]]
        debug = pe.OPTIONAL_HEADER.DATA_DIRECTORY[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DEBUG"]]
        require(pe.FILE_HEADER.Machine == 0x14c and pe.OPTIONAL_HEADER.Magic == 0x10b
                and pe.OPTIONAL_HEADER.Subsystem == 2 and not pe.FILE_HEADER.Characteristics & 0x2000,
                f"Expected i386 PE32 GUI; got machine {pe.FILE_HEADER.Machine:#x}, "
                f"magic {pe.OPTIONAL_HEADER.Magic:#x}, subsystem {pe.OPTIONAL_HEADER.Subsystem}")
        require(not pe.FILE_HEADER.PointerToSymbolTable and not pe.FILE_HEADER.NumberOfSymbols
                and not debug.Size and not debug.VirtualAddress, "Installer was not stripped")
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
        manifests = [lang.data.struct for kind in pe.DIRECTORY_ENTRY_RESOURCE.entries if kind.id == 24
                     for item in kind.directory.entries if item.id == 1 for lang in item.directory.entries]
        require(entry.Size and len(manifests) == 1, "Expected one embedded installer manifest")
        manifest = pe.get_data(manifests[0].OffsetToData, manifests[0].Size)
        require(b"<dpiAware" in manifest and b'asInvoker' in manifest, "Installer manifest settings are missing")
        read_only_data = next(section.get_data() for section in pe.sections if section.Name.rstrip(b"\0") == b".rdata")
        for payload in payloads:
            require(read_only_data.count(payload.read_bytes()) == 1,
                    f"{payload.name} is not embedded byte for byte in the installer")


def compile_manifest_resource(output):
    """Emit the two records of a Win32 .res for the manifest-only RC."""
    rc = (ROOT / "installer/installer.rc").read_text(encoding="utf-8")
    match = re.fullmatch(r'\s*(1)\s+(24)\s+"(installer/installer\.manifest)"\s*', rc)
    require(match is not None, "Expected a single RT_MANIFEST resource in installer.rc")
    name, kind = map(int, match.group(1, 2))
    manifest = (ROOT / match[3]).read_bytes()
    header = struct.Struct("<IIHHHHIHHII")
    empty = header.pack(0, header.size, 0xffff, 0, 0xffff, 0, 0, 0, 0, 0, 0)
    resource = header.pack(len(manifest), header.size, 0xffff, kind, 0xffff, name, 0, 0x30, 0, 0, 0)
    output.write_bytes(empty + resource + manifest + bytes(-len(manifest) % 4))


def main():
    dll = DIST / "d3d9.dll"
    qa = read_json(WORK / "final_qa_report.json")
    require(qa["passed"] and qa["archive"]["sha256"] == sha256(ARCHIVE) and qa["dll"]["sha256"] == sha256(dll),
            "Run final QA against the current release binaries")
    expected = sha256(GAME / "SP2.exe").upper()
    require(re.search(r'kExpectedRuExeSha256\s*=\s*"' + expected + '"', SOURCE.read_text(encoding="utf-8")),
            "Installer's Steam SP2.exe hash differs from the read-only original")

    env = os.environ.copy()
    env["ZIG_LOCAL_CACHE_DIR"] = str(WORK / "zig-cache/local")
    env["ZIG_GLOBAL_CACHE_DIR"] = str(WORK / "zig-cache/global")
    stage = WORK / f"installer-build-{uuid4().hex}"
    stage.mkdir()
    resource = stage / "installer.res"
    installer = stage / "setup.exe"
    source_obj, payload_obj = stage / "installer.obj", stage / "payload.obj"
    test_dir = stage / "self-test"
    try:
        compile_manifest_resource(resource)
        cc = [str(ZIG), "cc", "-target", "x86-windows-gnu"]
        run([*cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
             "-c", str(SOURCE), "-o", str(source_obj)], env)
        # Zig 0.13 may reuse an assembly object after only an .incbin input changes.
        payload_revision = qa["dll"]["sha256"] + qa["archive"]["sha256"]
        run([*cc, "-Wall", "-Wextra", "-Werror", f"-DSP2_PAYLOAD_REVISION=h{payload_revision}",
             "-c", "installer/payload.S", "-o", str(payload_obj)], env)
        run([*cc, "-s", "-municode", "-Wl,--subsystem,windows", str(source_obj), str(payload_obj), str(resource),
             "-lgdi32", "-luser32", "-lshell32", "-lole32", "-ladvapi32", "-o", str(installer)], env)
        check_installer(installer, (dll, ARCHIVE))
        test_dir.mkdir()
        env["TEMP"] = env["TMP"] = str(test_dir)
        run([str(installer), "--self-test"], env)
        require(not any(test_dir.iterdir()), "Self-test left temporary files")
        os.replace(installer, OUTPUT)
    finally:
        resource.unlink(missing_ok=True)
        installer.unlink(missing_ok=True)
        source_obj.unlink(missing_ok=True)
        payload_obj.unlink(missing_ok=True)
        if test_dir.is_dir() and not any(test_dir.iterdir()):
            test_dir.rmdir()
        if not any(stage.iterdir()):
            stage.rmdir()
    print(f"{OUTPUT.relative_to(ROOT)} ({OUTPUT.stat().st_size:,} bytes): stripped i386 PE32 GUI, 0 warnings")
    print("--self-test: exit 0; SHA-256 round trip and cleanup verified")


if __name__ == "__main__":
    main()
