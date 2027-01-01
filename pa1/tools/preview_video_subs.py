#!/usr/bin/env python3
"""
Render offline visual QA previews of the Bink video subtitle overlay onto real BIK frames
using the exact geometry, font ratio (height/30), translucent dark cinema bar, and colors
implemented in hook_d3d9/pa_zh_d3d9.c.
"""
import json
import os
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUBS = json.load(open(os.path.join(ROOT, "l10n", "video_subtitles.json"), encoding="utf-8"))
OUT_DIR = os.path.join(ROOT, "work", "video_sub", "previews")
os.makedirs(OUT_DIR, exist_ok=True)

FONT_PATH = r"C:\Windows\Fonts\msyhbd.ttc"

SAMPLES = [
    ("aryantown.bik", 0, os.path.join(ROOT, "work", "video_sub", "frames", "aryan_gate_03.png"), "preview_aryantown_sign.png"),
    ("aryantown.bik", 2, os.path.join(ROOT, "work", "video_sub", "frames", "aryantown_16s.png"), "preview_aryantown_dlg.png"),
    ("intro1.bik",    9, os.path.join(ROOT, "work", "video_sub", "frames", "intro1_25s.png"),    "preview_intro1_briefing.png"),
    ("outro.bik",     3, os.path.join(ROOT, "work", "video_sub", "frames", "outro_32s.png"),     "preview_outro_final.png"),
]

vid_map = {v["file"]: v for v in SUBS["videos"]}

for vfile, cue_idx, frame_path, out_name in SAMPLES:
    img = Image.open(frame_path).convert("RGBA")
    # Upscale 800x450 BIK frame to 1280x720 (standard playback viewport aspect) to test exact vp.Height/30 layout
    W, H = 1280, 720
    img = img.resize((W, H), Image.Resampling.LANCZOS)
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    cue_text = vid_map[vfile]["cues"][cue_idx]["zh"]
    font_h = max(20, min(42, H // 30))
    font = ImageFont.truetype(FONT_PATH, font_h)

    lines = cue_text.split("\n")
    widths = [draw.textbbox((0, 0), ln, font=font)[2] for ln in lines]
    max_w = max(widths)
    line_step = (font_h * 128) // 100
    pad_x = (font_h * 75) // 100
    pad_y = (font_h * 34) // 100
    box_w = max_w + pad_x * 2
    box_h = (len(lines) - 1) * line_step + font_h + pad_y * 2
    box_x = (W - box_w) // 2
    box_y = (H * 92) // 100 - box_h

    draw.rectangle([box_x - 1, box_y - 1, box_x + box_w + 1, box_y + box_h + 1], fill=(0, 0, 0, 0xCC))
    draw.rectangle([box_x, box_y, box_x + box_w, box_y + box_h], fill=(0x08, 0x0A, 0x0D, 0xB4))

    fg = (0xFF, 0xD8, 0x75, 0xFF) if cue_text.startswith("【") else (0xF8, 0xF4, 0xE8, 0xFF)
    ol = (0x00, 0x00, 0x00, 0xEC)

    for i, ln in enumerate(lines):
        cx = (W - widths[i]) // 2
        cy = box_y + pad_y + i * line_step
        for ox, oy in [(-1, 0), (1, 0), (0, -1), (0, 1), (1, 2)]:
            draw.text((cx + ox, cy + oy), ln, font=font, fill=ol)
        draw.text((cx, cy), ln, font=font, fill=fg)

    out = Image.alpha_composite(img, overlay).convert("RGB")
    out.save(os.path.join(OUT_DIR, out_name))
    print(f"Saved {out_name} (font_h={font_h}px, box={box_w}x{box_h} at ({box_x},{box_y}))")
