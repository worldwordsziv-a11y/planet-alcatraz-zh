#!/usr/bin/env python3
"""
Generate hook_d3d9/pa_zh_subs_gen.h and reference SRT files from l10n/video_subtitles.json.
Validates timestamps, monotonicity, non-overlap, UTF-8 cleanliness, and C byte escaping.
"""
import pa_paths
import json
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VIDEO_DIR = os.path.join(str(pa_paths.GAME_DIR), 'res', 'video')
SRC = os.path.join(ROOT, "l10n", "video_subtitles.json")
OUT_H = os.path.join(ROOT, "hook_d3d9", "pa_zh_subs_gen.h")
SRT_DIR = os.path.join(ROOT, "work", "video_sub", "srt")
os.makedirs(SRT_DIR, exist_ok=True)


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


with open(SRC, encoding="utf-8") as f:
    data = json.load(f)

videos = data["videos"]
voiced_videos = []
total_cues = 0

for v in videos:
    fn = v["file"].lower()
    dur = v["duration_ms"]
    cues = v["cues"]
    prev_end = -1
    for i, c in enumerate(cues):
        st, en, zh = c["start_ms"], c["end_ms"], c["zh"]
        assert 0 <= st < en <= dur + 300, f"Bad timing in {fn}[{i}]: {st}..{en} vs dur {dur}"
        assert st >= prev_end, f"Overlap in {fn}[{i}]: {st} < {prev_end}"
        assert zh.strip(), f"Empty zh in {fn}[{i}]"
        for line in zh.split("\n"):
            assert len(line) <= 28, f"Line too long ({len(line)} chars) in {fn}[{i}]: {line!r}"
        prev_end = en
    if cues:
        voiced_videos.append(v)
        total_cues += len(cues)
        srt_path = os.path.join(SRT_DIR, fn.replace(".bik", ".srt"))
        with open(srt_path, "w", encoding="utf-8-sig", newline="\r\n") as sf:
            for i, c in enumerate(cues, 1):
                sf.write(f"{i}\n{fmt_srt_ts(c['start_ms'])} --> {fmt_srt_ts(c['end_ms'])}\n{c['zh']}\n\n")

lines = [
    "/* Auto-generated from l10n/video_subtitles.json by tools/gen_video_subs.py */",
    "#ifndef PA_ZH_SUBS_GEN_H",
    "#define PA_ZH_SUBS_GEN_H",
    "#include <stdint.h>",
    "",
    "typedef struct {",
    "    uint32_t start_ms;",
    "    uint32_t end_ms;",
    "    const char* text_utf8;",
    "    int placement; /* 0 dialogue, 1 below right, 2 above left */",
    "} SubCue;",
    "",
    "typedef struct {",
    "    const char* filename_lower;",
    "    uint32_t expected_w;",
    "    uint32_t expected_h;",
    "    uint32_t expected_frames;",
    "    const SubCue* cues;",
    "    int cue_count;",
    "} VideoSubTrack;",
    "",
]

for idx, v in enumerate(voiced_videos):
    lines.append(f"static const SubCue kSubCues_{idx}[] = {{")
    for c in v["cues"]:
        pos = {None: 0, 'below_title': 1, 'above_left': 2}[c.get('position')]
        lines.append(f"    {{ {c['start_ms']}u, {c['end_ms']}u, {c_escape_utf8(c['zh'])}, {pos} }},")
    lines.append("};")
    lines.append("")

lines.append("static const VideoSubTrack kBuiltinSubTracks[] = {")
for idx, v in enumerate(voiced_videos):
    fn = v["file"].lower()
    bp = os.path.join(VIDEO_DIR, v["file"])
    hdr = open(bp, "rb").read(36)
    frames = struct.unpack_from("<I", hdr, 8)[0]
    bw, bh = struct.unpack_from("<II", hdr, 20)
    lines.append(f'    {{ "{fn}", {bw}u, {bh}u, {frames}u, kSubCues_{idx}, {len(v["cues"])} }},')
lines.append("};")
lines.append(f"#define BUILTIN_SUB_TRACK_COUNT {len(voiced_videos)}")
lines.append("")
lines.append("#endif /* PA_ZH_SUBS_GEN_H */")
lines.append("")

with open(OUT_H, "w", encoding="utf-8", newline="\n") as hf:
    hf.write("\n".join(lines))

print(f"SUCCESS: Generated {OUT_H}")
print(f"  Voiced BIK tracks : {len(voiced_videos)} (total {total_cues} cues)")
print(f"  SFX-only BIK      : {len(videos) - len(voiced_videos)} (0 cues)")
print(f"  SRT exports       : {SRT_DIR}")
