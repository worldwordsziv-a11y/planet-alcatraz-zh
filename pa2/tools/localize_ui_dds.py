#!/usr/bin/env python3
"""
Deep Art Fusion localization for all 7 baked-Russian UI textures of Planet Alcatraz 2:
  1. startsplash.dds      (512x256,  DXT1, 1 mip,  65,664 B) - pixel-identical to PA1
  2. logo_corner.dds      (256x128,  DXT5, 1 mip,  32,896 B) - pixel-identical to PA1
  3. mainmenu.dds         (1024x1024, DXT1, 11 mips, 699,192 B)
  4. gui_char.dds         (1024x1024, DXT1, 1 mip,  524,416 B)
  5. minigames_21.dds     (1024x1024, DXT1, 11 mips, 699,192 B)
  6. minigames_bones.dds  (1024x1024, DXT1, 11 mips, 699,192 B)
  7. minigames_roulette.dds(1024x1024, DXT1, 11 mips, 699,192 B)

Every output DDS reuses the exact original 128B header, FourCC, and mipmap chain,
asserting len(out_dds) == len(orig_dds) byte-for-byte.
"""
import sp2_paths
import os
import shutil
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PA1_UI_DDS = os.environ.get("PA1_UI_DDS", str(sp2_paths.PA1_ROOT / "l10n" / "ui_dds"))
ORIG_DDS_DIR = os.path.join(ROOT, "orig_ru", "gui")
ORIG_PNG_DIR = os.path.join(ROOT, "work", "ui_orig_full")
OUT_PRV = os.path.join(ROOT, "work", "ui_preview")
OUT_DDS = os.path.join(ROOT, "l10n", "ui_dds")
os.makedirs(OUT_PRV, exist_ok=True)
os.makedirs(OUT_DDS, exist_ok=True)

sys.path.insert(0, os.path.join(ROOT, "tools"))
import encode_ui_dds_dxt as dxt_enc


