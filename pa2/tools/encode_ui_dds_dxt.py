#!/usr/bin/env python3
"""
Encode the 3 finalized localized UI PNGs into bit-exact original DDS formats
matching data.pak headers, FourCC, mipmap counts, and byte lengths:
  - startsplash.dds : 512x256,   DXT1, 1 mip   -> exact 65,664 bytes
  - mainmenu.dds    : 1024x1024, DXT1, 11 mips -> exact 699,192 bytes
  - logo_corner.dds : 256x128,   DXT5, 0 mips  -> exact 32,896 bytes
"""
import sp2_paths
import os
import struct
import sys
import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRV_DIR = os.path.join(ROOT, "work", "ui_preview")
OUT_DDS = os.path.join(ROOT, "l10n", "ui_dds")
DATA_PAK = os.path.join(str(sp2_paths.GAME_DIR), 'data.pak')
sys.path.insert(0, os.path.join(ROOT, "tools"))
import pak_tool


def rgb888_to_rgb565(r, g, b):
    return ((r.astype(np.uint16) >> 3) << 11) | ((g.astype(np.uint16) >> 2) << 5) | (b.astype(np.uint16) >> 3)


def rgb565_to_rgb888(c):
    r = ((c >> 11) & 31).astype(np.float32) * (255.0 / 31.0)
    g = ((c >> 5) & 63).astype(np.float32) * (255.0 / 63.0)
    b = (c & 31).astype(np.float32) * (255.0 / 31.0)
    return np.stack([r, g, b], axis=-1)


def encode_dxt1_level(img_rgb: Image.Image) -> bytes:
    """Vectorized 4-color opaque BC1/DXT1 block compressor."""
    w, h = img_rgb.size
    arr = np.array(img_rgb.convert("RGB"), dtype=np.uint8)
    # Pad tiny mip levels (<4x4) by clamping edge pixels
    pw = max(4, (w + 3) & ~3)
    ph = max(4, (h + 3) & ~3)
    if pw != w or ph != h:
        pad = np.empty((ph, pw, 3), dtype=np.uint8)
        for y in range(ph):
            for x in range(pw):
                pad[y, x] = arr[min(y, h - 1), min(x, w - 1)]
        arr = pad

    bh, bw = ph // 4, pw // 4
    blocks = arr.reshape(bh, 4, bw, 4, 3).transpose(0, 2, 1, 3, 4).reshape(-1, 16, 3).astype(np.float32)
    n = blocks.shape[0]

    # Bounding-box endpoints shrunk slightly (inset 1/16) for better quality
    cmin = blocks.min(axis=1)
    cmax = blocks.max(axis=1)
    inset = (cmax - cmin) * (1.0 / 16.0)
    c0_f = np.clip(cmax - inset, 0, 255).astype(np.uint8)
    c1_f = np.clip(cmin + inset, 0, 255).astype(np.uint8)

    c0 = rgb888_to_rgb565(c0_f[:, 0], c0_f[:, 1], c0_f[:, 2])
    c1 = rgb888_to_rgb565(c1_f[:, 0], c1_f[:, 1], c1_f[:, 2])

    # Ensure c0 > c1 for 4-color opaque mode (when c0 == c1, 4-color/3-color both map idx 0 to c0)
    swap = c0 < c1
    c0_s = np.where(swap, c1, c0)
    c1_s = np.where(swap, c0, c1)
    c0, c1 = c0_s, c1_s

    # Palette: p0=c0, p1=c1, p2=(2*c0+c1)/3, p3=(c0+2*c1)/3
    p0 = rgb565_to_rgb888(c0)
    p1 = rgb565_to_rgb888(c1)
    p2 = (2.0 * p0 + p1) / 3.0
    p3 = (p0 + 2.0 * p1) / 3.0
    pal = np.stack([p0, p1, p2, p3], axis=1)  # (N, 4, 3)

    # Nearest palette index per pixel (weighted perceptual distance)
    diff = blocks[:, :, None, :] - pal[:, None, :, :]  # (N, 16, 4, 3)
    w_rgb = np.array([0.299, 0.587, 0.114], dtype=np.float32)
    dist = (diff * diff * w_rgb).sum(axis=-1)  # (N, 16, 4)
    idx = np.argmin(dist, axis=-1).astype(np.uint32)  # (N, 16)
    # When c0 == c1, force index 0 (avoids transparent black in 3-color mode!)
    eq = (c0 == c1)
    idx[eq] = 0

    shifts = (np.arange(16, dtype=np.uint32) * 2)[None, :]
    bits = np.bitwise_or.reduce(idx << shifts, axis=1)

    out = np.empty((n,), dtype=[("c0", "<u2"), ("c1", "<u2"), ("bits", "<u4")])
    out["c0"] = c0
    out["c1"] = c1
    out["bits"] = bits
    return out.tobytes()


