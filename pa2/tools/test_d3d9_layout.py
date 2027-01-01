"""Run the real d3d9 font and wrapping code in an offline i386 Windows process."""

import json
import os
import struct
import subprocess
from uuid import uuid4

from build_d3d9 import ROOT, WORK, ZIG


FONTS = (
    "verdana_18_0", "verdana_20_1", "verdana_26_0", "verdana_26_1",
    "franklin gothic medium_29_0",
)
SAMPLE = "60/60"


def efn_fixture(name):
    path = ROOT / "orig_ru" / "merged" / f"{name}.efn"
    data = path.read_bytes()
    if data[:4] != b"BMFN":
        raise ValueError(f"{path.name}: missing BMFN signature")
    offset = 4
    strings = []
    for _ in range(2):
        length, = struct.unpack_from("<I", data, offset)
        offset += 4
        strings.append(data[offset:offset + length].decode("ascii"))
        if data[offset + length] != 0:
            raise ValueError(f"{path.name}: unterminated EFN name")
        offset += length + 1
    bold, height, _ = struct.unpack_from("<III", data, offset)
    offset += 12
    if (len(data) != offset + 256 * 8 or bold not in (0, 1)
            or name != f"{strings[0].lower()}_{height}_{bold}"):
        raise ValueError(f"{path.name}: unexpected EFN layout or font metadata")
    # Each record starts with two uint16 atlas coordinates and a uint8 advance.
    widths = [data[offset + ord(char) * 8 + 4] for char in SAMPLE]
    return f'{{{json.dumps(name)}, {height}, {bold}, {int(name.startswith("franklin"))}, {sum(widths)}}}'