def pick_font(size: int, bold: bool = True):
    cands = (
        [r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\simhei.ttf"]
        if bold
        else [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"]
    )
    for fp in cands:
        if os.path.exists(fp):
            return ImageFont.truetype(fp, size)
    return ImageFont.load_default()


def make_grunge(h: int, w: int, seed: int = 123) -> np.ndarray:
    rng = np.random.default_rng(seed)
    acc = np.zeros((h, w), dtype=np.float32)
    for scale, weight in [(3, 0.45), (8, 0.35), (20, 0.20)]:
        sh, sw = max(2, h // scale), max(2, w // scale)
        low = rng.random((sh, sw)).astype(np.float32)
        up = np.array(
            Image.fromarray((low * 255).astype(np.uint8)).resize((w, h), Image.BILINEAR),
            dtype=np.float32,
        ) / 255.0
        acc += up * weight
    return acc


def apply_distress(face_img: Image.Image, top_rgb, bot_rgb, y0: int, y1: int,
                   seed: int, chip: float = 0.34, crack: float = 0.24) -> Image.Image:
    arr = np.array(face_img.convert("RGBA"))
    h, w, _ = arr.shape
    alpha = arr[:, :, 3].astype(np.float32) / 255.0
    if not np.any(alpha > 0.05):
        return face_img
    a_img = Image.fromarray((alpha * 255).astype(np.uint8))
    eroded = np.array(a_img.filter(ImageFilter.MinFilter(3)), dtype=np.float32) / 255.0
    is_edge = np.clip(alpha - eroded, 0.0, 1.0)
    grunge = make_grunge(h, w, seed)
    fine = make_grunge(h, w, seed + 97)
    ys = np.arange(h, dtype=np.float32)[:, None]
    t = np.clip((ys - y0) / max(1.0, float(y1 - y0)), 0.0, 1.0)
    rgb = np.zeros((h, w, 3), dtype=np.float32)
    for c in range(3):
        rgb[:, :, c] = top_rgb[c] * (1.0 - t) + bot_rgb[c] * t
    top_bevel = np.clip(alpha - np.roll(alpha, 1, axis=0), 0.0, 1.0)
    rgb += top_bevel[:, :, None] * 26.0
    stain = (grunge - 0.5) * 52.0 + (fine - 0.5) * 28.0
    rgb += stain[:, :, None]
    rust = np.clip((0.36 - grunge) * 3.0, 0.0, 1.0)
    rgb[:, :, 0] += rust * 16.0
    rgb[:, :, 1] -= rust * 12.0
    rgb[:, :, 2] -= rust * 24.0
    cracks = (np.abs(grunge - 0.52) < 0.013) & (fine > 0.56)
    rgb[cracks] *= (1.0 - crack)
    new_a = alpha.copy()
    new_a[(is_edge > 0.15) & (fine < chip)] *= 0.28
    new_a[(t > 0.74) & (grunge < 0.30) & (fine < 0.42)] *= 0.22
    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[:, :, :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    out[:, :, 3] = np.clip(new_a * 255.0, 0, 255).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def inpaint_rect_feathered(arr: np.ndarray, x0: int, y0: int, x1: int, y1: int, seed: int,
                           sample_horiz: bool = False, noise_amp: float = 10.0, pad: int = 5):
    h, w = y1 - y0, x1 - x0
    if sample_horiz:
        l_strip = arr[y0:y1, max(0, x0 - 12):max(1, x0 - 2), :3]
        r_strip = arr[y0:y1, min(arr.shape[1] - 1, x1 + 2):min(arr.shape[1], x1 + 12), :3]
        l_row = np.median(l_strip, axis=1)
        r_row = np.median(r_strip, axis=1)
        tx = np.linspace(0.0, 1.0, w)[None, :, None]
        fill = l_row[:, None, :] * (1.0 - tx) + r_row[:, None, :] * tx
    else:
        t_strip = arr[max(0, y0 - 10):max(1, y0 - 2), x0:x1, :3]
        b_strip = arr[min(arr.shape[0] - 1, y1 + 2):min(arr.shape[0], y1 + 10), x0:x1, :3]
        t_col = np.median(t_strip, axis=0)
        b_col = np.median(b_strip, axis=0)
        ty = np.linspace(0.0, 1.0, h)[:, None, None]
        fill = t_col[None, :, :] * (1.0 - ty) + b_col[None, :, :] * ty
    grunge = make_grunge(h, w, seed)
    rng = np.random.default_rng(seed + 19)
    fill = fill + ((grunge - 0.5) * noise_amp + rng.normal(0, 2.2, (h, w)))[:, :, None]
    # Feather mask
    wy = np.ones(h, dtype=np.float32)
    wx = np.ones(w, dtype=np.float32)
    py = min(pad, h // 4)
    px = min(pad, w // 4)
    if py > 0:
        wy[:py] = np.linspace(0, 1, py)
        wy[-py:] = np.linspace(1, 0, py)
    if px > 0:
        wx[:px] = np.linspace(0, 1, px)
        wx[-px:] = np.linspace(1, 0, px)
    m = (wy[:, None] * wx[None, :])[:, :, None]
    orig = arr[y0:y1, x0:x1, :3].astype(np.float32)
    arr[y0:y1, x0:x1, :3] = np.clip(orig * (1.0 - m) + fill * m, 0, 255).astype(np.uint8)


def inpaint_masked_pixels(arr: np.ndarray, x0: int, y0: int, x1: int, y1: int,
                          mask_fn, dilate: int = 2, blur_r: float = 5.0):
    """Erase ONLY pixels matching mask_fn inside (x0,y0,x1,y1) by local neighborhood median/blur fill."""
    roi = arr[y0:y1, x0:x1, :3].copy()
    m = mask_fn(roi)
    if not np.any(m):
        return
    if dilate > 0:
        m_img = Image.fromarray((m.astype(np.uint8) * 255))
        for _ in range(dilate):
            m_img = m_img.filter(ImageFilter.MaxFilter(3))
        m = np.array(m_img) > 127
    # Iterative normalized-convolution fill from clean surrounding pixels
    clean = (~m).astype(np.float32)
    bg = roi.astype(np.float32) * clean[:, :, None]
    filled = roi.astype(np.float32)
    for r in (blur_r, blur_r * 1.8, blur_r * 3.0):
        w_img = Image.fromarray(np.clip(clean * 255.0, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r))
        w_arr = np.array(w_img, dtype=np.float32) / 255.0
        for c in range(3):
            ch_img = Image.fromarray(np.clip(bg[:, :, c], 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r))
            ch_arr = np.array(ch_img, dtype=np.float32)
            valid = w_arr > 0.04
            est = np.where(valid, ch_arr / np.maximum(w_arr, 1e-4), np.median(roi[:, :, c][~m]) if np.any(~m) else 40.0)
            filled[:, :, c] = np.where(m, est, roi[:, :, c])
        # Update clean & bg for next pass if any holes remained
        bg = filled * np.where(w_arr > 0.04, 1.0, 0.0)[:, :, None]
        clean = np.where(w_arr > 0.04, 1.0, 0.0).astype(np.float32)
    # Soft feather edge of mask
    soft = np.array(Image.fromarray((m.astype(np.uint8) * 255)).filter(ImageFilter.GaussianBlur(1.2)), dtype=np.float32) / 255.0
    out = roi.astype(np.float32) * (1.0 - soft[:, :, None]) + filled * soft[:, :, None]
    arr[y0:y1, x0:x1, :3] = np.clip(out, 0, 255).astype(np.uint8)


def draw_button_text(img: Image.Image, cx: int, cy: int, text: str, font_size: int,
                     hover: bool, tracking: int = 2, glow_r: float = 3.5):
    font = pick_font(font_size, bold=True)
    # Measure with tracking
    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    chars = list(text)
    widths = [tmp.textbbox((0, 0), ch, font=font)[2] - tmp.textbbox((0, 0), ch, font=font)[0] for ch in chars]
    total_w = sum(widths) + tracking * max(0, len(chars) - 1)
    bb0 = tmp.textbbox((0, 0), text, font=font)
    th = bb0[3] - bb0[1]
    x = cx - total_w // 2
    y = cy - th // 2 - bb0[1]

    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    def draw_chars(draw_obj, ox, oy, fill):
        cur = x + ox
        for ch, cw in zip(chars, widths):
            draw_obj.text((cur, y + oy), ch, font=font, fill=fill)
            cur += cw + tracking

    if hover:
        # Outer warm fiery orange glow
        glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        draw_chars(gd, 0, 0, (255, 95, 10, 240))
        glow = glow.filter(ImageFilter.GaussianBlur(glow_r))
        img.alpha_composite(glow)
        # Subtle dark crisp edge + bright amber-gold core
        draw_chars(d, 1, 1, (90, 25, 0, 180))
        draw_chars(d, 0, 0, (255, 195, 65, 255))
        img.alpha_composite(layer)
    else:
        # Recessed etched steel lettering (like original dark embossed Russian button text)
        draw_chars(d, 1, 1, (82, 86, 80, 130))  # subtle bottom-right bevel light
        draw_chars(d, 0, 0, (16, 18, 17, 235))  # deep etched charcoal core
        img.alpha_composite(layer)


def wrap_chinese(draw, text: str, font, max_w: int):
    lines = []
    for para in text.split("\n"):
        if not para:
            lines.append("")
            continue
        cur = ""
        for ch in para:
            cand = cur + ch
            w = draw.textbbox((0, 0), cand, font=font)[2]
            if w > max_w and cur:
                # Avoid leading punctuation on next line
                if ch in "，。！？；：、”’）》" and len(cur) > 1:
                    lines.append(cand)
                    cur = ""
                else:
                    lines.append(cur)
                    cur = ch
            else:
                cur = cand
        if cur:
            lines.append(cur)
    return lines


def build_mainmenu():
    img = Image.open(os.path.join(ORIG_PNG_DIR, "mainmenu.png")).convert("RGBA")
    arr = np.array(img)

    # 1. Clean Russian title text left & right of the red '2' (preserving bat wings & red '2'!)
    # Left word САНИТАРЫ: x=612..778, y=24..68 (bright ivory pixels, NOT red '2')
    def mask_ivory(roi):
        r, g, b = roi[:, :, 0].astype(int), roi[:, :, 1].astype(int), roi[:, :, 2].astype(int)
        # Bright ivory/white letters (not saturated red of the '2')
        return (r > 135) & (g > 125) & (b > 110) & ((r - g) < 55)

    inpaint_masked_pixels(arr, 610, 22, 777, 70, mask_ivory, dilate=2, blur_r=4.0)
    inpaint_masked_pixels(arr, 805, 22, 974, 70, mask_ivory, dilate=2, blur_r=4.0)

    # Clean black tilted subtitle stamp interior ('Охота за Чёрным квадратом' in x=814..957, y=60..108)
    # Erase bright white letters strictly inside the black box (avoiding its white border!)
    def mask_stamp_text(roi):
        r, g, b = roi[:, :, 0].astype(int), roi[:, :, 1].astype(int), roi[:, :, 2].astype(int)
        return (r > 105) & (g > 105) & (b > 105)
    inpaint_masked_pixels(arr, 822, 66, 949, 102, mask_stamp_text, dilate=1, blur_r=3.0)

    # 2. Clean 5 normal button plates + copy cleaned metal directly to exact 0px-matched hover slots!
    buttons = [
        # (label, (nx0,ny0,nx1,ny1), (hx0,hy0,hx1,hy1), text_box_rel_x0, text_box_rel_x1)
        ("开始新游戏", (655, 117, 954, 196), (4, 773, 303, 852), 48, 220),
        ("读取存档",   (655, 245, 954, 324), (3, 855, 302, 934), 48, 220),
        ("游戏设置",   (645, 367, 944, 446), (3, 937, 302, 1016), 54, 225),
        ("制作人员",   (655, 498, 954, 577), (324, 773, 623, 852), 48, 220),
        ("退出游戏",   (655, 627, 954, 706), (324, 855, 623, 934), 48, 210),
    ]
    for idx, (label, nb, hb, rx0, rx1) in enumerate(buttons):
        nx0, ny0, nx1, ny1 = nb
        hx0, hy0, hx1, hy1 = hb
        # Erase text strip in normal plate (wider Y for button #3 whose Russian text sat lower)
        ey0 = 16
        ey1 = 68 if idx == 2 else 62
        inpaint_rect_feathered(arr, nx0 + rx0, ny0 + ey0, nx0 + rx1, ny0 + ey1, seed=300 + idx, sample_horiz=False, noise_amp=9.0, pad=5)
        # Copy the freshly cleaned metal interior straight into hover plate (preserving hover plate's outer border & red LED!)
        arr[hy0 + ey0 - 2:hy0 + ey1 + 2, hx0 + rx0 - 4:hx0 + rx1 + 4, :3] = arr[ny0 + ey0 - 2:ny0 + ey1 + 2, nx0 + rx0 - 4:nx0 + rx1 + 4, :3]

    # 3. Clean copyright line (x=660..872, y=750..768)
    inpaint_rect_feathered(arr, 660, 750, 872, 768, seed=399, sample_horiz=False, noise_amp=3.5, pad=2)

    img = Image.fromarray(arr, "RGBA")

    # Draw weathered bone-ivory Chinese main title flanking red '2'
    tfont = pick_font(38, bold=True)
    for word, x_pos in [("地牢", 680), ("清洁工", 818)]:
        face = Image.new("RGBA", img.size, (0, 0, 0, 0))
        fd = ImageDraw.Draw(face)
        # Dark outline for strong contrast against dark steel
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        for ox in (-2, -1, 0, 1, 2):
            for oy in (-2, -1, 0, 1, 2):
                sd.text((x_pos + ox, 20 + oy), word, font=tfont, fill=(10, 10, 10, 235))
        img.alpha_composite(sh)
        fd.text((x_pos, 20), word, font=tfont, fill=(240, 235, 222, 255))
        dist = apply_distress(face, (242, 238, 226), (195, 184, 162), 22, 62, seed=500 + x_pos, chip=0.35, crack=0.25)
        img.alpha_composite(dist)

    # Draw tilted stamp subtitle '猎捕黑方块'
    stamp = Image.new("RGBA", (180, 56), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stamp)
    sfont = pick_font(22, bold=True)
    bb = sd.textbbox((0, 0), "猎捕黑方块", font=sfont)
    sw, sh = bb[2] - bb[0], bb[3] - bb[1]
    sd.text(((180 - sw) // 2, (56 - sh) // 2 - bb[1]), "猎捕黑方块", font=sfont, fill=(235, 232, 225, 255))
    stamp = apply_distress(stamp, (238, 235, 228), (198, 192, 182), 10, 44, seed=555, chip=0.22, crack=0.15)
    stamp = stamp.rotate(3.5, resample=Image.BICUBIC, expand=True)
    img.alpha_composite(stamp, (885 - stamp.width // 2, 83 - stamp.height // 2))

    # Draw 5 normal + hover buttons at EXACT identical relative centers!
    for idx, (label, nb, hb, rx0, rx1) in enumerate(buttons):
        nx0, ny0, nx1, ny1 = nb
        hx0, hy0, hx1, hy1 = hb
        rcx = (rx0 + rx1) // 2
        rcy = 43 if idx == 2 else 39
        draw_button_text(img, nx0 + rcx, ny0 + rcy, label, font_size=26, hover=False, tracking=3)
        draw_button_text(img, hx0 + rcx, hy0 + rcy, label, font_size=26, hover=True, tracking=3, glow_r=3.8)

    # Draw copyright line
    cd = ImageDraw.Draw(img)
    cfont = pick_font(12, bold=False)
    cd.text((674, 752), "(c) 2008 1C. 保留所有权利", font=cfont, fill=(125, 128, 125, 230))

    out_png = os.path.join(OUT_PRV, "mainmenu_zh.png")
    img.save(out_png)
    encode_dds_checked(img, "mainmenu.dds")


def build_gui_char():
    img = Image.open(os.path.join(ORIG_PNG_DIR, "gui_char.png")).convert("RGBA")
    arr = np.array(img)

    # 1. Clean top-left glowing orange title 'Новая игра' (x=58..315, y=22..80)
    inpaint_rect_feathered(arr, 58, 22, 315, 80, seed=601, sample_horiz=True, noise_amp=5.0, pad=6)

    # 2. Clean top-right mini logo 'САНИТАРЫ' & 'ПОДЗЕМЕЛИЙ' around red '2' (x=792..978, y=38..68)
    def mask_mini_ivory(roi):
        r, g, b = roi[:, :, 0].astype(int), roi[:, :, 1].astype(int), roi[:, :, 2].astype(int)
        return (r > 130) & (g > 125) & (b > 115) & ((r - g) < 45)
    inpaint_masked_pixels(arr, 795, 38, 879, 68, mask_mini_ivory, dilate=1, blur_r=2.5)
    inpaint_masked_pixels(arr, 896, 38, 978, 68, mask_mini_ivory, dilate=1, blur_r=2.5)

    # 3. Clean left parchment ink ONLY (x=44..468, y=132..620) — preserves 100% parchment grain & bottom watermark!
    def mask_parchment_ink(roi):
        luma = 0.299 * roi[:, :, 0] + 0.587 * roi[:, :, 1] + 0.114 * roi[:, :, 2]
        return luma < 142
    inpaint_masked_pixels(arr, 44, 134, 466, 616, mask_parchment_ink, dilate=2, blur_r=4.5)

    # 4. Clean right Hartmann dossier orange text ONLY (x=544..980, y=224..600) — preserves horizontal steel panel grooves!
    def mask_dossier_orange(roi):
        r, g, b = roi[:, :, 0].astype(int), roi[:, :, 1].astype(int), roi[:, :, 2].astype(int)
        return ((r - b) > 22) & (r > 78)
    inpaint_masked_pixels(arr, 544, 224, 980, 600, mask_dossier_orange, dilate=2, blur_r=4.0)

    # 5. Clean bottom buttons (normal + hover synced 0px!)
    #  a) Alt mode button: normal (141,709,511,757) <-> hover (12,774,382,822), text x+34..x+305, y+10..y+38
    inpaint_rect_feathered(arr, 175, 718, 445, 746, seed=610, sample_horiz=False, noise_amp=7.0, pad=4)
    arr[782:812, 44:318, :3] = arr[717:747, 173:447, :3]

    #  b) Main mode button (normal x=401..771, y=774..822; hover x=401..771, y=830..878)
    inpaint_rect_feathered(arr, 434, 783, 690, 811, seed=611, sample_horiz=False, noise_amp=7.0, pad=4)
    arr[838:868, 432:692, :3] = arr[782:812, 432:692, :3]

    #  c) Back button: normal (631,692,763,760) <-> hover (4,834,136,902)
    inpaint_rect_feathered(arr, 682, 716, 754, 744, seed=612, sample_horiz=False, noise_amp=6.0, pad=3)
    arr[857:887, 54:128, :3] = arr[715:745, 681:755, :3]

    #  d) Start button: normal (776,692,970,760) <-> hover (142,834,336,902)
    inpaint_rect_feathered(arr, 784, 716, 892, 744, seed=613, sample_horiz=False, noise_amp=6.0, pad=3)
    arr[857:887, 149:259, :3] = arr[715:745, 783:893, :3]

    #  e) Reset buttons 'Сбросить' (two boxes at y=911..941, x=530..626 and x=643..739)
    inpaint_rect_feathered(arr, 535, 914, 622, 938, seed=614, sample_horiz=False, noise_amp=5.0, pad=3)
    inpaint_rect_feathered(arr, 648, 914, 735, 938, seed=615, sample_horiz=False, noise_amp=5.0, pad=3)

    img = Image.fromarray(arr, "RGBA")

    # Draw top-left title '开始新游戏'
    draw_button_text(img, 185, 50, "开始新游戏", font_size=40, hover=True, tracking=2, glow_r=4.8)

    # Draw top-right mini logo '地牢' & '清洁工' flanking red '2'
    mfont = pick_font(19, bold=True)
    md = ImageDraw.Draw(img)
    for word, xp in [("地牢", 832), ("清洁工", 901)]:
        for ox in (-1, 0, 1):
            for oy in (-1, 0, 1):
                md.text((xp + ox, 41 + oy), word, font=mfont, fill=(10, 10, 10, 230))
        md.text((xp, 41), word, font=mfont, fill=(232, 228, 218, 255))

    # Typeset left parchment Goblin letter cleanly
    pd = ImageDraw.Draw(img)
    hfont = pick_font(19, bold=True)
    bfont = pick_font(15, bold=False)
    sfont = pick_font(15, bold=True)
    ink = (26, 22, 18, 240)

    hdr = "注意，同志。"
    hbb = pd.textbbox((0, 0), hdr, font=hfont)
    pd.text((255 - (hbb[2] - hbb[0]) // 2, 146), hdr, font=hfont, fill=ink)

    paras = [
        "跟第一部相比，本作的游戏机制有了大幅改进。现在玩起来，终于跟我开发之初设想的一模一样了。",
        "主角是个军人，几十次跟死神打过照面。也就是说，哪怕游戏刚开始，哈特曼中士也不是什么可怜的病秧子，而是个搞敌后破坏的老手，什么任务都能搞定。",
        "换句话说，他极为强悍、精明、果断，精通多项特种技能，在部队里吃过不少苦，还带出过一大批新兵。他可不见得肯让别人来教他。",
        "中士的“生命值”压根儿就不会涨，在监狱星上再怎么折腾，他也不会“升级”。这回咱们扮演的是个成年人，早就定型了。",
        "不过，如果你比起硬核写实更喜欢练级养成，放心选游戏里的“替代模式”就行，那是专门为你准备的，顺带一提，做得同样扎实。",
    ]
    y = 186
    for para in paras:
        for line in wrap_chinese(pd, para, bfont, 398):
            pd.text((54, y), line, font=bfont, fill=ink)
            y += 22
        y += 10
    sig = "高级警探 Goblin"
    sbb = pd.textbbox((0, 0), sig, font=sfont)
    pd.text((448 - (sbb[2] - sbb[0]), y + 4), sig, font=sfont, fill=ink)

    # Typeset right Hartmann dossier in glowing amber-orange
    d_hdr_font = pick_font(17, bold=True)
    d_body_font = pick_font(15, bold=False)
    amber = (242, 128, 34, 255)
    amber_hi = (252, 156, 52, 255)
    sh_col = (14, 12, 10, 210)

    def draw_dossier_line(x, y, text, font, fill):
        pd.text((x + 1, y + 1), text, font=font, fill=sh_col)
        pd.text((x, y), text, font=font, fill=fill)

    draw_dossier_line(550, 228, "哈特曼中士体貌特征", d_hdr_font, amber_hi)
    draw_dossier_line(550, 268, "年龄：  38 岁", d_body_font, amber)
    draw_dossier_line(550, 290, "身高：  190 厘米", d_body_font, amber)
    draw_dossier_line(550, 312, "体重：  100 公斤", d_body_font, amber)

    dy = 358
    d_paras = [
        "欧洲人面孔。灰色双眼。薄唇，唇形寻常。鼻梁挺直，不宽。右颊有一道刀疤。下巴轮廓分明，略微前突。咬合端正。肤色偏白，但并非白化病患者。眉毛平直，眉形寻常。额头饱满，不后倾，较宽。双耳俱在。颈部粗壮结实。神情专注。体格魁梧。",
        "中士是持有资质证书的徒手格斗、冷兵器与帝国武器专家，军事与政治训练双优标兵。",
    ]
    for para in d_paras:
        for line in wrap_chinese(pd, para, d_body_font, 415):
            draw_dossier_line(550, dy, line, d_body_font, amber)
            dy += 22
        dy += 18

    # Draw all 5 bottom buttons (0px aligned normal + hover!)
    draw_button_text(img, 308, 731, "切换至替代模式", font_size=18, hover=False, tracking=1)
    draw_button_text(img, 179, 796, "切换至替代模式", font_size=18, hover=True,  tracking=1, glow_r=2.8)

    draw_button_text(img, 558, 796, "切换至标准模式", font_size=18, hover=False, tracking=1)
    draw_button_text(img, 558, 852, "切换至标准模式", font_size=18, hover=True,  tracking=1, glow_r=2.8)

    draw_button_text(img, 718, 729, "返回",     font_size=18, hover=False, tracking=2)
    draw_button_text(img, 91,  871, "返回",     font_size=18, hover=True,  tracking=2, glow_r=2.8)

    draw_button_text(img, 838, 729, "开始游戏", font_size=18, hover=False, tracking=2)
    draw_button_text(img, 204, 871, "开始游戏", font_size=18, hover=True,  tracking=2, glow_r=2.8)

    # Reset buttons (dim etched labels)
    rfont = pick_font(16, bold=True)
    for rx, col in [(578, (118, 120, 118, 220)), (691, (92, 94, 92, 210))]:
        rbb = pd.textbbox((0, 0), "重置", font=rfont)
        rw, rh = rbb[2] - rbb[0], rbb[3] - rbb[1]
        pd.text((rx - rw // 2 + 1, 926 - rh // 2 - rbb[1] + 1), "重置", font=rfont, fill=(12, 12, 12, 200))
        pd.text((rx - rw // 2, 926 - rh // 2 - rbb[1]), "重置", font=rfont, fill=col)

    out_png = os.path.join(OUT_PRV, "gui_char_zh.png")
    img.save(out_png)
    encode_dds_checked(img, "gui_char.dds")


def build_minigame(filename: str, title: str, x0: int, y0: int, x1: int, y1: int,
                   top_rgb, bot_rgb, font_size: int, seed: int):
    png_name = filename.replace(".dds", ".png")
    img = Image.open(os.path.join(ORIG_PNG_DIR, png_name)).convert("RGBA")
    arr = np.array(img)
    # Restore weathered horizontal wooden plank grain from clean left/right plank strips
    inpaint_rect_feathered(arr, x0, y0, x1, y1, seed=seed, sample_horiz=True, noise_amp=14.0, pad=6)
    img = Image.fromarray(arr, "RGBA")

    # Draw bold hand-inked comic-distressed title
    font = pick_font(font_size, bold=True)
    cx = (x0 + x1) // 2
    cy = (y0 + y1) // 2 + 2
    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    chars = list(title)
    tracking = 12
    widths = [tmp.textbbox((0, 0), ch, font=font)[2] - tmp.textbbox((0, 0), ch, font=font)[0] for ch in chars]
    total_w = sum(widths) + tracking * max(0, len(chars) - 1)
    bb0 = tmp.textbbox((0, 0), title, font=font)
    th = bb0[3] - bb0[1]
    sx = cx - total_w // 2
    sy = cy - th // 2 - bb0[1]

    # Thick rough black outline + drop shadow
    outline = Image.new("RGBA", img.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(outline)
    face = Image.new("RGBA", img.size, (0, 0, 0, 0))
    fd = ImageDraw.Draw(face)
    cur = sx
    for ch, cw in zip(chars, widths):
        od.text((cur + 3, sy + 4), ch, font=font, fill=(10, 10, 8, 220), stroke_width=5, stroke_fill=(10, 10, 8, 240))
        od.text((cur, sy), ch, font=font, fill=(14, 12, 10, 255), stroke_width=5, stroke_fill=(14, 12, 10, 255))
        fd.text((cur, sy), ch, font=font, fill=(255, 255, 255, 255))
        cur += cw + tracking

    img.alpha_composite(outline)
    dist = apply_distress(face, top_rgb, bot_rgb, y0 + 8, y1 - 8, seed=seed + 50, chip=0.28, crack=0.22)
    img.alpha_composite(dist)

    out_png = os.path.join(OUT_PRV, filename.replace(".dds", "_zh.png"))
    img.save(out_png)
    encode_dds_checked(img, filename)


def encode_dds_checked(img: Image.Image, filename: str):
    orig_dds = os.path.join(ORIG_DDS_DIR, filename)
    out_dds = os.path.join(OUT_DDS, filename)
    orig_bytes = open(orig_dds, "rb").read()
    hdr = orig_bytes[:128]
    fourcc = hdr[84:88]
    mips = int.from_bytes(hdr[28:32], "little") or 1
    w = int.from_bytes(hdr[16:20], "little")
    h = int.from_bytes(hdr[12:16], "little")
    assert img.size == (w, h), f"Size mismatch {filename}: {img.size} != {(w, h)}"
    # Build mip chain matching original
    payload = bytearray(hdr)
    cur = img.convert("RGBA")
    for lvl in range(mips):
        mw = max(1, w >> lvl)
        mh = max(1, h >> lvl)
        if lvl > 0:
            cur = img.convert("RGBA").resize((mw, mh), Image.LANCZOS)
        if fourcc == b"DXT1":
            payload.extend(dxt_enc.encode_dxt1_level(cur))
        elif fourcc == b"DXT5":
            payload.extend(dxt_enc.encode_dxt5_level(cur))
        else:
            raise ValueError(f"Unsupported FourCC {fourcc} for {filename}")
    assert len(payload) == len(orig_bytes), f"Byte-exact mismatch on {filename}: {len(payload)} != {len(orig_bytes)}"
    with open(out_dds, "wb") as f:
        f.write(payload)
    print(f"Encoded {filename:24s} ({w}x{h} {fourcc.decode()} mips={mips}) -> {len(payload):,} B [EXACT MATCH]")


def main():
    # 1 & 2: Reuse byte-exact PA1 startsplash.dds & logo_corner.dds (verified pixel-identical originals)
    for fn in ["startsplash.dds", "logo_corner.dds"]:
        src_dds = os.path.join(PA1_UI_DDS, fn)
        dst_dds = os.path.join(OUT_DDS, fn)
        orig_len = os.path.getsize(os.path.join(ORIG_DDS_DIR, fn))
        assert os.path.getsize(src_dds) == orig_len, f"PA1 reuse size mismatch on {fn}"
        shutil.copy2(src_dds, dst_dds)
        Image.open(dst_dds).convert("RGBA").save(os.path.join(OUT_PRV, fn.replace(".dds", "_zh.png")))
        print(f"Reused  {fn:24s} from PA1 -> {orig_len:,} B [EXACT MATCH]")

    # 3: mainmenu.dds
    build_mainmenu()
    # 4: gui_char.dds
    build_gui_char()
    # 5, 6, 7: minigames
    build_minigame("minigames_21.dds",       "二十一点", 322, 54, 696, 148, (242, 194, 52), (195, 118, 24), 74, seed=701)
    build_minigame("minigames_bones.dds",    "掷骰子",   306, 52, 696, 148, (238, 224, 192), (178, 152, 114), 76, seed=702)
    build_minigame("minigames_roulette.dds", "轮盘赌",   242, 46, 784, 150, (246, 128, 36), (186, 56, 16),  76, seed=703)


if __name__ == "__main__":
    main()
