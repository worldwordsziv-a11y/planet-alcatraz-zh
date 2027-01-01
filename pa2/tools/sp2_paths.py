"""Portable path discovery for Planet Alcatraz 2 (AppID 389250) build & QA tools."""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = Path(__file__).resolve().parent

_APP_ID = "389250"
_DEFAULT_FOLDER = "PlanetAlcatraz2"
_EXE_NAME = "SP2.exe"


def _steam_roots() -> list[Path]:
    roots: list[Path] = []
    try:
        import winreg

        specs = (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath", 0),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\Valve\Steam", "InstallPath", winreg.KEY_WOW64_32KEY),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\Valve\Steam", "InstallPath", winreg.KEY_WOW64_64KEY),
        )
        for hive, subkey, val_name, view in specs:
            try:
                with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ | view) as key:
                    raw, _ = winreg.QueryValueEx(key, val_name)
                    if isinstance(raw, str) and raw.strip():
                        p = Path(os.path.expandvars(raw.strip()))
                        if p not in roots:
                            roots.append(p)
            except OSError:
                continue
    except ImportError:
        pass
    for fallback in (
        Path(r"C:\Program Files (x86)\Steam"),
        Path(r"C:\Program Files\Steam"),
    ):
        if fallback not in roots:
            roots.append(fallback)
    return roots


def _library_paths(steam_root: Path) -> list[Path]:
    libs = [steam_root]
    vdf = steam_root / "steamapps" / "libraryfolders.vdf"
    if vdf.is_file():
        text = vdf.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r'"path"\s*"([^"]+)"', text):
            raw = m.group(1).replace("\\\\", "\\")
            p = Path(raw)
            if p not in libs:
                libs.append(p)
    return libs


def find_game_dir() -> Path:
    env = os.environ.get("PA2_GAME_DIR", "").strip()
    if env:
        return Path(env)
    for steam in _steam_roots():
        for lib in _library_paths(steam):
            manifest = lib / "steamapps" / f"appmanifest_{_APP_ID}.acf"
            if manifest.is_file():
                text = manifest.read_text(encoding="utf-8", errors="ignore")
                m = re.search(r'"installdir"\s*"([^"]+)"', text)
                if m:
                    cand = lib / "steamapps" / "common" / m.group(1)
                    if (cand / _EXE_NAME).is_file():
                        return cand
            cand = lib / "steamapps" / "common" / _DEFAULT_FOLDER
            if (cand / _EXE_NAME).is_file():
                return cand
    return Path(r"C:\Program Files (x86)\Steam\steamapps\common") / _DEFAULT_FOLDER


def find_zig() -> Path:
    env = os.environ.get("ZIG", "").strip()
    if env:
        return Path(env)
    which = shutil.which("zig")
    if which:
        return Path(which)
    for cand in (
        ROOT / "tools" / "zig" / "zig.exe",
        ROOT.parent / "tools" / "zig" / "zig.exe",
    ):
        if cand.is_file():
            return cand
    return Path("zig")


GAME_DIR = find_game_dir()
ZIG = find_zig()
PA1_ROOT = Path(os.environ.get("PA1_ROOT", str(ROOT.parent / "pa1")))
