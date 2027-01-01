#!/usr/bin/env python3
"""
Read-only memory dumper for running SP2.exe (Planet Alcatraz 2 Russian Steam build).
Dumps the unpacked main module image to work/sp2_mem.bin so all reverse engineering
(CBMFont, 2D renderer, media*.bm loader, Ogg/Theora video path) happens 100% offline.
"""
import sp2_paths
import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GAME_DIR = str(sp2_paths.GAME_DIR)
EXE_PATH = os.path.join(GAME_DIR, "SP2.exe")
OUT_BIN = os.path.join(ROOT, "work", "sp2_mem.bin")

PROCESS_VM_READ = 0x0010
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_TERMINATE = 0x0001
TH32CS_SNAPPROCESS = 0x00000002
TH32CS_SNAPMODULE = 0x00000008
TH32CS_SNAPMODULE32 = 0x00000010

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)), ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", wt.LONG), ("dwFlags", wt.DWORD), ("szExeFile", wt.WCHAR * 260),
    ]


class MODULEENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD), ("th32ModuleID", wt.DWORD), ("th32ProcessID", wt.DWORD),
        ("GlblcntUsage", wt.DWORD), ("ProccntUsage", wt.DWORD),
        ("modBaseAddr", ctypes.c_void_p), ("modBaseSize", wt.DWORD),
        ("hModule", wt.HMODULE), ("szModule", wt.WCHAR * 256), ("szExePath", wt.WCHAR * 260),
    ]


def find_pid(name="SP2.exe"):
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == wt.HANDLE(-1).value:
        return None
    pe = PROCESSENTRY32W()
    pe.dwSize = ctypes.sizeof(pe)
    pid = None
    if kernel32.Process32FirstW(snap, ctypes.byref(pe)):
        while True:
            if pe.szExeFile.lower() == name.lower():
                pid = pe.th32ProcessID
                break
            if not kernel32.Process32NextW(snap, ctypes.byref(pe)):
                break
    kernel32.CloseHandle(snap)
    return pid


def find_main_module(pid, name="SP2.exe"):
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)
    if snap == wt.HANDLE(-1).value:
        return None, 0
    me = MODULEENTRY32W()
    me.dwSize = ctypes.sizeof(me)
    base, size = None, 0
    if kernel32.Module32FirstW(snap, ctypes.byref(me)):
        while True:
            if me.szModule.lower() == name.lower():
                base = me.modBaseAddr
                size = me.modBaseSize
                break
            if not kernel32.Module32NextW(snap, ctypes.byref(me)):
                break
    kernel32.CloseHandle(snap)
    return base, size


def dump_pid(pid):
    base, size = find_main_module(pid, "SP2.exe")
    if not base or not size:
        raise RuntimeError(f"Could not locate main module for PID={pid} (err={ctypes.get_last_error()})")
    h = kernel32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
    if not h:
        raise RuntimeError(f"OpenProcess failed err={ctypes.get_last_error()}")
    buf = bytearray(size)
    page = 4096
    tmp = (ctypes.c_char * page)()
    nread = ctypes.c_size_t(0)
    ok_pages = 0
    for off in range(0, size, page):
        chunk = min(page, size - off)
        if kernel32.ReadProcessMemory(h, ctypes.c_void_p(base + off), tmp, chunk, ctypes.byref(nread)):
            buf[off:off + nread.value] = tmp[:nread.value]
            ok_pages += 1
    kernel32.CloseHandle(h)
    return base, size, ok_pages, buf


def main():
    launched = False
    pid = find_pid("SP2.exe")
    if not pid:
        print("Launching SP2.exe with SteamAppId=389250 for read-only memory snapshot...")
        env = os.environ.copy()
        env["SteamAppId"] = "389250"
        env["SteamGameId"] = "389250"
        proc = subprocess.Popen([EXE_PATH], cwd=GAME_DIR, env=env)
        launched = True
        # Wait until decrypted .text contains recognizable x86 code
        for i in range(40):
            time.sleep(0.5)
            pid = find_pid("SP2.exe")
            if pid:
                try:
                    base, size, ok_pages, buf = dump_pid(pid)
                    text_slice = bytes(buf[0x1000:0x345000])
                    c1 = text_slice.count(b"\x55\x8b\xec")
                    c2 = text_slice.count(b"\x83\xec")
                    if i % 4 == 0:
                        print(f"  poll {i}: pid={pid} base=0x{base:08X} size=0x{size:08X} ok_pages={ok_pages} 558bec={c1} 83ec={c2}")
                    if c1 > 500 or c2 > 500:
                        os.makedirs(os.path.dirname(OUT_BIN), exist_ok=True)
                        with open(OUT_BIN, "wb") as f:
                            f.write(buf)
                        print(f"SUCCESS: PID={pid} base=0x{base:08X} size=0x{size:08X} ok_pages={ok_pages} 558bec={c1} 83ec={c2} -> {OUT_BIN}")
                        break
                except Exception as ex:
                    print(f"  poll {i} err: {ex}")
        else:
            print("ERROR: Timed out waiting for decrypted SP2.exe")
            if pid:
                subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
            sys.exit(1)
        if launched and pid:
            subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
            print("Terminated temporary SP2.exe cleanly.")
    else:
        base, size, ok_pages, buf = dump_pid(pid)
        with open(OUT_BIN, "wb") as f:
            f.write(buf)
        print(f"SUCCESS (already running): PID={pid} base=0x{base:08X} size=0x{size:08X} ok_pages={ok_pages} -> {OUT_BIN}")


if __name__ == "__main__":
    main()
