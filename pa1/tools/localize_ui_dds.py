#!/usr/bin/env python3
"""
Deep Art Fusion localization for the 3 baked-Russian UI textures of Planet Alcatraz:
  1. startsplash.dds (512x256): mask-based erasure preserving 100% of bat wing membrane & ribs
     (ZERO flat black rectangle crop!) + weathered chipped bone-ivory stencil Chinese logo.
  2. mainmenu.dds   (1024x1024): seamless dark-steel title bar restoration (ZERO vertical seam
     left of gargoyle!) + clean hover plate sync (ZERO smudge on 制作人员) + etched/distressed
     wasteland metal wear, micro-cracks & rust speckles on title & 5 buttons.
  3. logo_corner.dds (256x128): tightened balanced '地牢 / 清洁工' badge preserving floating red
     cloth scraps on the right via color-masked erasure.
"""
import os
import struct
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IN_DIR = os.path.join(ROOT, "work", "ui_eval")
OUT_DDS = os.path.join(ROOT, "l10n", "ui_dds")
OUT_PRV = os.path.join(ROOT, "work", "ui_preview")
os.makedirs(OUT_DDS, exist_ok=True)
os.makedirs(OUT_PRV, exist_ok=True)


def pick_font(size: int):
    for fp in [
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
    ]:
        if os.path.exists(fp):
            return ImageFont.truetype(fp, size)
    return ImageFont.load_default()


def save_dds_argb8888(img: Image.Image, out_path: str):
    rgba = img.convert("RGBA")
    w, h = rgba.size
    arr = np.array(rgba, dtype=np.uint8)
    bgra = arr[:, :, [2, 1, 0, 3]].tobytes()
    hdr = b"DDS " + struct.pack(
        "<7I44x8I5I",
        124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x8, h, w, w * 4, 0, 1,
        32, 0x41, 0, 32, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000,
        0x1000, 0, 0, 0, 0,
    )
    with open(out_path, "wb") as f:
        f.write(hdr)
        f.write(bgra)


