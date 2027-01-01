#!/usr/bin/env python3
"""
Read-only memory dumper for running Erasers.exe (Russian Steam build).
Dumps the unpacked main module image (0x00400000 .. ImageSize) to work/erasers_mem.bin
so all reverse engineering of Human_c HP / damage / party flags happens 100% offline.
"""
import ctypes
import ctypes.wintypes as wt
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_BIN = os.path.join(ROOT, "work", "erasers_mem.bin")

PROCESS_VM_READ = 0x0010
PROCESS_QUERY_INFORMATION = 0x0400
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


def find_pid(name="Erasers.exe"):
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


def find_main_module(pid, name="Erasers.exe"):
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


def main():
    pid = find_pid("Erasers.exe")
    if not pid:
        print("ERROR: Erasers.exe is not running.")
        sys.exit(1)
    base, size = find_main_module(pid, "Erasers.exe")
    if not base or not size:
        print(f"ERROR: Could not locate main module for PID={pid} (err={ctypes.get_last_error()})")
        sys.exit(1)
    print(f"Found Erasers.exe PID={pid} base=0x{base:08X} size=0x{size:08X} ({size} bytes)")
    h = kernel32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
    if not h:
        print(f"ERROR: OpenProcess failed err={ctypes.get_last_error()}")
        sys.exit(1)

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
    with open(OUT_BIN, "wb") as f:
        f.write(buf)
    # Quick sanity check on CBMFont::Load (0x004C5780 -> off 0x0C5780)
    pro = buf[0xC5780:0xC5786].hex()
    print(f"Dumped {ok_pages} readable pages -> {OUT_BIN} (CBMFont::Load prologue={pro})")


if __name__ == "__main__":
    main()
