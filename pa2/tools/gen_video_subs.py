#!/usr/bin/env python3
"""
Generate hook_d3d9/sp2_zh_subs_gen.h and reference SRT from l10n/video_subtitles.json.
Validates timestamps, monotonicity, non-overlap, line width, and UTF-8 C escaping.
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(r"d:\Gemini\PlanetAlcatraz2-ZH")
SRC = ROOT / "l10n" / "video_subtitles.json"
OUT_H = ROOT / "hook_d3d9" / "sp2_zh_subs_gen.h"
SRT_DIR = ROOT / "work" / "video_sub" / "srt"
SRT_DIR.mkdir(parents=True, exist_ok=True)

POS_MAP = {
    None: "SP2_SUB_BOTTOM",
    "bottom": "SP2_SUB_BOTTOM",
    "top_right": "SP2_SUB_TOP_RIGHT",
    "above_left": "SP2_SUB_ABOVE_LEFT",
}


def c_escape_utf8(s: str) -> str:
    raw = s.encode("utf-8")
    out = ['"']
    for b in raw:
        if b == 0x0A:
            out.append("\\n")
        elif b == 0x22:
            out.append('\\"')
        elif b == 0x5C:
            out.append("\\\\")
        elif 0x20 <= b <= 0x7E:
            out.append(chr(b))
        else:
            out.append(f"\\{b:03o}")
    out.append('"')
    return "".join(out)


def fmt_srt_ts(ms: int) -> str:
    h = ms // 3600000
    m = (ms % 3600000) // 60000
    s = (ms % 60000) // 1000
    r = ms % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{r:03d}"


def main():
    data = json.loads(SRC.read_text(encoding="utf-8"))
    all_cues = []
    for v in data["videos"]:
        fn = v["file"].lower()
        dur = v["duration_ms"]
        cues = v["cues"]
        prev_end = -1
        for i, c in enumerate(cues):
            st, en, zh = c["start_ms"], c["end_ms"], c["zh"]
            assert 0 <= st < en <= dur + 300, f"Bad timing in {fn}[{i}]: {st}..{en} vs {dur}"
            assert st >= prev_end, f"Overlap in {fn}[{i}]: {st} < {prev_end}"
            assert zh.strip(), f"Empty zh in {fn}[{i}]"
            assert not any("\u0400" <= ch <= "\u04ff" for ch in zh), f"Cyrillic in {fn}[{i}]"
            for line in zh.split("\n"):
                assert len(line) <= 28, f"Line too long ({len(line)} chars) in {fn}[{i}]: {line!r}"
            prev_end = en
            pos = POS_MAP[c.get("position")]
            all_cues.append((fn, st / 1000.0, en / 1000.0, pos, zh))

        if cues:
            srt_path = SRT_DIR / fn.replace(".ogm", ".srt")
            with open(srt_path, "w", encoding="utf-8-sig", newline="\r\n") as sf:
                for i, c in enumerate(cues, 1):
                    sf.write(f"{i}\n{fmt_srt_ts(c['start_ms'])} --> {fmt_srt_ts(c['end_ms'])}\n{c['zh']}\n\n")

    lines = [
        "/* Auto-generated from l10n/video_subtitles.json by tools/gen_video_subs.py */",
        "#ifndef SP2_ZH_SUBS_GEN_H",
        "#define SP2_ZH_SUBS_GEN_H",
        "",
        "typedef enum {",
        "    SP2_SUB_BOTTOM = 0,",
        "    SP2_SUB_TOP_RIGHT = 1,",
        "    SP2_SUB_ABOVE_LEFT = 2",
        "} Sp2SubtitlePlacement;",
        "",
        "typedef struct {",
        "    const char* basename;  /* Lowercase OGM basename without directory. */",
        "    double t0, t1;        /* Playback seconds, inclusive start and exclusive end. */",
        "    Sp2SubtitlePlacement placement;",
        "    const char* utf8;",
        "} Sp2SubtitleCue;",
        "",
        "static const Sp2SubtitleCue kSubtitleCues[] = {",
    ]
    for fn, t0, t1, pos, zh in all_cues:
        lines.append(f'    {{"{fn}", {t0:.3f}, {t1:.3f}, {pos}, {c_escape_utf8(zh)}}},')
    lines.extend([
        "};",
        "",
        "#endif /* SP2_ZH_SUBS_GEN_H */",
        "",
    ])
    OUT_H.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"Generated {OUT_H} with {len(all_cues)} verified cues.")


if __name__ == "__main__":
    main()
