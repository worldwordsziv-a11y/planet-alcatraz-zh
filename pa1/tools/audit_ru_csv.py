import os, csv, io

root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'orig_ru', 'files')
csvs = sorted(fn for fn in os.listdir(root) if fn.lower().endswith('.csv'))
print(f'Total extracted RU CSVs: {len(csvs)}')

# Inspect r_*.csv specifically!
for fn in csvs:
    if fn.lower().startswith('r_'):
        p = os.path.join(root, fn)
        with open(p, 'rb') as f:
            txt = f.read().decode('cp1251', 'replace')
        lines = txt.splitlines()
        print(f'  {fn:<25} lines={len(lines):>4} hdr={lines[0][:90]!r}')
        if len(lines) > 1:
            print(f'     row1={lines[1][:110]!r}')

# Inspect all non-dialogue / non-cutscene CSVs
print('\n=== ALL CORE & SPECIAL CSV HEADERS ===')
groups = {}
for fn in csvs:
    p = os.path.join(root, fn)
    with open(p, 'rb') as f:
        txt = f.read().decode('cp1251', 'replace')
    lines = txt.splitlines()
    hdr = lines[0].strip() if lines else '<EMPTY>'
    groups.setdefault(hdr, []).append((fn, len(lines), len(txt)))

for hdr, lst in sorted(groups.items(), key=lambda x: -len(x[1])):
    tot_kb = sum(x[2] for x in lst) / 1024
    print(f'  [{len(lst):>3} files, {tot_kb:>7.1f} KB] {hdr[:95]} -> {[x[0] for x in lst[:6]]}')

# Inspect all 19 .efn files
print('\n=== ALL 19 RU .EFN FONTS ===')
import struct
for fn in sorted(f for f in os.listdir(root) if f.lower().endswith('.efn')):
    with open(os.path.join(root, fn), 'rb') as f:
        b = f.read()
    off = 4
    n1 = struct.unpack_from('<I', b, off)[0]; off += 4
    fname = b[off:off+n1].decode('ascii', 'ignore'); off += n1 + 1
    n2 = struct.unpack_from('<I', b, off)[0]; off += 4
    tname = b[off:off+n2].decode('ascii', 'ignore'); off += n2 + 1
    v0, v1, v2 = struct.unpack_from('<III', b, off)
    print(f'  {fn:<35} font={fname:<24} tex={tname:<15} hdr=({v0},{v1},{v2})')