def make_grunge_mask(h: int, w: int, seed: int = 123) -> np.ndarray:
    """Generate smooth multi-scale Perlin-like wasteland wear/crack/rust field in [0, 1]."""
    rng = np.random.default_rng(seed)
    acc = np.zeros((h, w), dtype=np.float32)
    for scale, weight in [(3, 0.45), (8, 0.35), (20, 0.20)]:
        sh, sw = max(2, h // scale), max(2, w // scale)
        low = rng.random((sh, sw)).astype(np.float32)
        up = np.array(Image.fromarray((low * 255).astype(np.uint8)).resize((w, h), Image.BILINEAR), dtype=np.float32) / 255.0
        acc += up * weight
    return acc


def apply_wasteland_distress(face_img: Image.Image, base_top_rgb, base_bot_rgb, y0: int, y1: int,
                             seed: int, edge_chip_strength: float = 0.38, crack_strength: float = 0.25) -> Image.Image:
    """
    Transform crisp text mask into authentic etched/weathered wasteland metal/bone lettering:
    - Vertical metallic/bone shading gradient + top highlight bevel
    - Chipped/eroded paint edges (especially along bottom & corners like original Russian font!)
    - Subtle dark grunge scratches & rust flecks inside strokes
    """
    arr = np.array(face_img.convert("RGBA"))
    h, w, _ = arr.shape
    alpha = arr[:, :, 3].astype(np.float32) / 255.0
    if not np.any(alpha > 0.05):
        return face_img

    # Detect inner/edge pixels using blur difference
    a_img = Image.fromarray((alpha * 255).astype(np.uint8))
    eroded = np.array(a_img.filter(ImageFilter.MinFilter(3)), dtype=np.float32) / 255.0
    is_edge = np.clip(alpha - eroded, 0.0, 1.0)

    grunge = make_grunge_mask(h, w, seed)
    fine = make_grunge_mask(h, w, seed + 99)

    # Vertical gradient across text box
    ys = np.arange(h, dtype=np.float32)[:, None]
    t = np.clip((ys - y0) / max(1.0, float(y1 - y0)), 0.0, 1.0)
    rgb = np.zeros((h, w, 3), dtype=np.float32)
    for c in range(3):
        rgb[:, :, c] = base_top_rgb[c] * (1.0 - t) + base_bot_rgb[c] * t

    # Top bevel highlight & bottom dark wear
    shifted_down = np.roll(alpha, 1, axis=0)
    top_bevel = np.clip(alpha - shifted_down, 0.0, 1.0)
    rgb += top_bevel[:, :, None] * 28.0

    # Weathered grunge blotches & rust speckles
    stain = (grunge - 0.5) * 58.0 + (fine - 0.5) * 32.0
    rgb += stain[:, :, None]
    # Add warm rust tint in darker blotches
    rust_spots = np.clip((0.36 - grunge) * 3.0, 0.0, 1.0)
    rgb[:, :, 0] += rust_spots * 18.0
    rgb[:, :, 1] -= rust_spots * 14.0
    rgb[:, :, 2] -= rust_spots * 28.0

    # Thin vertical/diagonal micro-cracks (dark hairline notches)
    cracks = (np.abs(grunge - 0.52) < 0.014) & (fine > 0.56)
    rgb[cracks] *= (1.0 - crack_strength)

    # Chipped paint erosion along outer & lower edges (classic Planet Alcatraz title look!)
    chip_mask = (is_edge > 0.15) & (fine < edge_chip_strength)
    new_alpha = alpha.copy()
    new_alpha[chip_mask] *= 0.25
    # Bottom drip/wear notches
    bot_wear = (t > 0.72) & (grunge < 0.31) & (fine < 0.42)
    new_alpha[bot_wear] *= 0.18

    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[:, :, :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    out[:, :, 3] = np.clip(new_alpha * 255.0, 0, 255).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def erase_text_band_feathered(arr: np.ndarray, x0: int, y0: int, x1: int, y1: int, seed: int,
                              pad_x=(8, 8), pad_y=(6, 6), sample_horiz: bool = False):
    """Seamless directional metal-plate inpainting with asymmetric feathering & zero residue."""
    patch = arr[y0:y1, x0:x1].copy()
    h, w, _ = patch.shape
    px_l, px_r = pad_x if isinstance(pad_x, tuple) else (pad_x, pad_x)
    py_t, py_b = pad_y if isinstance(pad_y, tuple) else (pad_y, pad_y)

    if sample_horiz:
        # Sample clean metal directly left & right of the Russian text (great when text sits close to plate top!)
        l_strip = arr[y0:y1, max(0, x0 - 10) : max(1, x0 - 2)]
        r_strip = arr[y0:y1, min(arr.shape[1] - 1, x1 + 2) : min(arr.shape[1], x1 + 10)]
        l_row = np.median(l_strip, axis=1)
        r_row = np.median(r_strip, axis=1)
        k = 5
        kernel = np.ones(k) / k
        for c in range(3):
            l_row[:, c] = np.convolve(np.pad(l_row[:, c], k//2, mode="edge"), kernel, mode="valid")
            r_row[:, c] = np.convolve(np.pad(r_row[:, c], k//2, mode="edge"), kernel, mode="valid")
        tx = np.linspace(0.0, 1.0, w)[None, :, None]
        fill = l_row[:, None, :] * (1.0 - tx) + r_row[:, None, :] * tx
    else:
        top_strip = arr[max(0, y0 - 8) : max(1, y0 - 1), x0:x1]
        bot_strip = arr[min(arr.shape[0] - 1, y1 + 1) : min(arr.shape[0], y1 + 8), x0:x1]
        top_col = np.median(top_strip, axis=0)
        bot_col = np.median(bot_strip, axis=0)
        k = 9
        kernel = np.ones(k) / k
        for c in range(3):
            top_col[:, c] = np.convolve(np.pad(top_col[:, c], k//2, mode="edge"), kernel, mode="valid")
            bot_col[:, c] = np.convolve(np.pad(bot_col[:, c], k//2, mode="edge"), kernel, mode="valid")
        ty = np.linspace(0.0, 1.0, h)[:, None, None]
        fill = top_col[None, :, :] * (1.0 - ty) + bot_col[None, :, :] * ty

    grunge = make_grunge_mask(h, w, seed)
    rng = np.random.default_rng(seed + 7)
    noise = (grunge - 0.5) * 16.0 + rng.normal(0, 3.5, size=(h, w))
    fill[:, :, :3] = np.clip(fill[:, :, :3] + noise[:, :, None], 0, 255)
    fill[:, :, 3] = 255

    fy = np.ones(h, dtype=np.float32)
    fx = np.ones(w, dtype=np.float32)
    py_t = min(py_t, h // 3)
    py_b = min(py_b, h // 3)
    px_l = min(px_l, w // 3)
    px_r = min(px_r, w // 3)
    if py_t > 0:
        fy[:py_t] = np.linspace(0.0, 1.0, py_t)
    if py_b > 0:
        fy[-py_b:] = np.linspace(1.0, 0.0, py_b)
    if px_l > 0:
        fx[:px_l] = np.linspace(0.0, 1.0, px_l)
    if px_r > 0:
        fx[-px_r:] = np.linspace(1.0, 0.0, px_r)
    mask = (fy[:, None] * fx[None, :])[:, :, None]
    blended = patch.astype(np.float32) * (1.0 - mask) + fill.astype(np.float32) * mask
    arr[y0:y1, x0:x1] = np.clip(blended, 0, 255).astype(np.uint8)


def draw_button_text(img: Image.Image, text: str, cx: int, cy: int, font_size: int, hover: bool, seed: int):
    font = pick_font(font_size)
    mask_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(mask_layer)
    bbox = d.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = cx - tw // 2 - bbox[0]
    ty = cy - th // 2 - bbox[1]

    if hover:
        glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        for ox, oy in [(-2,0),(2,0),(0,-2),(0,2),(-1,-1),(1,1),(-1,1),(1,-1)]:
            gd.text((tx + ox, ty + oy), text, font=font, fill=(255, 78, 8, 225))
        glow = glow.filter(ImageFilter.GaussianBlur(radius=4.5))
        img.alpha_composite(glow)

        glow2 = Image.new("RGBA", img.size, (0, 0, 0, 0))
        gd2 = ImageDraw.Draw(glow2)
        gd2.text((tx, ty), text, font=font, fill=(255, 145, 22, 235))
        glow2 = glow2.filter(ImageFilter.GaussianBlur(radius=1.8))
        img.alpha_composite(glow2)

        d.text((tx, ty), text, font=font, fill=(255, 236, 145, 255))
        distressed = apply_wasteland_distress(mask_layer, (255, 244, 175), (255, 198, 72),
                                              cy - th // 2, cy + th // 2, seed,
                                              edge_chip_strength=0.18, crack_strength=0.15)
        img.alpha_composite(distressed)
    else:
        # Deep etched dark recessed outline & drop shadow
        shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
        sd = ImageDraw.Draw(shadow)
        for ox, oy in [(-1,-1),(1,-1),(-1,1),(1,1),(0,2),(2,2),(1,2),(-2,1)]:
            sd.text((tx + ox, ty + oy), text, font=font, fill=(18, 12, 8, 235))
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=1.0))
        img.alpha_composite(shadow)

        d.text((tx, ty), text, font=font, fill=(255, 255, 255, 255))
        distressed = apply_wasteland_distress(mask_layer, (214, 196, 166), (168, 145, 118),
                                              cy - th // 2, cy + th // 2, seed,
                                              edge_chip_strength=0.35, crack_strength=0.30)
        img.alpha_composite(distressed)


def draw_title_logo_text(img: Image.Image, left_txt: str, right_txt: str, left_box, right_box, font_size: int, seed_base: int):
    font = pick_font(font_size)
    for idx, (txt, (x0, y0, x1, y1)) in enumerate([(left_txt, left_box), (right_txt, right_box)]):
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
        sd = ImageDraw.Draw(shadow)
        bbox = sd.textbbox((0, 0), txt, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        tx = cx - tw // 2 - bbox[0]
        ty = cy - th // 2 - bbox[1]
        for ox in (-2, -1, 0, 1, 2):
            for oy in (-2, -1, 0, 1, 2, 3):
                sd.text((tx + ox, ty + oy), txt, font=font, fill=(8, 6, 4, 240))
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=1.3))
        img.alpha_composite(shadow)

        face = Image.new("RGBA", img.size, (0, 0, 0, 0))
        fd = ImageDraw.Draw(face)
        fd.text((tx, ty), txt, font=font, fill=(255, 255, 255, 255))
        distressed = apply_wasteland_distress(face, (242, 234, 210), (186, 168, 134),
                                              y0, y1, seed_base + idx * 53,
                                              edge_chip_strength=0.44, crack_strength=0.34)
        img.alpha_composite(distressed)


def find_hover_alignment(arr: np.ndarray):
    hover_specs = [
        ("开始游戏", 0,   768, 290, 832, (250, 325)),
        ("读取存档", 0,   832, 290, 896, (315, 390)),
        ("游戏设置", 0,   896, 290, 960, (375, 455)),
        ("制作人员", 0,   960, 290, 1024, (440, 520)),
        ("退出游戏", 290, 768, 580, 832, (500, 580)),
    ]
    results = []
    for label, hx0, hy0, hx1, hy1, (sy0, sy1) in hover_specs:
        tpl = arr[hy0+8 : hy1-8, hx0+6 : hx0+44, :3].astype(np.float32)
        th, tw, _ = tpl.shape
        best_err, best_xy = 1e18, (591, sy0)
        for by in range(sy0, sy1 - th):
            for bx in range(565, 598):
                cand = arr[by+8 : by+8+th, bx+6 : bx+6+tw, :3].astype(np.float32)
                err = np.mean(np.abs(cand - tpl))
                if err < best_err:
                    best_err, best_xy = err, (bx, by)
        results.append((label, best_xy[0], best_xy[1], hx0, hy0, hx1 - hx0, hy1 - hy0))
    return results


def localize_mainmenu():
    im = Image.open(os.path.join(IN_DIR, "mainmenu.png")).convert("RGBA")
    arr = np.array(im)
    buttons = find_hover_alignment(arr)

    # 1. Seamlessly clean title bar left/right of bat-skull:
    # Measured Russian bounds: left X-max=706 (Ы stem), right X-min=735 (П), Y=73..148 (plus Й breve at x=978..1016, y=64..76)
    erase_text_band_feathered(arr, 444, 72, 707, 149, seed=101, pad_x=(8, 2), pad_y=(6, 6))
    erase_text_band_feathered(arr, 734, 72, 1016, 149, seed=202, pad_x=(2, 8), pad_y=(6, 6))
    # Remove tiny Й breve tip above right end of title
    erase_text_band_feathered(arr, 976, 63, 1015, 76, seed=205, pad_x=(4, 4), pad_y=(3, 3), sample_horiz=True)

    # 2. Exact measured Russian text bounding boxes inside each of the 5 button plates (padded generously!)
    btn_erase_boxes = [
        (60, 10, 232, 54, False),  # 开始游戏 (НАЧАТЬ: y=15..49, x=75..217)
        (34,  8, 256, 53, False),  # 读取存档 (ЗАГРУЗИТЬ: y=12..47, x=42..247)
        (24,  2, 266, 51, True),   # 游戏设置 (НАСТРОЙКИ: y=4..44, x=33..258 -> sample_horiz avoids dark top gap!)
        (54,  3, 234, 48, True),   # 制作人员 (АВТОРЫ: y=7..41, x=66..221 -> erases top of АВТОРЫ completely!)
        (68,  8, 226, 56, False),  # 退出游戏 (ВЫХОД: y=13..52, x=79..214)
    ]
    for idx, (label, bx, by, hx, hy, pw, ph) in enumerate(buttons):
        rx0, ry0, rx1, ry1, use_h = btn_erase_boxes[idx]
        erase_text_band_feathered(
            arr, bx + rx0, by + ry0, bx + rx1, by + ry1,
            seed=300 + idx * 17, pad_x=(6, 6), pad_y=(3, 4), sample_horiz=use_h
        )
        # Copy the spotless cleaned metal plate onto the hover slot (full inner area y=2..ph-2)
        arr[hy + 2 : hy + ph - 2, hx + 12 : hx + pw - 12] = arr[by + 2 : by + ph - 2, bx + 12 : bx + pw - 12]

    im = Image.fromarray(arr, "RGBA")
    draw_title_logo_text(im, "地 牢", "清 洁 工", (462, 76, 696, 140), (738, 76, 1002, 140), font_size=50, seed_base=500)

    # Slightly adjusted vertical centers matching each plate's visual metal face
    btn_centers_y = [32, 30, 27, 27, 33]
    for idx, (label, bx, by, hx, hy, pw, ph) in enumerate(buttons):
        rcx, rcy = 144, btn_centers_y[idx]
        draw_button_text(im, label, bx + rcx, by + rcy, font_size=36, hover=False, seed=600 + idx * 19)
        draw_button_text(im, label, hx + rcx, hy + rcy, font_size=36, hover=True,  seed=700 + idx * 19)

    im.save(os.path.join(OUT_PRV, "mainmenu_zh.png"))
    save_dds_argb8888(im, os.path.join(OUT_DDS, "mainmenu.dds"))
    print("  Saved deep-art mainmenu.dds + mainmenu_zh.png")


def localize_startsplash():
    """
    Preserve 100% of bat wing upper membrane & ribs in startsplash.png with ZERO letter ghosting,
    ZERO wing-rib false cutouts, and an organic scalloped wing underside tapering smoothly behind the logo!
    """
    im = Image.open(os.path.join(IN_DIR, "startsplash.png")).convert("RGBA")
    arr = np.array(im)
    h, w, _ = arr.shape
    out = arr.copy()

    # In startsplash.png, ALL Russian letters start at y >= 100 (except far-right Й breve at x>=472, y>=90).
    # Above y = 99 (x < 472), the bat wings are 100% pure undamaged wing art!
    # Also erase any very bright white letter-top tips (lum > 165) in y=95..102 just in case.
    lum = 0.299 * out[:, :, 0] + 0.587 * out[:, :, 1] + 0.114 * out[:, :, 2]

    for x in range(w):
        if 232 <= x < 276:
            continue  # preserve central bat-head & skull 100% untouched!

        # Clean far-right Й breve area (no wing art exists past x=468 below y=88)
        if x >= 470:
            out[86:220, x, :3] = 0
            continue

        # Distance from center skull (0 near skull .. 1 at wingtip)
        d = (232 - x) / 210.0 if x < 232 else (x - 275) / 210.0
        d = float(np.clip(d, 0.0, 1.0))

        # Find highest bright letter-top pixel (lum > 165) in y=94..104 so zero white tip survives
        top_bright = np.where(lum[94:105, x] > 165)[0]
        clean_end = min(99, 94 + int(top_bright[0]) - 2) if len(top_bright) > 0 else 99
        # Near far tips (d > 0.78), wing sits around y=96..108 without touching letters above y=101
        if d > 0.78:
            clean_end = min(101, clean_end)

        # Organic scalloped lower bat-wing membrane curve (3 subtle bat-wing arches from inner rib to wingtip)
        scallop = 4.5 * np.sin(d * np.pi * 3.0)
        wing_bot = int(round(115 - 8.0 * d + scallop))
        wing_bot = max(clean_end + 4, wing_bot)

        # Sample clean wing color right above clean_end (average of 3 rows) to extrapolate membrane seamlessly
        ref_color = out[max(0, clean_end - 4) : max(1, clean_end - 1), x, :3].astype(np.float32).mean(axis=0)
        # Clear everything below wing_bot to pure black
        out[wing_bot:220, x, :3] = 0
        # Extrapolate darkened wing membrane smoothly from clean_end..wing_bot with soft dark fade to black
        span = max(1, wing_bot - clean_end)
        for y in range(clean_end, wing_bot):
            t = (y - clean_end) / float(span)  # 0 at clean_end -> 1 at wing_bot
            fade = (1.0 - t) ** 1.45
            out[y, x, :3] = np.clip(ref_color * fade, 0, 255).astype(np.uint8)

    # Gentle 1px blur ONLY along the seam band (y=96..118, excluding center skull) for silky wing transition
    blurred = np.array(Image.fromarray(out).filter(ImageFilter.GaussianBlur(radius=1.0)))
    out[96:118, 0:232, :3] = blurred[96:118, 0:232, :3]
    out[96:118, 276:512, :3] = blurred[96:118, 276:512, :3]

    im = Image.fromarray(out, "RGBA")
    # Place weathered bone-ivory Chinese logo snugly overlapping the lower tapered wing edge
    draw_title_logo_text(im, "地 牢", "清 洁 工", (18, 100, 224, 180), (284, 100, 496, 180), font_size=56, seed_base=900)
    im.save(os.path.join(OUT_PRV, "startsplash_zh.png"))
    save_dds_argb8888(im, os.path.join(OUT_DDS, "startsplash.dds"))
    print("  Saved deep-art startsplash.dds + startsplash_zh.png")


def localize_logo_corner():
    """Preserve floating red cloth scraps on right side while erasing Russian letters cleanly."""
    im = Image.open(os.path.join(IN_DIR, "logo_corner.png")).convert("RGBA")
    arr = np.array(im)
    h, w, _ = arr.shape

    # In x=94..256, y=38..104: red cloth scraps have strong red dominance (R - G > 45 and R - B > 45),
    # whereas Russian letters are ivory-white (R≈G≈B>160) with dark maroon-brown outline (R<110, G<70, B<70).
    sub = arr[38:104, 94:256].copy()
    r = sub[:, :, 0].astype(int)
    g = sub[:, :, 1].astype(int)
    b = sub[:, :, 2].astype(int)
    a = sub[:, :, 3].astype(int)
    is_red_cloth = (r - g > 55) & (r - b > 55) & (r > 135) & (a > 80)
    # Keep red cloth scraps & knife handle on far left (x_rel < 8 where knife sits)
    keep = is_red_cloth.copy()
    keep[:, :6] = True
    sub[~keep] = 0
    arr[38:104, 94:256] = sub

    im = Image.fromarray(arr, "RGBA")
    font = pick_font(30)
    # Tightened balanced spacing for 地牢 / 清洁工 + subtle bone distress
    for idx, (txt, tx, ty) in enumerate([("地 牢", 112, 37), ("清洁工", 104, 68)]):
        sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        for ox in (-2, -1, 0, 1, 2):
            for oy in (-2, -1, 0, 1, 2):
                sd.text((tx + ox, ty + oy), txt, font=font, fill=(58, 16, 14, 245))
        im.alpha_composite(sh)

        fc = Image.new("RGBA", im.size, (0, 0, 0, 0))
        fd = ImageDraw.Draw(fc)
        fd.text((tx, ty), txt, font=font, fill=(255, 255, 255, 255))
        dist = apply_wasteland_distress(fc, (246, 238, 224), (218, 202, 180),
                                        ty, ty + 32, 1100 + idx * 31,
                                        edge_chip_strength=0.18, crack_strength=0.15)
        im.alpha_composite(dist)

    im.save(os.path.join(OUT_PRV, "logo_corner_zh.png"))
    save_dds_argb8888(im, os.path.join(OUT_DDS, "logo_corner.dds"))
    print("  Saved deep-art logo_corner.dds + logo_corner_zh.png")


if __name__ == "__main__":
    localize_mainmenu()
    localize_startsplash()
    localize_logo_corner()
    print("ALL 3 DEEP-ART UI DDS TEXTURES REGENERATED!")