HARNESS = r'''
#include "sp2_zh_d3d9.c"

_Static_assert(sizeof(void*) == 4, "layout harness must be i386");

typedef struct {
    const char* name;
    int height, bold, franklin, width;
} Fixture;

static const Fixture fixtures[] = {
    @FIXTURES@
};

typedef struct {
    const char* text;
    uint32_t flags;
} WrapCase;

static const WrapCase cases[] = {
    {"{严厉地盯着刮刀}冒昧问一句，你那个当条子的哥们儿，你碰过他没有？把他也给弄“脏”了？", 0},
    {"{严厉地盯着刮刀}冒昧问一句，你那个当条子的哥们儿，你碰过他没有？把他也给弄“脏”了？", HIDE_BRACES},
    {"“脏”了？", 0},
    {"（测试）！", 0},
    {"《标题》", 0},
    {"甲““（（测试））””乙《《标题》》丙", 0},
    {"““““““““““““““““””””””””””””””””", 0},
    {"{{“（}}{测试}{{）”}}\t   {《标题》}   \t", HIDE_BRACES},
    {"{{}}{}{{{}}}", HIDE_BRACES},
};

static void check(BOOL condition, const char* operation, int slot, int detail) {
    if (condition) return;
    fprintf(stderr, "%s: %s (%d)\n", fixtures[slot].name, operation, detail);
    exit(1);
}

static void check_wrapping(int slot, const WrapCase* test, int width, BOOL strict) {
    WrappedLine lines[128];
    const unsigned char* cursor = (const unsigned char*)test->text;
    const unsigned char* end = cursor + strlen(test->text);
    int count = layout_text(slot, test->text, TRUE, width, TRUE, test->flags,
                            lines, ARRAY_COUNT(lines));
    if (width < 1) width = 1;
    check(count > 0 && count < (int)ARRAY_COUNT(lines), "wrap progress", slot, width);
    for (int i = 0; i < count; ++i) {
        const WrappedLine* line = &lines[i];
        check(cursor <= line->start && line->start <= line->end && line->end <= end &&
              (line->end > line->start || (count == 1 && cursor == end)),
              "wrap span", slot, width);
        while (cursor < line->start) {
            check(*cursor == ' ' || *cursor == '\t', "nonblank skipped", slot, width);
            ++cursor;
        }
        int measured = 0;
        while (cursor < line->end) {
            uint32_t cp = read_char(&cursor, TRUE);
            if (hidden_brace(cp, test->flags)) continue;
            measured += advance(slot, cp);
        }
        check(cursor == line->end && measured == line->width, "line width vs glyph advances", slot, width);
        if (strict && line->width > width) {
            fprintf(stderr, "Case %s, line %d: %.*s (%d px)\n", test->text, i,
                    (int)(line->end - line->start), line->start, line->width);
            check(FALSE, "line too wide", slot, width);
        }
    }
    while (cursor < end) {
        check(*cursor == ' ' || *cursor == '\t', "nonblank truncated", slot, width);
        ++cursor;
    }
}

static void check_quote_edge(int slot) {
    const char* text = "甲乙丙丁戊己庚辛“脏”了？";
    const char* quote = strstr(text, "“");
    int width = advance(slot, 0x201C);
    const unsigned char* p = (const unsigned char*)text;
    while (p < (const unsigned char*)quote) width += advance(slot, read_char(&p, TRUE));
    WrappedLine lines[16];
    int count = layout_text(slot, text, TRUE, width, TRUE, 0, lines, ARRAY_COUNT(lines));
    check(count == 2 && lines[0].end == (const unsigned char*)quote &&
          lines[1].start == (const unsigned char*)quote, "opening quote at right edge", slot, width);
}

static int check_baseline(int slot, int* min_top, int* min_bottom_gap) {
    const char* mixed = "生命值 60/60";
    const unsigned char* p = (const unsigned char*)mixed;
    FontSlot* fs = &g_fonts[slot];
    WrappedLine line;
    check(layout_text(slot, mixed, TRUE, 800, TRUE, 0, &line, 1) == 1 &&
          line.end == p + strlen(mixed), "mixed text stays on the same line", slot, 0);
    MAT2 matrix = {0};
    matrix.eM11.value = matrix.eM22.value = 1;
    int latin_min = INT_MAX, latin_max = INT_MIN, cjk_min = INT_MAX, cjk_max = INT_MIN;
    *min_top = *min_bottom_gap = INT_MAX;
    while (*p) {
        uint32_t cp = read_char(&p, TRUE);
        if (cp == ' ') continue;
        BOOL cjk = cp >= 0x2000;
        GlyphEntry* glyph = get_glyph(slot, cp, 0);
        HGDIOBJ old = SelectObject(g_mem_dc, cjk ? fs->hfont_cjk : fs->hfont_latin);
        GLYPHMETRICS metrics;
        DWORD size = GetGlyphOutlineW(g_mem_dc, cp, GGO_GRAY8_BITMAP, &metrics, 0, NULL, &matrix);
        SelectObject(g_mem_dc, old);
        check(glyph && size != GDI_ERROR && size > 0 && glyph->bmp_h == metrics.gmBlackBoxY &&
              glyph->bmp_w == metrics.gmBlackBoxX && glyph->advance == metrics.gmCellIncX,
              "glyph raster bounds and advance", slot, cp);
        int bottom_gap = fs->height - glyph->off_y - glyph->bmp_h;
        check(glyph->off_y >= 0 && bottom_gap >= 0, "vertical clipping", slot, cp);
        if (glyph->off_y < *min_top) *min_top = glyph->off_y;
        if (bottom_gap < *min_bottom_gap) *min_bottom_gap = bottom_gap;
        /* emit_glyph adds off_y to the shared line top. GDI origin.y is measured from baseline. */
        int baseline = glyph->off_y + metrics.gmptGlyphOrigin.y;
        int* low = cjk ? &cjk_min : &latin_min;
        int* high = cjk ? &cjk_max : &latin_max;
        if (baseline < *low) *low = baseline;
        if (baseline > *high) *high = baseline;
    }
    int difference = latin_max - cjk_min;
    if (cjk_max - latin_min > difference) difference = cjk_max - latin_min;
    check(difference <= 2, "Latin/CJK baseline difference", slot, difference);
    return difference;
}

int main(void) {
    int strict_scans = 0, narrow_scans = 0, tokens = 0;
    const char* unbroken[] = {"60/60", "100/100", "120/120", "999/999", "ASCII", "HP120"};
    for (int slot = 0; slot < (int)ARRAY_COUNT(fixtures); ++slot) {
        const Fixture* fixture = &fixtures[slot];
        FontSlot* fs = &g_fonts[slot];
        fs->height = fixture->height;
        fs->bold = fixture->bold;
        fs->is_franklin = fixture->franklin;
        init_gdi_font_slot(fs);
        check(g_mem_dc && fs->hfont_latin && fs->hfont_cjk, "initialize fonts", slot, 0);
        HGDIOBJ old = SelectObject(g_mem_dc, fs->hfont_latin);
        TEXTMETRICW metrics;
        check(GetTextMetricsW(g_mem_dc, &metrics) && metrics.tmHeight == fixture->height,
              "Latin cell height", slot, fixture->height);
        SelectObject(g_mem_dc, old);

        WrappedLine lines[32];
        int count = layout_text(slot, "60/60", TRUE, 800, TRUE, 0, lines, ARRAY_COUNT(lines));
        check(count == 1 && abs(lines[0].width - fixture->width) <= 2,
              "60/60 delta from EFN (px)", slot, lines[0].width - fixture->width);
        int min_top, min_bottom_gap;
        int baseline_diff = check_baseline(slot, &min_top, &min_bottom_gap);
        printf("%s: EFN=%d GDI=%d delta=%+d px; baseline delta=%d px; "
               "minimum ink clearance top=%d bottom=%d px\n",
               fixture->name, fixture->width, lines[0].width, lines[0].width - fixture->width,
               baseline_diff, min_top, min_bottom_gap);

        check_quote_edge(slot);
        for (unsigned test = 0; test < ARRAY_COUNT(cases); ++test) {
            for (int width = 0; width <= 800; ++width) {
                check_wrapping(slot, &cases[test], width, width >= 80);
                if (width >= 80) ++strict_scans;
                else ++narrow_scans;
            }
        }
        for (unsigned test = 0; test < ARRAY_COUNT(unbroken); ++test) {
            const char* value = unbroken[test];
            layout_text(slot, value, TRUE, 800, FALSE, 0, lines, ARRAY_COUNT(lines));
            int full_width = lines[0].width;
            for (int width = 1; width <= full_width; ++width) {
                count = layout_text(slot, value, TRUE, width, TRUE, 0, lines, ARRAY_COUNT(lines));
                check(count == 1 && lines[0].end == (const unsigned char*)value + strlen(value) &&
                      lines[0].width == full_width, value, slot, width);
                ++tokens;
            }
        }
        DeleteObject(fs->hfont_latin);
        DeleteObject(fs->hfont_cjk);
    }
    DeleteDC(g_mem_dc);
    printf("Wrap: %d scans at 80..800 px, 0 over-width lines; "
           "%d narrow scans, 0 stalls or truncation; 5 quote-edge checks\n", strict_scans, narrow_scans);
    printf("Unbroken tokens: %d checks, all exactly one line\n", tokens);
    return 0;
}
'''


