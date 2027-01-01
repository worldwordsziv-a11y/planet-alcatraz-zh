import pa_paths
import os, struct, zlib
from PIL import Image

game_dir = str(pa_paths.GAME_DIR)
out_ui = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'work', 'ui_eval')
os.makedirs(out_ui, exist_ok=True)

# 1. Inspect .rdata around %s_%d_%d.efn (0x0068180c) and Verdana (0x007dd888)
with open(os.path.join(game_dir, 'Erasers.exe'), 'rb') as f:
    exe = f.read()

import pefile
pe = pefile.PE(data=exe)
base = pe.OPTIONAL_HEADER.ImageBase
def va2off(va):
    rva = va - base
    for s in pe.sections:
        if s.VirtualAddress <= rva < s.VirtualAddress + max(s.Misc_VirtualSize, s.SizeOfRawData):
            return s.PointerToRawData + (rva - s.VirtualAddress)
    return None

print('=== .rdata around %s_%d_%d.efn (0x0068180c) ===')
o = va2off(0x0068180c)
print(repr(exe[o-128:o+192]))

print('\n=== .data around Verdana (0x007dd888) ===')
o2 = va2off(0x007dd888)
print(repr(exe[o2-64:o2+192]))

print('\n=== .rdata around text.csv (0x0067b0a0) ===')
o3 = va2off(0x0067b0a0)
print(repr(exe[o3-128:o3+192]))

# 2. Check .bik videos in res/video
vdir = os.path.join(game_dir, 'res', 'video')
print('\n=== res/video/*.bik ===')
for fn in sorted(os.listdir(vdir)):
    fp = os.path.join(vdir, fn)
    sz = os.path.getsize(fp)
    with open(fp, 'rb') as f:
        hdr = f.read(44)
    magic = hdr[:4]
    frames, w, h, fps_num, fps_den = struct.unpack_from('<I4xIIII', hdr, 8)
    dur = (frames * fps_den / fps_num) if fps_num else 0
    print(f'  {fn:<28} {sz/1024/1024:>6.2f} MB  {w}x{h}  {frames:>4} frames  ~{dur:>5.1f}s')

# 3. Extract main UI DDS files from data.pak / media03.bm and convert to PNG for visual inspection
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pak_tool

eff = {}
for fn in ['data.pak', 'media01.bm', 'media03.bm']:
    p = os.path.join(game_dir, fn)
    ents, _ = pak_tool.read_index(p)
    for e in ents:
        eff[e['name'].lower()] = (p, e)

targets = [
    'mainmenu.dds', 'mainmenu2.dds', 'logo_corner.dds', 'logo_pp.tga',
    'gui1.dds', 'gui2.dds', 'gui3.dds', 'gui4.dds', 'gui_char.dds', 'gui_log.dds', 'gui_talk.dds',
    'global_map.dds', 'map_prodzone.dds', 'map_norcity.dds', 'map_aryantown.dds',
    'map_cannibals.dds', 'map_highland.dds', 'map_islelab.dds', 'map_shipcave.dds',
    'font800.dds', 'font1024.dds',
]
print('\n=== UI TEXTURES ===')
for t in targets:
    if t in eff:
        p, e = eff[t]
        data = pak_tool.read_entry_bytes(p, e)
        out_raw = os.path.join(out_ui, t)
        with open(out_raw, 'wb') as f:
            f.write(data)
        try:
            im = Image.open(out_raw)
            png_p = os.path.join(out_ui, os.path.splitext(t)[0] + '.png')
            im.save(png_p)
            print(f'  OK {t:<24} {im.size[0]}x{im.size[1]} {im.mode} (from {os.path.basename(p)})')
        except Exception as ex:
            print(f'  RAW {t:<24} {len(data)} B (PIL err: {ex})')
    else:
        print(f'  MISSING {t}')