def encode_dxt5_level(img_rgba: Image.Image) -> bytes:
    """Vectorized BC3/DXT5 block compressor (8-byte alpha + 8-byte BC1 color)."""
    w, h = img_rgba.size
    arr = np.array(img_rgba.convert("RGBA"), dtype=np.uint8)
    pw = max(4, (w + 3) & ~3)
    ph = max(4, (h + 3) & ~3)
    bh, bw = ph // 4, pw // 4
    blocks = arr.reshape(bh, 4, bw, 4, 4).transpose(0, 2, 1, 3, 4).reshape(-1, 16, 4)
    n = blocks.shape[0]

    # --- Alpha block (8-value interpolated mode: a0 > a1) ---
    alpha = blocks[:, :, 3].astype(np.float32)  # (N, 16)
    a0 = alpha.max(axis=1).astype(np.uint8)
    a1 = alpha.min(axis=1).astype(np.uint8)
    # Force 8-value mode when a0 == a1 (if a0 > 0 set a1 = a0 - 1, else a0 = 1, a1 = 0)
    eq = (a0 == a1)
    a1 = np.where(eq & (a0 > 0), a0 - 1, a1)
    a0 = np.where(eq & (a0 == 0), 1, a0)

    af0 = a0.astype(np.float32)
    af1 = a1.astype(np.float32)
    apal = np.stack([
        af0,
        af1,
        (6.0 * af0 + 1.0 * af1) / 7.0,
        (5.0 * af0 + 2.0 * af1) / 7.0,
        (4.0 * af0 + 3.0 * af1) / 7.0,
        (3.0 * af0 + 4.0 * af1) / 7.0,
        (2.0 * af0 + 5.0 * af1) / 7.0,
        (1.0 * af0 + 6.0 * af1) / 7.0,
    ], axis=1)  # (N, 8)
    adist = np.abs(alpha[:, :, None] - apal[:, None, :])  # (N, 16, 8)
    aidx = np.argmin(adist, axis=-1).astype(np.uint64)  # (N, 16)
    ashifts = (np.arange(16, dtype=np.uint64) * 3)[None, :]
    abits = np.bitwise_or.reduce(aidx << ashifts, axis=1)  # 48-bit packed

    # --- Color block (reuse DXT1 encoder on RGB) ---
    color_bytes = np.frombuffer(encode_dxt1_level(img_rgba.convert("RGB")), dtype=np.uint8).reshape(n, 8)

    out = np.empty((n, 16), dtype=np.uint8)
    out[:, 0] = a0
    out[:, 1] = a1
    for b in range(6):
        out[:, 2 + b] = ((abits >> (b * 8)) & 0xFF).astype(np.uint8)
    out[:, 8:16] = color_bytes
    return out.tobytes()


def main():
    dp, _ = pak_tool.read_index(DATA_PAK)
    dp_map = {e["name"].lower(): e for e in dp}

    specs = [
        ("startsplash.dds", "startsplash_zh.png", "DXT1", 1),
        ("mainmenu.dds",    "mainmenu_zh.png",    "DXT1", 11),
        ("logo_corner.dds", "logo_corner_zh.png", "DXT5", 1),
    ]

    for dds_name, png_name, fmt, mips in specs:
        orig_bytes = pak_tool.read_entry_bytes(DATA_PAK, dp_map[dds_name])
        orig_hdr = orig_bytes[:128]
        img = Image.open(os.path.join(PRV_DIR, png_name)).convert("RGBA")

        payload = bytearray(orig_hdr)
        cur = img
        for level in range(mips):
            if fmt == "DXT1":
                payload.extend(encode_dxt1_level(cur))
            else:
                payload.extend(encode_dxt5_level(cur))
            nw = max(1, cur.width // 2)
            nh = max(1, cur.height // 2)
            if level + 1 < mips:
                cur = cur.resize((nw, nh), Image.Resampling.LANCZOS)

        assert len(payload) == len(orig_bytes), f"{dds_name}: size {len(payload)} != orig {len(orig_bytes)}"
        out_path = os.path.join(OUT_DDS, dds_name)
        with open(out_path, "wb") as f:
            f.write(payload)

        # Round-trip decode verification via Pillow!
        dec = Image.open(out_path).convert("RGBA")
        assert dec.size == img.size, f"Decoded size mismatch for {dds_name}"
        a_ref = np.array(img, dtype=np.float32)
        a_dec = np.array(dec, dtype=np.float32)
        mse = np.mean((a_ref - a_dec) ** 2)
        psnr = 99.0 if mse < 1e-6 else 10.0 * np.log10((255.0 ** 2) / mse)
        print(f"[OK] {dds_name:<18} fmt={fmt} mips={mips:<2} bytes={len(payload)} (== orig!) PSNR={psnr:.2f} dB")


if __name__ == "__main__":
    main()