def main():
    env = os.environ.copy()
    env["ZIG_LOCAL_CACHE_DIR"] = str(WORK / "zig-cache" / "local")
    env["ZIG_GLOBAL_CACHE_DIR"] = str(WORK / "zig-cache" / "global")
    stage = WORK / f"d3d9-layout-test-{uuid4().hex}"
    stage.mkdir(parents=True)
    source = stage / "layout_test.c"
    exe = source.with_suffix(".exe")
    try:
        fixtures = ",\n    ".join(efn_fixture(name) for name in FONTS)
        source.write_text(HARNESS.replace("@FIXTURES@", fixtures), encoding="utf-8")
        subprocess.run([
            str(ZIG), "cc", "-target", "x86-windows-gnu", "-std=c11", "-O2",
            "-Wall", "-Wextra", "-Werror", "-I", str(ROOT / "hook_d3d9"),
            str(source), "-lgdi32", "-luser32", "-o", str(exe),
        ], cwd=ROOT, env=env, check=True, timeout=120)
        subprocess.run([str(exe)], cwd=stage, check=True, timeout=30)
    finally:
        exe.with_suffix(".pdb").unlink(missing_ok=True)
        exe.unlink(missing_ok=True)
        source.unlink(missing_ok=True)
        stage.rmdir()


if __name__ == "__main__":
    main()
