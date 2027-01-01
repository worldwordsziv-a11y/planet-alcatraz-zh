/*
 * Planet Alcatraz (Санитары подземелий) — Chinese Localization CJK Renderer
 * Proxy d3d9.dll for Russian Steam build (Erasers.exe SHA256 a71f301a...)
 *
 * Architecture:
 *  - Leaves Erasers.exe 100% unmodified on disk (SteamStub intact).
 *  - Hooks IDirect3D9::CreateDevice -> IDirect3DDevice9::{CreateTexture,SetTexture,Reset}.
 *  - Hooks CBMFont::{Load, CalcRect, DrawStringSimple, DrawTextRect} in-memory once
 *    Erasers.exe enters Direct3DCreate9.
 *  - Decodes UTF-8 (with automatic CP1251 fallback for untranslated/engine strings).
 *  - Rasterizes crisp Simplified Chinese + Latin/Cyrillic glyphs via GDI GetGlyphOutlineW
 *    into a shared 2048x2048 D3DPOOL_MANAGED A8R8G8B8 atlas, swapped in during SetTexture.
 *  - Emits quads through the engine's own 2D immediate & batched renderers (100% exact
 *    Z-order, clipping, alpha blending, drop shadow, and {...} narration coloring).
 *  - Implements CJK character-level word-wrapping with line-start/end punctuation rules.
 */

#define WIN32_LEAN_AND_MEAN
#define CINTERFACE
#define COBJMACROS
#include <windows.h>
#include <d3d9.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <ctype.h>
#include "pa_zh_subs_gen.h"

/* ---------------- Engine Addresses (RU Steam Depot 289422) ---------------- */
#define VA_CBMFONT_CALCRECT       0x004C5580u
#define VA_CBMFONT_LOAD           0x004C5780u
#define VA_CBMFONT_PUSH_BATCH_V   0x004C5B10u
#define VA_CBMFONT_DRAW_SIMPLE    0x004C5EF0u
#define VA_CBMFONT_DRAW_RECT      0x004C6250u

#define VA_ENG_SET_TEXTURE        0x005A6DF0u
#define VA_ENG_SET_STATE1         0x005A6E90u
#define VA_ENG_SET_STATE2         0x005A84D0u
#define VA_ENG_SET_ALPHABLEND     0x005A6F30u
#define VA_ENG_SET_BLENDFUNC      0x005A6FD0u
#define VA_ENG_SET_COLOR          0x005A7AD0u
#define VA_ENG_BEGIN_DRAW         0x005A7D80u
#define VA_ENG_EMIT_UV            0x005A7A30u
#define VA_ENG_EMIT_XYZ           0x005A7860u
#define VA_ENG_END_DRAW           0x005A83A0u

#define VA_CLIP_RECT              0x007E0190u  /* RECT {left, top, right, bottom} */
#define VA_Z_DEPTH_INT            0x008E9D9Cu  /* int32 */
#define VA_Z_BIAS_FLT             0x0067CB68u  /* float */
#define VA_QUAD_COUNT             0x0090ADACu  /* int32 */

typedef void (__cdecl *PFN_EngSetTexture)(void* pRenderTex);
typedef void (__cdecl *PFN_SetInt)(int v);
typedef void (__cdecl *PFN_SetBlendFunc)(int src, int dst);
typedef void (__cdecl *PFN_SetColor)(const uint32_t* pColor);
typedef void (__cdecl *PFN_EmitUV)(float u, float v);
typedef void (__cdecl *PFN_EmitXYZ)(float x, float y, float z);
typedef void (__cdecl *PFN_EndDraw)(void);
typedef void (__thiscall *PFN_PushBatchVert)(void* pFont, float x, float y, float z);
typedef int  (__thiscall *PFN_LoadOrig)(void* pFont, const char* name, int size, int bold);

/* ---------------- Logging ---------------- */
static FILE* g_log = NULL;
static int g_logged_swap = 0;
static int g_logged_draws = 0;
static void log_msg(const char* fmt, ...) {
    if (!g_log) return;
    va_list ap;
    va_start(ap, fmt);
    vfprintf(g_log, fmt, ap);
    va_end(ap);
    fflush(g_log);
}

/* ---------------- CP1251 -> Unicode Table (0x80..0xFF) ---------------- */
static const uint16_t kCP1251[128] = {
    0x0402,0x0403,0x201A,0x0453,0x201E,0x2026,0x2020,0x2021,0x20AC,0x2030,0x0409,0x2039,0x040A,0x040C,0x040B,0x040F,
    0x0452,0x2018,0x2019,0x201C,0x201D,0x2022,0x2013,0x2014,0x0020,0x2122,0x0459,0x203A,0x045A,0x045C,0x045B,0x045F,
    0x00A0,0x040E,0x045E,0x0408,0x00A4,0x0490,0x00A6,0x00A7,0x0401,0x00A9,0x0404,0x00AB,0x00AC,0x00AD,0x00AE,0x0407,
    0x00B0,0x00B1,0x0406,0x0456,0x0491,0x00B5,0x00B6,0x00B7,0x0451,0x2116,0x0454,0x00BB,0x0458,0x0405,0x0455,0x0457,
    0x0410,0x0411,0x0412,0x0413,0x0414,0x0415,0x0416,0x0417,0x0418,0x0419,0x041A,0x041B,0x041C,0x041D,0x041E,0x041F,
    0x0420,0x0421,0x0422,0x0423,0x0424,0x0425,0x0426,0x0427,0x0428,0x0429,0x042A,0x042B,0x042C,0x042D,0x042E,0x042F,
    0x0430,0x0431,0x0432,0x0433,0x0434,0x0435,0x0436,0x0437,0x0438,0x0439,0x043A,0x043B,0x043C,0x043D,0x043E,0x043F,
    0x0440,0x0441,0x0442,0x0443,0x0444,0x0445,0x0446,0x0447,0x0448,0x0449,0x044A,0x044B,0x044C,0x044D,0x044E,0x044F
};

/* Smart UTF-8 decoder with automatic CP1251 fallback */
static uint32_t next_codepoint(const unsigned char** pp) {
    const unsigned char* s = *pp;
    unsigned char c0 = s[0];
    if (c0 == 0) return 0;
    if (c0 < 0x80) {
        *pp = s + 1;
        return c0;
    }
    /* Check valid 2-byte UTF-8 */
    if ((c0 & 0xE0) == 0xC0 && c0 >= 0xC2 && (s[1] & 0xC0) == 0x80) {
        uint32_t cp = ((uint32_t)(c0 & 0x1F) << 6) | (uint32_t)(s[1] & 0x3F);
        *pp = s + 2;
        return cp;
    }
    /* Check valid 3-byte UTF-8 (covers all CJK & fullwidth punctuation) */
    if ((c0 & 0xF0) == 0xE0 && (s[1] & 0xC0) == 0x80 && (s[2] & 0xC0) == 0x80) {
        uint32_t cp = ((uint32_t)(c0 & 0x0F) << 12) |
                      ((uint32_t)(s[1] & 0x3F) << 6) |
                      (uint32_t)(s[2] & 0x3F);
        if (cp >= 0x800 && !(cp >= 0xD800 && cp <= 0xDFFF)) {
            *pp = s + 3;
            return cp;
        }
    }
    /* Check valid 4-byte UTF-8 */
    if ((c0 & 0xF8) == 0xF0 && c0 <= 0xF4 &&
        (s[1] & 0xC0) == 0x80 && (s[2] & 0xC0) == 0x80 && (s[3] & 0xC0) == 0x80) {
        uint32_t cp = ((uint32_t)(c0 & 0x07) << 18) |
                      ((uint32_t)(s[1] & 0x3F) << 12) |
                      ((uint32_t)(s[2] & 0x3F) << 6) |
                      (uint32_t)(s[3] & 0x3F);
        if (cp >= 0x10000 && cp <= 0x10FFFF) {
            *pp = s + 4;
            return cp;
        }
    }
    /* Fallback: single-byte CP1251 */
    *pp = s + 1;
    return kCP1251[c0 - 0x80];
}

static int is_cjk_breakable(uint32_t cp) {
    if (cp >= 0x2E80 && cp <= 0x9FFF) return 1;
    if (cp >= 0xF900 && cp <= 0xFAFF) return 1;
    if (cp >= 0xFF00 && cp <= 0xFFEF) return 1;
    if (cp == 0x2014 || cp == 0x2026 || cp == 0x2018 || cp == 0x2019 ||
        cp == 0x201C || cp == 0x201D) return 1;
    return 0;
}

/* Line-start prohibited punctuation (行首禁则) */
static int is_no_line_start(uint32_t cp) {
    switch (cp) {
        case 0x3001: /* 、 */ case 0x3002: /* 。 */ case 0xFF0C: /* ， */
        case 0xFF0E: /* ． */ case 0xFF01: /* ！ */ case 0xFF1F: /* ？ */
        case 0xFF1A: /* ： */ case 0xFF1B: /* ； */ case 0xFF09: /* ） */
        case 0x300B: /* 》 */ case 0x3009: /* 〉 */ case 0x300D: /* 」 */
        case 0x300F: /* 』 */ case 0x3011: /* 】 */ case 0x2019: /* ’ */
        case 0x201D: /* ” */ case 0x2026: /* … */ case 0x2014: /* — */
        case 0x00B7: /* · */ case 0xFF5E: /* ～ */
        case ',': case '.': case '!': case '?': case ':': case ';': case ')': case ']': case '}':
            return 1;
        default:
            return 0;
    }
}

/* Line-end prohibited opening brackets (行尾禁则) */
static int is_no_line_end(uint32_t cp) {
    switch (cp) {
        case 0xFF08: /* （ */ case 0x300A: /* 《 */ case 0x3008: /* 〈 */
        case 0x300C: /* 「 */ case 0x300E: /* 『 */ case 0x3010: /* 【 */
        case 0x2018: /* ‘ */ case 0x201C: /* “ */
            return 1;
        default:
            return 0;
    }
}

/* ---------------- Font Registry & GDI/D3D9 Atlas ---------------- */
#define MAX_FONT_SLOTS   16
#define ATLAS_SIZE       2048
#define GLYPH_HASH_SIZE  16384
#define MAX_TRACKED_TEX  2048

typedef struct {
    void*    cbm_ptr;
    int      height;
    int      bold;
    int      ascent;
    int      is_franklin;
    HFONT    hfont_latin;
    HFONT    hfont_cjk;
    void*    orig_render_tex;
    IDirect3DTexture9* orig_d3d_tex;
} FontSlot;

typedef struct {
    uint32_t key;     /* ((slot_idx + 1) << 24) | (cp & 0xFFFFFF) */
    float    u0, v0, u1, v1;
    int16_t  off_x;
    int16_t  off_y;
    uint16_t bmp_w;
    uint16_t bmp_h;
    int16_t  advance;
    uint8_t  uploaded;
} GlyphEntry;

static FontSlot g_fonts[MAX_FONT_SLOTS];
static int g_num_fonts = 0;

static GlyphEntry g_glyphs[GLYPH_HASH_SIZE];
static int g_shelf_x = 1;
static int g_shelf_y = 1;
static int g_shelf_h = 0;

static HDC g_mem_dc = NULL;
static IDirect3DDevice9* g_device = NULL;
static IDirect3DDevice9* g_atlas_device = NULL;
static IDirect3DTexture9* g_atlas_tex = NULL;

/* Track created D3D9 textures and their owning device */
static IDirect3DTexture9* g_created_tex[MAX_TRACKED_TEX];
static IDirect3DDevice9*  g_created_tex_dev[MAX_TRACKED_TEX];
static int g_num_created_tex = 0;
static IDirect3DTexture9* g_font_orig_tex[32];
static int g_num_font_orig_tex = 0;

static CRITICAL_SECTION g_cs;

static int is_created_d3d_tex(void* ptr) {
    if (!ptr) return 0;
    for (int i = 0; i < g_num_created_tex; i++) {
        if ((void*)g_created_tex[i] == ptr) return 1;
    }
    return 0;
}

static IDirect3DDevice9* find_created_tex_device(void* ptr) {
    if (!ptr) return NULL;
    for (int i = g_num_created_tex - 1; i >= 0; i--) {
        if ((void*)g_created_tex[i] == ptr) return g_created_tex_dev[i];
    }
    return NULL;
}

static void register_font_orig_tex(IDirect3DTexture9* tex) {
    if (!tex) return;
    for (int i = 0; i < g_num_font_orig_tex; i++) {
        if (g_font_orig_tex[i] == tex) return;
    }
    if (g_num_font_orig_tex < 32) {
        g_font_orig_tex[g_num_font_orig_tex++] = tex;
        IDirect3DDevice9* owner = find_created_tex_device((void*)tex);
        log_msg("Registered original font D3D9 texture #%d: %p (dev=%p)\n", g_num_font_orig_tex, (void*)tex, (void*)owner);
        if (owner && owner != g_atlas_device) {
            g_device = owner;
            g_atlas_tex = NULL;
            g_atlas_device = NULL;
            memset(g_glyphs, 0, sizeof(g_glyphs));
            g_shelf_x = 1; g_shelf_y = 1; g_shelf_h = 0;
        }
    }
}

static int is_font_orig_tex(IDirect3DTexture9* tex) {
    if (!tex) return 0;
    for (int i = 0; i < g_num_font_orig_tex; i++) {
        if (g_font_orig_tex[i] == tex) return 1;
    }
    return 0;
}

static void ensure_atlas(void) {
    if ((g_atlas_tex && g_atlas_device == g_device) || !g_device) return;
    g_atlas_tex = NULL;
    g_atlas_device = NULL;
    HRESULT hr = IDirect3DDevice9_CreateTexture(
        g_device, ATLAS_SIZE, ATLAS_SIZE, 1, 0,
        D3DFMT_A8R8G8B8, D3DPOOL_MANAGED, &g_atlas_tex, NULL);
    if (SUCCEEDED(hr) && g_atlas_tex) {
        g_atlas_device = g_device;
        D3DLOCKED_RECT lr;
        if (SUCCEEDED(IDirect3DTexture9_LockRect(g_atlas_tex, 0, &lr, NULL, 0))) {
            for (int y = 0; y < ATLAS_SIZE; y++) {
                memset((uint8_t*)lr.pBits + y * lr.Pitch, 0, ATLAS_SIZE * 4);
            }
            IDirect3DTexture9_UnlockRect(g_atlas_tex, 0);
        }
        log_msg("Created 2048x2048 D3DPOOL_MANAGED CJK atlas: %p (dev=%p)\n", (void*)g_atlas_tex, (void*)g_atlas_device);
    } else {
        log_msg("ERROR: Failed to create CJK atlas hr=0x%08lX\n", (unsigned long)hr);
    }
}

static void reset_atlas_cache(void) {
    memset(g_glyphs, 0, sizeof(g_glyphs));
    g_shelf_x = 1;
    g_shelf_y = 1;
    g_shelf_h = 0;
    if (g_atlas_tex) {
        D3DLOCKED_RECT lr;
        if (SUCCEEDED(IDirect3DTexture9_LockRect(g_atlas_tex, 0, &lr, NULL, 0))) {
            for (int y = 0; y < ATLAS_SIZE; y++) {
                memset((uint8_t*)lr.pBits + y * lr.Pitch, 0, ATLAS_SIZE * 4);
            }
            IDirect3DTexture9_UnlockRect(g_atlas_tex, 0);
        }
    }
}

static void init_gdi_font_slot(FontSlot* fs) {
    if (!g_mem_dc) {
        g_mem_dc = CreateCompatibleDC(NULL);
    }
    if (fs->hfont_latin) { DeleteObject(fs->hfont_latin); fs->hfont_latin = NULL; }
    if (fs->hfont_cjk)   { DeleteObject(fs->hfont_cjk);   fs->hfont_cjk = NULL; }

    int h = fs->height;
    if (h < 8) h = 12;
    int weight = fs->bold ? FW_BOLD : FW_NORMAL;

    /* Latin / Cyrillic font matching original face, sized to keep clean bottom clearance */
    int latin_px = (h * 84) / 100;
    if (latin_px > h - 2) latin_px = h - 2;
    if (latin_px < 8) latin_px = 8;
    fs->hfont_latin = CreateFontW(
        -latin_px, 0, 0, 0, weight, FALSE, FALSE, FALSE,
        DEFAULT_CHARSET, OUT_TT_PRECIS, CLIP_DEFAULT_PRECIS,
        ANTIALIASED_QUALITY, DEFAULT_PITCH | FF_SWISS,
        fs->is_franklin ? L"Franklin Gothic Medium" : L"Verdana");

    /* Simplified Chinese font: Microsoft YaHei sized cleanly inside [0, h - 2] */
    int cjk_px = (h * 86) / 100;
    if (cjk_px > h - 2) cjk_px = h - 2;
    if (cjk_px < 10) cjk_px = 10;
    fs->hfont_cjk = CreateFontW(
        -cjk_px, 0, 0, 0, fs->bold ? FW_SEMIBOLD : FW_NORMAL, FALSE, FALSE, FALSE,
        GB2312_CHARSET, OUT_TT_PRECIS, CLIP_DEFAULT_PRECIS,
        ANTIALIASED_QUALITY, DEFAULT_PITCH | FF_SWISS,
        L"Microsoft YaHei");

    /* True baseline inside [0, h] (avoids YaHei's large tmInternalLeading pushing glyphs down onto HP bars) */
    fs->ascent = (h * 74 + 50) / 100;
}

static int find_or_register_font(void* cbm_ptr) {
    for (int i = 0; i < g_num_fonts; i++) {
        if (g_fonts[i].cbm_ptr == cbm_ptr) return i;
    }
    if (g_num_fonts >= MAX_FONT_SLOTS) return 0;
    int idx = g_num_fonts++;
    FontSlot* fs = &g_fonts[idx];
    memset(fs, 0, sizeof(*fs));
    fs->cbm_ptr = cbm_ptr;
    fs->bold    = *(int32_t*)((char*)cbm_ptr + 0x804);
    fs->height  = *(int32_t*)((char*)cbm_ptr + 0x808);
    if (fs->height <= 0 || fs->height > 64) fs->height = 14;
    const char* fname = (const char*)cbm_ptr + 0x810;
    fs->is_franklin = (fname[0] == 'F' || fname[0] == 'f') ? 1 : 0;
    init_gdi_font_slot(fs);
    return idx;
}

static GlyphEntry* get_glyph(int slot_idx, uint32_t cp, int need_upload) {
    if (cp > 0xFFFF) cp = '?';
    uint32_t key = ((uint32_t)(slot_idx + 1) << 24) | (cp & 0xFFFFFFu);
    uint32_t h = (key * 2654435761u) & (GLYPH_HASH_SIZE - 1);

    GlyphEntry* e = NULL;
    for (int probe = 0; probe < 128; probe++) {
        uint32_t idx = (h + probe) & (GLYPH_HASH_SIZE - 1);
        GlyphEntry* cand = &g_glyphs[idx];
        if (cand->key == key) {
            if (!need_upload || cand->uploaded) return cand;
            e = cand;
            break;
        }
        if (cand->key == 0) {
            cand->key = key;
            e = cand;
            break;
        }
    }
    if (!e) {
        reset_atlas_cache();
        e = &g_glyphs[h];
        e->key = key;
    }

    {
        FontSlot* fs = &g_fonts[slot_idx];
        if (!g_mem_dc) g_mem_dc = CreateCompatibleDC(NULL);
        HFONT use_font = (cp >= 0x2000) ? fs->hfont_cjk : fs->hfont_latin;
        HGDIOBJ old = SelectObject(g_mem_dc, use_font);

        MAT2 mat;
        memset(&mat, 0, sizeof(mat));
        mat.eM11.value = 1;
        mat.eM22.value = 1;

        GLYPHMETRICS gm;
        memset(&gm, 0, sizeof(gm));
        DWORD bufsz = GetGlyphOutlineW(g_mem_dc, (UINT)cp, GGO_GRAY8_BITMAP, &gm, 0, NULL, &mat);
        if (bufsz == GDI_ERROR) {
            /* Fallback to CJK font if Latin font lacked this codepoint */
            SelectObject(g_mem_dc, fs->hfont_cjk);
            bufsz = GetGlyphOutlineW(g_mem_dc, (UINT)cp, GGO_GRAY8_BITMAP, &gm, 0, NULL, &mat);
        }

        if (bufsz == GDI_ERROR) {
            /* Space or non-renderable glyph */
            SIZE sz;
            WCHAR wch = (WCHAR)cp;
            if (GetTextExtentPoint32W(g_mem_dc, &wch, 1, &sz)) {
                e->advance = (int16_t)sz.cx;
            } else {
                e->advance = (int16_t)(fs->height / 2);
            }
            e->bmp_w = 0;
            e->bmp_h = 0;
            e->uploaded = 1;
            SelectObject(g_mem_dc, old);
            return e;
        }

        e->advance = (int16_t)gm.gmCellIncX;
        e->bmp_w   = (uint16_t)gm.gmBlackBoxX;
        e->bmp_h   = (uint16_t)gm.gmBlackBoxY;
        e->off_x   = (int16_t)gm.gmptGlyphOrigin.x;
        /* Position glyph strictly inside [0, fs->height - 2] (CJK) / [0, fs->height - 1] (Latin) */
        int y_off = fs->ascent - gm.gmptGlyphOrigin.y;
        int max_bottom = (cp >= 0x2000) ? (fs->height - 2) : (fs->height - 1);
        if (max_bottom < 8) max_bottom = fs->height;
        if (y_off + (int)e->bmp_h > max_bottom) {
            y_off = max_bottom - (int)e->bmp_h;
        }
        if (y_off < 0) y_off = 0;
        e->off_y = (int16_t)y_off;

        if (!need_upload || bufsz == 0 || e->bmp_w == 0 || e->bmp_h == 0) {
            if (bufsz == 0 || e->bmp_w == 0 || e->bmp_h == 0) e->uploaded = 1;
            SelectObject(g_mem_dc, old);
            return e;
        }

        ensure_atlas();
        if (!g_atlas_tex) {
            SelectObject(g_mem_dc, old);
            return e;
        }

        /* Shelf allocate in 2048x2048 atlas */
        int need_w = (int)e->bmp_w + 2;
        int need_h = (int)e->bmp_h + 2;
        if (g_shelf_x + need_w >= ATLAS_SIZE) {
            g_shelf_x = 1;
            g_shelf_y += g_shelf_h + 1;
            g_shelf_h = 0;
        }
        if (g_shelf_y + need_h >= ATLAS_SIZE) {
            SelectObject(g_mem_dc, old);
            reset_atlas_cache();
            return get_glyph(slot_idx, cp, 1);
        }
        int ax = g_shelf_x;
        int ay = g_shelf_y;
        g_shelf_x += need_w;
        if (need_h > g_shelf_h) g_shelf_h = need_h;

        uint8_t stack_buf[4096];
        uint8_t* raw = (bufsz <= sizeof(stack_buf)) ? stack_buf : (uint8_t*)malloc(bufsz);
        if (raw) {
            DWORD r2 = GetGlyphOutlineW(g_mem_dc, (UINT)cp, GGO_GRAY8_BITMAP, &gm, bufsz, raw, &mat);
            if (r2 != GDI_ERROR) {
                int src_pitch = ((int)e->bmp_w + 3) & ~3;
                RECT lock_rc = { ax, ay, ax + (int)e->bmp_w, ay + (int)e->bmp_h };
                D3DLOCKED_RECT lr;
                if (SUCCEEDED(IDirect3DTexture9_LockRect(g_atlas_tex, 0, &lr, &lock_rc, 0))) {
                    for (int y = 0; y < (int)e->bmp_h; y++) {
                        uint32_t* dst = (uint32_t*)((uint8_t*)lr.pBits + y * lr.Pitch);
                        const uint8_t* src = raw + y * src_pitch;
                        for (int x = 0; x < (int)e->bmp_w; x++) {
                            uint32_t g = src[x];
                            uint32_t a = (g >= 64) ? 255u : (g * 255u + 32u) / 64u;
                            dst[x] = (a << 24) | 0x00FFFFFFu;
                        }
                    }
                    IDirect3DTexture9_UnlockRect(g_atlas_tex, 0);
                    e->u0 = (float)ax / (float)ATLAS_SIZE;
                    e->v0 = (float)ay / (float)ATLAS_SIZE;
                    e->u1 = (float)(ax + (int)e->bmp_w) / (float)ATLAS_SIZE;
                    e->v1 = (float)(ay + (int)e->bmp_h) / (float)ATLAS_SIZE;
                    e->uploaded = 1;
                }
            }
            if (raw != stack_buf) free(raw);
        }

        SelectObject(g_mem_dc, old);
        return e;
    }
}

/* ---------------- Low-Level Clipped Quad Emitter ---------------- */
static void emit_glyph_quad(void* pFont, int slot_idx, int pen_x, int pen_y, uint32_t cp) {
    if (cp <= 0x20) return;
    GlyphEntry* g = get_glyph(slot_idx, cp, 1);
    if (!g || !g->uploaded || g->bmp_w == 0 || g->bmp_h == 0) return;

    int x0 = pen_x + g->off_x;
    int y0 = pen_y + g->off_y;
    int x1 = x0 + g->bmp_w;
    int y1 = y0 + g->bmp_h;

    const RECT* clip = (const RECT*)VA_CLIP_RECT;
    if (x0 >= clip->right || y0 >= clip->bottom || x1 <= clip->left || y1 <= clip->top) {
        return;
    }

    float u0 = g->u0, v0 = g->v0, u1 = g->u1, v1 = g->v1;
    float du_dx = (u1 - u0) / (float)(x1 - x0);
    float dv_dy = (v1 - v0) / (float)(y1 - y0);

    if (x0 < clip->left)   { u0 += (float)(clip->left - x0) * du_dx;   x0 = clip->left; }
    if (y0 < clip->top)    { v0 += (float)(clip->top - y0) * dv_dy;    y0 = clip->top; }
    if (x1 > clip->right)  { u1 -= (float)(x1 - clip->right) * du_dx;  x1 = clip->right; }
    if (y1 > clip->bottom) { v1 -= (float)(y1 - clip->bottom) * dv_dy; y1 = clip->bottom; }

    float fx0 = (float)x0, fy0 = (float)y0;
    float fx1 = (float)x1, fy1 = (float)y1;
    float fz  = (float)(*(int32_t*)VA_Z_DEPTH_INT) - *(float*)VA_Z_BIAS_FLT;

    int32_t batch_mode = *(int32_t*)((char*)pFont + 0xA1C);
    int32_t* pQuadCnt  = (int32_t*)VA_QUAD_COUNT;

    if (batch_mode) {
        PFN_PushBatchVert pushV = (PFN_PushBatchVert)VA_CBMFONT_PUSH_BATCH_V;
        float* pu = (float*)((char*)pFont + 0xA3C);
        float* pv = (float*)((char*)pFont + 0xA40);

        *pu = u0; *pv = v1; pushV(pFont, fx0, fy1, fz);
        *pu = u0; *pv = v0; pushV(pFont, fx0, fy0, fz);
        *pu = u1; *pv = v0; pushV(pFont, fx1, fy0, fz);

        *pu = u1; *pv = v0; pushV(pFont, fx1, fy0, fz);
        *pu = u1; *pv = v1; pushV(pFont, fx1, fy1, fz);
        *pu = u0; *pv = v1; pushV(pFont, fx0, fy1, fz);
        (*pQuadCnt)++;
    } else {
        PFN_EndDraw  endDraw   = (PFN_EndDraw)VA_ENG_END_DRAW;
        PFN_SetInt   beginDraw = (PFN_SetInt)VA_ENG_BEGIN_DRAW;
        PFN_EmitUV   emitUV    = (PFN_EmitUV)VA_ENG_EMIT_UV;
        PFN_EmitXYZ  emitXYZ   = (PFN_EmitXYZ)VA_ENG_EMIT_XYZ;

        if (*pQuadCnt >= 0x2AA) {
            endDraw();
            beginDraw(4);
            *pQuadCnt = 0;
        }
        emitUV(u0, v1); emitXYZ(fx0, fy1, fz);
        emitUV(u0, v0); emitXYZ(fx0, fy0, fz);
        emitUV(u1, v0); emitXYZ(fx1, fy0, fz);

        emitUV(u1, v0); emitXYZ(fx1, fy0, fz);
        emitUV(u1, v1); emitXYZ(fx1, fy1, fz);
        emitUV(u0, v1); emitXYZ(fx0, fy1, fz);
        (*pQuadCnt)++;
    }
}

/* ---------------- Shared UTF-8/CJK Line Wrapper ---------------- */
typedef struct {
    const unsigned char* start;
    const unsigned char* end;
    int width;
    int hard_break;
} WrappedLine;

#define MAX_WRAP_LINES 512

static int char_advance(int slot_idx, uint32_t cp) {
    if (cp == '\r' || cp == '\n') return 0;
    if (cp == '\t') {
        GlyphEntry* sp = get_glyph(slot_idx, ' ', 0);
        return sp ? sp->advance * 4 : 16;
    }
    GlyphEntry* g = get_glyph(slot_idx, cp, 0);
    return g ? (int)g->advance : 8;
}

static int layout_text(int slot_idx, const char* text, int max_w, int word_wrap,
                       WrappedLine* out_lines, int max_lines) {
    if (!text) return 0;
    if (max_w < 16) max_w = 16;

    const unsigned char* p = (const unsigned char*)text;
    int nlines = 0;

    while (nlines < max_lines) {
        const unsigned char* line_start = p;
        const unsigned char* last_break = NULL;
        int last_break_w = 0;
        int cur_w = 0;
        uint32_t prev_cp = 0;
        const unsigned char* prev_pos = p;
        int prev_w = 0;

        while (*p) {
            const unsigned char* cp_start = p;
            uint32_t cp = next_codepoint(&p);

            if (cp == '\r') continue;
            if (cp == '\n') {
                out_lines[nlines].start = line_start;
                out_lines[nlines].end   = cp_start;
                out_lines[nlines].width = cur_w;
                out_lines[nlines].hard_break = 1;
                nlines++;
                goto next_line;
            }

            int adv = char_advance(slot_idx, cp);

            /* Record safe wrap opportunity BEFORE adding current char */
            if (word_wrap && cp_start > line_start) {
                int can_break_before = 0;
                if (prev_cp == ' ' || prev_cp == '\t') {
                    can_break_before = 1;
                } else if (is_cjk_breakable(cp) || is_cjk_breakable(prev_cp)) {
                    if (!is_no_line_start(cp) && !is_no_line_end(prev_cp)) {
                        can_break_before = 1;
                    }
                }
                if (can_break_before) {
                    last_break = cp_start;
                    last_break_w = cur_w;
                }
            }

            if (word_wrap && cur_w + adv > max_w && cp_start > line_start) {
                /* Strict no-overflow: never push punctuation past max_w; pull prev char + punct to next line via last_break */
                if (last_break && last_break > line_start) {
                    /* Trim trailing ASCII space width from visual alignment */
                    out_lines[nlines].start = line_start;
                    out_lines[nlines].end   = last_break;
                    out_lines[nlines].width = last_break_w;
                    out_lines[nlines].hard_break = 0;
                    nlines++;
                    p = last_break;
                    while (*p == ' ') p++;
                    goto next_line;
                } else {
                    /* Forced mid-word break */
                    out_lines[nlines].start = line_start;
                    out_lines[nlines].end   = cp_start;
                    out_lines[nlines].width = cur_w;
                    out_lines[nlines].hard_break = 0;
                    nlines++;
                    p = cp_start;
                    goto next_line;
                }
            }

            prev_pos = cp_start;
            prev_w   = cur_w;
            prev_cp  = cp;
            cur_w   += adv;
        }

        /* End of string */
        out_lines[nlines].start = line_start;
        out_lines[nlines].end   = p;
        out_lines[nlines].width = cur_w;
        out_lines[nlines].hard_break = 1;
        nlines++;
        break;
next_line:
        (void)prev_pos; (void)prev_w;
        if (!*p && out_lines[nlines - 1].hard_break) {
            /* Trailing newline creates an empty line just like original CalcRect */
            if (nlines < max_lines) {
                out_lines[nlines].start = p;
                out_lines[nlines].end   = p;
                out_lines[nlines].width = 0;
                out_lines[nlines].hard_break = 1;
                nlines++;
            }
            break;
        }
    }
    return nlines;
}

/* ---------------- Hooked CBMFont Methods ---------------- */

static PFN_LoadOrig g_orig_load = NULL;
static uint8_t g_load_trampoline[32];

static int __fastcall Hook_CBMFont_Load(void* pFont, void* edx, const char* name, int size, int bold) {
    (void)edx;
    int ret = g_orig_load(pFont, name, size, bold);
    if (ret) {
        EnterCriticalSection(&g_cs);
        int idx = find_or_register_font(pFont);
        FontSlot* fs = &g_fonts[idx];
        int old_h = fs->height;
        fs->bold   = *(int32_t*)((char*)pFont + 0x804);
        fs->height = *(int32_t*)((char*)pFont + 0x808);
        if (fs->height <= 0 || fs->height > 64) fs->height = size > 0 ? size : 14;
        if (old_h > 0 && old_h != fs->height) {
            reset_atlas_cache();
        }
        const char* fname = (const char*)pFont + 0x810;
        fs->is_franklin = (fname[0] == 'F' || fname[0] == 'f') ? 1 : 0;
        init_gdi_font_slot(fs);

        void* pRenderTex = *(void**)((char*)pFont + 0xA10);
        fs->orig_render_tex = pRenderTex;
        if (pRenderTex) {
            /* Scan RenderTexture_c dwords to locate its IDirect3DTexture9* member */
            void** dwords = (void**)pRenderTex;
            for (int k = 0; k < 24; k++) {
                if (is_created_d3d_tex(dwords[k])) {
                    fs->orig_d3d_tex = (IDirect3DTexture9*)dwords[k];
                    register_font_orig_tex(fs->orig_d3d_tex);
                    log_msg("CBMFont::Load slot=%d ptr=%p name='%s' size=%d bold=%d h=%d RenderTex=%p D3DTex=%p (+0x%X)\n",
                            idx, pFont, fname, size, bold, fs->height, pRenderTex, (void*)fs->orig_d3d_tex, k * 4);
                    break;
                }
            }
        }
        LeaveCriticalSection(&g_cs);
    }
    return ret;
}

static void __fastcall Hook_CBMFont_CalcRect(void* pFont, void* edx, RECT* rc, const char* text, uint32_t flags) {
    (void)edx;
    if (!rc) return;
    EnterCriticalSection(&g_cs);
    int slot = find_or_register_font(pFont);
    int line_h = *(int32_t*)((char*)pFont + 0x808);
    if (line_h <= 0) line_h = g_fonts[slot].height;

    int box_w = rc->right - rc->left;
    int word_wrap = (flags & 0x10) ? 1 : 0;

    WrappedLine lines[MAX_WRAP_LINES];
    int nlines = layout_text(slot, text ? text : "", word_wrap ? box_w : 1000000, word_wrap, lines, MAX_WRAP_LINES);
    if (nlines < 1) nlines = 1;

    int max_w = 0;
    for (int i = 0; i < nlines; i++) {
        if (lines[i].width > max_w) max_w = lines[i].width;
    }
    int total_h = nlines * line_h;

    /* Horizontal rect adjustment matching original 0x004C5699..0x004C56E9 */
    if (flags & 0x02) {
        if (rc->right - rc->left < max_w) rc->left = rc->right - max_w;
    } else if (flags & 0x01) {
        int mid = (rc->left + rc->right) / 2;
        rc->left  = mid - max_w / 2;
        rc->right = rc->left + max_w;
    } else {
        if (!(flags & 0x4000) || max_w > rc->right - rc->left) {
            rc->right = rc->left + max_w;
        }
    }

    /* Vertical rect adjustment matching original 0x004C56E9..0x004C5742 */
    if (flags & 0x08) {
        rc->top = rc->bottom - total_h;
    } else if (flags & 0x04) {
        int mid = (rc->top + rc->bottom) / 2;
        rc->top    = mid - total_h / 2;
        rc->bottom = rc->top + total_h;
    } else {
        rc->bottom = rc->top + total_h;
    }

    LeaveCriticalSection(&g_cs);
}

static void draw_span_utf8(void* pFont, int slot, int x, int y,
                           const unsigned char* s, const unsigned char* end,
                           uint32_t color, uint32_t braceColor, int* in_brace) {
    int32_t batch_mode = *(int32_t*)((char*)pFont + 0xA1C);
    PFN_SetColor setColor = (PFN_SetColor)VA_ENG_SET_COLOR;

    int pen_x = x;
    while (s < end && *s) {
        uint32_t cp = next_codepoint(&s);
        if (cp == '\r' || cp == '\n') continue;

        if (braceColor && cp == '{') {
            *in_brace = 1;
            if (batch_mode) *(uint32_t*)((char*)pFont + 0xA38) = braceColor;
            else            setColor(&braceColor);
        }

        if (cp > 0x20) {
            emit_glyph_quad(pFont, slot, pen_x, y, cp);
        }
        pen_x += char_advance(slot, cp);

        if (braceColor && cp == '}') {
            *in_brace = 0;
            if (batch_mode) *(uint32_t*)((char*)pFont + 0xA38) = color;
            else            setColor(&color);
        }
    }
}

static void __fastcall Hook_CBMFont_DrawStringSimple(
    void* pFont, void* edx,
    int x, int y, uint32_t color, const char* text,
    uint32_t flags, uint32_t shadowColor, uint32_t braceColor)
{
    (void)edx;
    if (!text || !text[0]) return;

    RECT tmp = { x, y, x, y };
    if (flags & 0x400) {
        Hook_CBMFont_CalcRect(pFont, NULL, &tmp, text, flags & ~0x10u);
        x = tmp.left;
        y = tmp.top;
    }

    if (shadowColor) {
        Hook_CBMFont_DrawStringSimple(pFont, NULL, x + 1, y + 1, shadowColor, text, flags & ~0x400u, 0, 0);
    }

    EnterCriticalSection(&g_cs);
    int slot = find_or_register_font(pFont);
    int line_h = *(int32_t*)((char*)pFont + 0x808);
    if (line_h <= 0) line_h = g_fonts[slot].height;

    int32_t batch_mode = *(int32_t*)((char*)pFont + 0xA1C);
    if (!batch_mode) {
        ((PFN_EngSetTexture)VA_ENG_SET_TEXTURE)(*(void**)((char*)pFont + 0xA10));
        ((PFN_SetColor)VA_ENG_SET_COLOR)(&color);
        ((PFN_SetInt)VA_ENG_BEGIN_DRAW)(4);
    } else {
        *(uint32_t*)((char*)pFont + 0xA38) = color;
    }
    *(int32_t*)VA_QUAD_COUNT = 0;

    if (g_log && g_logged_draws < 15) {
        g_logged_draws++;
        log_msg("DrawSimple#%d slot=%d (%d,%d) batch=%d text='%.60s'\n", g_logged_draws, slot, x, y, batch_mode, text);
    }
    int in_brace = 0;
    const unsigned char* s = (const unsigned char*)text;
    const unsigned char* end = s + strlen(text);
    draw_span_utf8(pFont, slot, x, y, s, end, color, braceColor, &in_brace);

    if (!batch_mode) {
        ((PFN_EndDraw)VA_ENG_END_DRAW)();
    } else {
        if (!(flags & 0x400)) {
            int w = 0;
            const unsigned char* q = s;
            while (*q) w += char_advance(slot, next_codepoint(&q));
            tmp.left = x; tmp.top = y; tmp.right = x + w; tmp.bottom = y + line_h;
        }
        RECT* batch_rc = (RECT*)((char*)pFont + 0xA44);
        UnionRect(batch_rc, batch_rc, &tmp);
    }
    LeaveCriticalSection(&g_cs);
}

static void __fastcall Hook_CBMFont_DrawTextRect(
    void* pFont, void* edx,
    RECT* rc, uint32_t color, const char* text,
    uint32_t flags, uint32_t shadowColor, uint32_t braceColor)
{
    (void)edx;
    if (!rc || !text || !text[0]) return;

    int orig_box_w = rc->right - rc->left;

    if (flags & 0x400) {
        Hook_CBMFont_CalcRect(pFont, NULL, rc, text, flags | 0x10u);
    }

    if (shadowColor) {
        OffsetRect(rc, 1, 1);
        Hook_CBMFont_DrawTextRect(pFont, NULL, rc, shadowColor, text, flags & ~0x400u, 0, 0);
        OffsetRect(rc, -1, -1);
    }

    EnterCriticalSection(&g_cs);
    int slot = find_or_register_font(pFont);
    int line_h = *(int32_t*)((char*)pFont + 0x808);
    if (line_h <= 0) line_h = g_fonts[slot].height;

    int box_w = rc->right - rc->left;
    int wrap_w = (orig_box_w > 16 && orig_box_w < box_w) ? orig_box_w : box_w;
    WrappedLine lines[MAX_WRAP_LINES];
    int nlines = layout_text(slot, text, wrap_w, 1, lines, MAX_WRAP_LINES);

    int32_t batch_mode = *(int32_t*)((char*)pFont + 0xA1C);
    if (!batch_mode) {
        ((PFN_EngSetTexture)VA_ENG_SET_TEXTURE)(*(void**)((char*)pFont + 0xA10));
        ((PFN_SetInt)VA_ENG_SET_STATE1)(2);
        ((PFN_SetInt)VA_ENG_SET_STATE2)(0);
        ((PFN_SetInt)VA_ENG_SET_ALPHABLEND)(1);
        ((PFN_SetBlendFunc)VA_ENG_SET_BLENDFUNC)(5, 6);
        ((PFN_SetColor)VA_ENG_SET_COLOR)(&color);
        ((PFN_SetInt)VA_ENG_BEGIN_DRAW)(4);
    } else {
        *(uint32_t*)((char*)pFont + 0xA38) = color;
    }
    *(int32_t*)VA_QUAD_COUNT = 0;

    if (g_log && g_logged_draws < 15) {
        g_logged_draws++;
        log_msg("DrawRect#%d slot=%d (%ld,%ld-%ld,%ld) batch=%d text='%.60s'\n", g_logged_draws, slot, rc->left, rc->top, rc->right, rc->bottom, batch_mode, text);
    }
    int in_brace = 0;
    int cur_y = rc->top;
    for (int i = 0; i < nlines; i++) {
        int lx = rc->left;
        if (flags & 0x02) {
            lx = rc->right - lines[i].width;
        } else if (flags & 0x01) {
            lx = rc->left + (box_w - lines[i].width) / 2;
        }
        /* Restore active color for continuation of {...} across lines */
        uint32_t line_col = (in_brace && braceColor) ? braceColor : color;
        if (batch_mode) *(uint32_t*)((char*)pFont + 0xA38) = line_col;
        else            ((PFN_SetColor)VA_ENG_SET_COLOR)(&line_col);

        draw_span_utf8(pFont, slot, lx, cur_y, lines[i].start, lines[i].end, color, braceColor, &in_brace);
        cur_y += line_h;
    }

    if (!batch_mode) {
        ((PFN_EndDraw)VA_ENG_END_DRAW)();
    } else {
        RECT* batch_rc = (RECT*)((char*)pFont + 0xA44);
        UnionRect(batch_rc, batch_rc, rc);
    }
    LeaveCriticalSection(&g_cs);
}

/* ---------------- Inline x86 Patching Helper ---------------- */
static void patch_jmp(uint32_t addr, void* target) {
    DWORD old_prot = 0;
    VirtualProtect((void*)addr, 16, PAGE_EXECUTE_READWRITE, &old_prot);
    uint8_t* p = (uint8_t*)addr;
    int32_t rel = (int32_t)((uintptr_t)target - (addr + 5));
    p[0] = 0xE9;
    memcpy(p + 1, &rel, 4);
    VirtualProtect((void*)addr, 16, old_prot, &old_prot);
    FlushInstructionCache(GetCurrentProcess(), (void*)addr, 16);
}

static volatile LONG g_hooks_installed = 0;

static void install_engine_hooks(void) {
    if (InterlockedExchange(&g_hooks_installed, 1) != 0) return;

    /* Verify Russian Steam Erasers.exe prologue bytes before patching */
    const uint8_t* pLoad = (const uint8_t*)VA_CBMFONT_LOAD;
    if (pLoad[0] != 0x81 || pLoad[1] != 0xEC || pLoad[2] != 0x08 || pLoad[3] != 0x01) {
        log_msg("ERROR: Unexpected Erasers.exe bytes at CBMFont::Load (0x%08X): %02X %02X %02X %02X. Aborting hooks.\n",
                VA_CBMFONT_LOAD, pLoad[0], pLoad[1], pLoad[2], pLoad[3]);
        return;
    }

    /* Build 6-byte trampoline for CBMFont::Load (sub esp, 0x108; jmp +6) */
    DWORD old_prot = 0;
    VirtualProtect(g_load_trampoline, sizeof(g_load_trampoline), PAGE_EXECUTE_READWRITE, &old_prot);
    memcpy(g_load_trampoline, pLoad, 6);
    g_load_trampoline[6] = 0xE9;
    int32_t back_rel = (int32_t)((VA_CBMFONT_LOAD + 6) - ((uintptr_t)g_load_trampoline + 11));
    memcpy(g_load_trampoline + 7, &back_rel, 4);
    FlushInstructionCache(GetCurrentProcess(), g_load_trampoline, sizeof(g_load_trampoline));
    g_orig_load = (PFN_LoadOrig)(void*)g_load_trampoline;

    patch_jmp(VA_CBMFONT_LOAD,        (void*)Hook_CBMFont_Load);
    patch_jmp(VA_CBMFONT_CALCRECT,    (void*)Hook_CBMFont_CalcRect);
    patch_jmp(VA_CBMFONT_DRAW_SIMPLE, (void*)Hook_CBMFont_DrawStringSimple);
    patch_jmp(VA_CBMFONT_DRAW_RECT,   (void*)Hook_CBMFont_DrawTextRect);

    log_msg("Installed CBMFont hooks cleanly (Load/CalcRect/DrawStringSimple/DrawTextRect)\n");
}

/* ============================================================================
 * Lossless External Video Subtitle Compositor (binkw32.dll CPU Frame Blender)
 *
 * Verified on live Russian Steam Erasers.exe:
 *  - BinkOpen is invoked with BINKFILEHANDLE (flags=0x800000, no filename string),
 *    so tracks are matched by exact (Width, Height, Frames) fingerprint (unique
 *    across all 18 BIK videos in res/video/) plus filename fallback.
 *  - BinkCopyToBufferRect writes full frames in BINKSURFACE32 (flags & 0xF == 3,
 *    BGRA8888, pitch = width * 4). Compositing subtitles directly into the decoded
 *    video buffer guarantees 100% backend/overlay/resolution compatibility with
 *    zero D3D9 state interference.
 * ============================================================================ */
#define SUB_BMP_MAX_W   800
#define SUB_BMP_MAX_H   128

typedef struct {
    uint32_t Width;
    uint32_t Height;
    uint32_t Frames;
    uint32_t FrameNum;
    uint32_t LastFrameNum;
    uint32_t FrameRate;
    uint32_t FrameRateDiv;
} BinkHeaderMinimal;

typedef void* (WINAPI *PFN_BinkOpen)(const char* name, uint32_t flags);
typedef int   (WINAPI *PFN_BinkCopyToBufferRect)(void*, void*, int, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t);
typedef void  (WINAPI *PFN_BinkClose)(void* bink);

static PFN_BinkOpen             g_orig_BinkOpen             = NULL;
static PFN_BinkCopyToBufferRect g_orig_BinkCopyToBufferRect = NULL;
static PFN_BinkClose            g_orig_BinkClose            = NULL;

static uint8_t g_bink_open_tramp[32];
static uint8_t g_bink_copyrect_tramp[32];
static uint8_t g_bink_close_tramp[32];
static volatile LONG g_bink_hooks_installed = 0;

static void*   g_sub_bink        = NULL;
static int     g_sub_track_idx   = -1;
static int     g_logged_binks    = 0;

/* Cached pre-rasterized RGBA subtitle strip for current (track, cue, frame_w, frame_h) */
static HFONT   g_sub_font        = NULL;
static int     g_sub_font_h      = 0;
static int     g_sub_ascent      = 0;
static int     g_cache_track     = -1;
static int     g_cache_cue       = -1;
static int     g_cache_fw        = 0;
static int     g_cache_fh        = 0;
static int     g_ov_x            = 0;
static int     g_ov_y            = 0;
static int     g_ov_w            = 0;
static int     g_ov_h            = 0;
static uint8_t g_sub_bmp[SUB_BMP_MAX_W * SUB_BMP_MAX_H * 4]; /* [B, G, R, A] */

static int match_sub_track(const char* path) {
    if (!path) return -1;
    const char* base = path;
    for (const char* p = path; *p; p++) {
        if (*p == '\\' || *p == '/') base = p + 1;
    }
    char lower[128];
    int len = 0;
    while (base[len] && len < 127) {
        lower[len] = (char)tolower((unsigned char)base[len]);
        len++;
    }
    lower[len] = 0;
    for (int i = 0; i < BUILTIN_SUB_TRACK_COUNT; i++) {
        if (strcmp(lower, kBuiltinSubTracks[i].filename_lower) == 0) {
            return i;
        }
    }
    return -1;
}

static int match_sub_track_by_header(const BinkHeaderMinimal* bh) {
    if (!bh) return -1;
    for (int i = 0; i < BUILTIN_SUB_TRACK_COUNT; i++) {
        if (bh->Width == kBuiltinSubTracks[i].expected_w &&
            bh->Height == kBuiltinSubTracks[i].expected_h &&
            bh->Frames == kBuiltinSubTracks[i].expected_frames) {
            return i;
        }
    }
    return -1;
}

static void ensure_sub_cpu_font(int target_h) {
    if (target_h < 16) target_h = 16;
    if (target_h > 36) target_h = 36;
    if (g_sub_font && g_sub_font_h == target_h) return;
    if (!g_mem_dc) g_mem_dc = CreateCompatibleDC(NULL);
    if (g_sub_font) { DeleteObject(g_sub_font); g_sub_font = NULL; }
    g_sub_font_h = target_h;
    g_sub_font = CreateFontW(
        -target_h, 0, 0, 0, FW_BOLD, FALSE, FALSE, FALSE,
        GB2312_CHARSET, OUT_TT_PRECIS, CLIP_DEFAULT_PRECIS,
        ANTIALIASED_QUALITY, DEFAULT_PITCH | FF_SWISS,
        L"Microsoft YaHei");
    HGDIOBJ old = SelectObject(g_mem_dc, g_sub_font);
    TEXTMETRICW tm;
    g_sub_ascent = GetTextMetricsW(g_mem_dc, &tm) ? tm.tmAscent : (target_h * 4) / 5;
    SelectObject(g_mem_dc, old);
}

/* Porter-Duff source-over onto straight-alpha [B,G,R,A] scratch buffer */
static void sub_bmp_blend_px(int x, int y, uint8_t sb, uint8_t sg, uint8_t sr, uint8_t sa) {
    if (x < 0 || y < 0 || x >= g_ov_w || y >= g_ov_h || sa == 0) return;
    uint8_t* d = &g_sub_bmp[(y * g_ov_w + x) * 4];
    uint32_t da = d[3];
    if (da == 0 || sa == 255) {
        d[0] = sb; d[1] = sg; d[2] = sr; d[3] = sa;
        return;
    }
    uint32_t inv_sa = 255u - sa;
    uint32_t out_a  = sa + (da * inv_sa + 127u) / 255u;
    if (out_a == 0) { d[0] = d[1] = d[2] = d[3] = 0; return; }
    uint32_t w_da = (da * inv_sa + 127u) / 255u;
    d[0] = (uint8_t)((sb * (uint32_t)sa + d[0] * w_da + out_a / 2) / out_a);
    d[1] = (uint8_t)((sg * (uint32_t)sa + d[1] * w_da + out_a / 2) / out_a);
    d[2] = (uint8_t)((sr * (uint32_t)sa + d[2] * w_da + out_a / 2) / out_a);
    d[3] = (uint8_t)out_a;
}

static void rasterize_cue_to_bmp(int track_idx, int cue_idx, int frame_w, int frame_h) {
    g_cache_track = track_idx;
    g_cache_cue   = cue_idx;
    g_cache_fw    = frame_w;
    g_cache_fh    = frame_h;
    g_ov_w = 0;
    g_ov_h = 0;

    const char* text = kBuiltinSubTracks[track_idx].cues[cue_idx].text_utf8;
    if (!text || !text[0]) return;

    int font_h = (frame_h * 47) / 1000; /* ~21px at 800x450 */
    ensure_sub_cpu_font(font_h);
    if (!g_sub_font) return;

    HGDIOBJ old_font = SelectObject(g_mem_dc, g_sub_font);
    MAT2 mat;
    memset(&mat, 0, sizeof(mat));
    mat.eM11.value = 1;
    mat.eM22.value = 1;

    /* Split lines on '\n' and measure pixel widths */
    const unsigned char* ln_start[4];
    const unsigned char* ln_end[4];
    int ln_w[4];
    int nlines = 0;
    const unsigned char* p = (const unsigned char*)text;
    while (*p && nlines < 4) {
        ln_start[nlines] = p;
        int w = 0;
        while (*p && *p != '\n') {
            uint32_t cp = next_codepoint(&p);
            if (cp == '\r') continue;
            GLYPHMETRICS gm;
            memset(&gm, 0, sizeof(gm));
            if (GetGlyphOutlineW(g_mem_dc, (UINT)cp, GGO_METRICS, &gm, 0, NULL, &mat) != GDI_ERROR) {
                w += gm.gmCellIncX;
            } else {
                SIZE sz;
                WCHAR wc = (WCHAR)cp;
                w += GetTextExtentPoint32W(g_mem_dc, &wc, 1, &sz) ? sz.cx : (g_sub_font_h / 2);
            }
        }
        ln_end[nlines] = p;
        ln_w[nlines] = w;
        nlines++;
        if (*p == '\n') p++;
    }
    if (nlines == 0) { SelectObject(g_mem_dc, old_font); return; }

    int max_w = 0;
    for (int i = 0; i < nlines; i++) if (ln_w[i] > max_w) max_w = ln_w[i];

    int line_step = (g_sub_font_h * 126) / 100;
    int pad_x = (g_sub_font_h * 68) / 100;
    int pad_y = (g_sub_font_h * 32) / 100;
    int box_w = max_w + pad_x * 2 + 2; /* +2 for 1px border */
    int box_h = (nlines - 1) * line_step + g_sub_font_h + pad_y * 2 + 2;
    if (box_w > SUB_BMP_MAX_W) box_w = SUB_BMP_MAX_W;
    if (box_h > SUB_BMP_MAX_H) box_h = SUB_BMP_MAX_H;
    if (box_w > frame_w) box_w = frame_w;
    if (box_h > frame_h) box_h = frame_h;

    g_ov_w = box_w;
    g_ov_h = box_h;
    g_ov_x = (frame_w - box_w) / 2;
    g_ov_y = (frame_h * 94) / 100 - box_h;
    int placement = kBuiltinSubTracks[track_idx].cues[cue_idx].placement;
    if (placement == 2) {
        g_ov_x = frame_w * 35 / 1000;
        g_ov_y = frame_h * 81 / 100 - box_h;
    } else if (placement == 1) {
        /* Right-align below the Russian two-line location caption. */
        g_ov_x = frame_w * 95 / 100 - box_w;
        if (g_ov_x < 0) g_ov_x = 0;
        g_ov_y = frame_h * 18 / 100;
    }
    if (g_ov_y < 4) g_ov_y = 4;

    /* Fill translucent dark cinema bar + 1px crisp dark border */
    for (int y = 0; y < box_h; y++) {
        for (int x = 0; x < box_w; x++) {
            uint8_t* px = &g_sub_bmp[(y * box_w + x) * 4];
            if (x == 0 || y == 0 || x == box_w - 1 || y == box_h - 1) {
                px[0] = 0; px[1] = 0; px[2] = 0; px[3] = 212;
            } else {
                px[0] = 13; px[1] = 10; px[2] = 8; px[3] = 184;
            }
        }
    }

    /* Warm amber gold for 【木牌：...】 captions, crisp warm white for speech */
    int is_sign = ((unsigned char)text[0] == 0xE3 && (unsigned char)text[1] == 0x80 && (unsigned char)text[2] == 0x90);
    uint8_t fg_r = is_sign ? 0xFF : 0xF8;
    uint8_t fg_g = is_sign ? 0xD8 : 0xF4;
    uint8_t fg_b = is_sign ? 0x75 : 0xE8;

    static const int kOff[5][2] = { {-1, 0}, {1, 0}, {0, -1}, {0, 1}, {1, 1} };
    uint8_t stack_buf[4096];

    for (int i = 0; i < nlines; i++) {
        int cur_x = (box_w - ln_w[i]) / 2;
        int cur_y = 1 + pad_y + i * line_step;
        const unsigned char* q = ln_start[i];
        while (q < ln_end[i]) {
            uint32_t cp = next_codepoint(&q);
            if (cp == '\r' || cp == '\n') continue;
            GLYPHMETRICS gm;
            memset(&gm, 0, sizeof(gm));
            DWORD bufsz = GetGlyphOutlineW(g_mem_dc, (UINT)cp, GGO_GRAY8_BITMAP, &gm, 0, NULL, &mat);
            if (bufsz == GDI_ERROR) {
                SIZE sz;
                WCHAR wc = (WCHAR)cp;
                cur_x += GetTextExtentPoint32W(g_mem_dc, &wc, 1, &sz) ? sz.cx : (g_sub_font_h / 2);
                continue;
            }
            if (bufsz > 0 && gm.gmBlackBoxX > 0 && gm.gmBlackBoxY > 0) {
                uint8_t* raw = (bufsz <= sizeof(stack_buf)) ? stack_buf : (uint8_t*)malloc(bufsz);
                if (raw) {
                    if (GetGlyphOutlineW(g_mem_dc, (UINT)cp, GGO_GRAY8_BITMAP, &gm, bufsz, raw, &mat) != GDI_ERROR) {
                        int bw = (int)gm.gmBlackBoxX;
                        int bh = (int)gm.gmBlackBoxY;
                        int spitch = (bw + 3) & ~3;
                        int gx0 = cur_x + gm.gmptGlyphOrigin.x;
                        int gy0 = cur_y + g_sub_ascent - gm.gmptGlyphOrigin.y;
                        /* Pass 1: crisp black outline & shadow */
                        for (int gy = 0; gy < bh; gy++) {
                            const uint8_t* sr = raw + gy * spitch;
                            for (int gx = 0; gx < bw; gx++) {
                                uint32_t gv = sr[gx];
                                if (gv == 0) continue;
                                uint8_t a = (uint8_t)((gv >= 64) ? 235u : (gv * 235u + 32u) / 64u);
                                for (int o = 0; o < 5; o++) {
                                    sub_bmp_blend_px(gx0 + gx + kOff[o][0], gy0 + gy + kOff[o][1], 0, 0, 0, a);
                                }
                            }
                        }
                        /* Pass 2: foreground text */
                        for (int gy = 0; gy < bh; gy++) {
                            const uint8_t* sr = raw + gy * spitch;
                            for (int gx = 0; gx < bw; gx++) {
                                uint32_t gv = sr[gx];
                                if (gv == 0) continue;
                                uint8_t a = (uint8_t)((gv >= 64) ? 255u : (gv * 255u + 32u) / 64u);
                                sub_bmp_blend_px(gx0 + gx, gy0 + gy, fg_b, fg_g, fg_r, a);
                            }
                        }
                    }
                    if (raw != stack_buf) free(raw);
                }
            }
            cur_x += gm.gmCellIncX;
        }
    }
    SelectObject(g_mem_dc, old_font);
}

static void blend_cached_sub_onto_buffer(
    void* dest, int destpitch, uint32_t destheight,
    uint32_t destx, uint32_t desty, uint32_t srcw, uint32_t srch, uint32_t flags)
{
    if (!dest || destpitch <= 0 || g_ov_w <= 0 || g_ov_h <= 0) return;
    uint32_t surf_type = flags & 0x0Fu;
    /* BINKSURFACE32 (3) / BINKSURFACE32A (5): 4-byte [B, G, R, A] (verified in live Erasers.exe!) */
    /* BINKSURFACE24 (1): 3-byte [B, G, R]; BINKSURFACE565 (10): 2-byte RGB565 */
    if (surf_type != 3 && surf_type != 5 && surf_type != 1 && surf_type != 10) return;

    int x0 = (int)destx + g_ov_x;
    int y0 = (int)desty + g_ov_y;
    int max_x = (int)destx + (int)srcw;
    int max_y = (int)desty + (int)srch;
    if (max_y > (int)destheight) max_y = (int)destheight;

    int sy_start = 0, sx_start = 0;
    if (x0 < (int)destx) { sx_start = (int)destx - x0; x0 = (int)destx; }
    if (y0 < (int)desty) { sy_start = (int)desty - y0; y0 = (int)desty; }
    int copy_w = g_ov_w - sx_start;
    int copy_h = g_ov_h - sy_start;
    if (x0 + copy_w > max_x) copy_w = max_x - x0;
    if (y0 + copy_h > max_y) copy_h = max_y - y0;
    if (copy_w <= 0 || copy_h <= 0) return;

    for (int y = 0; y < copy_h; y++) {
        uint8_t* dst_row = (uint8_t*)dest + (y0 + y) * destpitch;
        const uint8_t* src_row = &g_sub_bmp[((sy_start + y) * g_ov_w + sx_start) * 4];
        if (surf_type == 3 || surf_type == 5) {
            uint8_t* d = dst_row + x0 * 4;
            for (int x = 0; x < copy_w; x++, d += 4, src_row += 4) {
                uint32_t sa = src_row[3];
                if (sa == 0) continue;
                uint32_t ia = 255u - sa;
                d[0] = (uint8_t)((src_row[0] * sa + d[0] * ia + 127u) / 255u);
                d[1] = (uint8_t)((src_row[1] * sa + d[1] * ia + 127u) / 255u);
                d[2] = (uint8_t)((src_row[2] * sa + d[2] * ia + 127u) / 255u);
                if (surf_type == 5) d[3] = 255u;
            }
        } else if (surf_type == 1) {
            uint8_t* d = dst_row + x0 * 3;
            for (int x = 0; x < copy_w; x++, d += 3, src_row += 4) {
                uint32_t sa = src_row[3];
                if (sa == 0) continue;
                uint32_t ia = 255u - sa;
                d[0] = (uint8_t)((src_row[0] * sa + d[0] * ia + 127u) / 255u);
                d[1] = (uint8_t)((src_row[1] * sa + d[1] * ia + 127u) / 255u);
                d[2] = (uint8_t)((src_row[2] * sa + d[2] * ia + 127u) / 255u);
            }
        } else if (surf_type == 10) {
            uint16_t* d = (uint16_t*)(dst_row + x0 * 2);
            for (int x = 0; x < copy_w; x++, d++, src_row += 4) {
                uint32_t sa = src_row[3];
                if (sa == 0) continue;
                uint32_t ia = 255u - sa;
                uint16_t px = *d;
                uint32_t dr = ((px >> 11) & 0x1Fu) * 255u / 31u;
                uint32_t dg = ((px >> 5)  & 0x3Fu) * 255u / 63u;
                uint32_t db = (px & 0x1Fu) * 255u / 31u;
                uint32_t or_ = (src_row[2] * sa + dr * ia + 127u) / 255u;
                uint32_t og_ = (src_row[1] * sa + dg * ia + 127u) / 255u;
                uint32_t ob_ = (src_row[0] * sa + db * ia + 127u) / 255u;
                *d = (uint16_t)(((or_ >> 3) << 11) | ((og_ >> 2) << 5) | (ob_ >> 3));
            }
        }
    }
}

static void* WINAPI Hook_BinkOpen(const char* name, uint32_t flags) {
    void* bink = g_orig_BinkOpen(name, flags);
    if (bink) {
        BinkHeaderMinimal* bh = (BinkHeaderMinimal*)bink;
        int track = -1;
        const char* safe_name = "<handle>";
        if (name && (flags & 0x04800000u) == 0 && !IsBadReadPtr(name, 4)) {
            safe_name = name;
            track = match_sub_track(name);
        }
        if (track < 0) {
            track = match_sub_track_by_header(bh);
        }
        if (g_log && g_logged_binks < 24) {
            g_logged_binks++;
            log_msg("BinkOpen#%d '%s' flags=0x%X bink=%p %ux%u frames=%u fps=%u/%u track=%d\n",
                    g_logged_binks, safe_name, flags, bink, bh->Width, bh->Height,
                    bh->Frames, bh->FrameRate, bh->FrameRateDiv, track);
        }
        if (track >= 0) {
            EnterCriticalSection(&g_cs);
            g_sub_bink      = bink;
            g_sub_track_idx = track;
            LeaveCriticalSection(&g_cs);
        }
    }
    return bink;
}

static int WINAPI Hook_BinkCopyToBufferRect(
    void* bink, void* dest, int destpitch, uint32_t destheight,
    uint32_t destx, uint32_t desty, uint32_t srcx, uint32_t srcy,
    uint32_t srcw, uint32_t srch, uint32_t flags)
{
    int ret = g_orig_BinkCopyToBufferRect(bink, dest, destpitch, destheight, destx, desty, srcx, srcy, srcw, srch, flags);
    if (!bink || !dest || srcw < 320 || srch < 200) return ret;

    BinkHeaderMinimal* bh = (BinkHeaderMinimal*)bink;
    int track = -1;
    if (bink == g_sub_bink) {
        track = g_sub_track_idx;
    } else {
        track = match_sub_track_by_header(bh);
    }
    if (track < 0 || track >= BUILTIN_SUB_TRACK_COUNT) return ret;

    uint32_t fps_num = (bh->FrameRate > 0) ? bh->FrameRate : 30u;
    uint32_t fps_den = (bh->FrameRateDiv > 0) ? bh->FrameRateDiv : 1u;
    uint32_t time_ms = (uint32_t)(((uint64_t)bh->FrameNum * 1000ULL * (uint64_t)fps_den) / (uint64_t)fps_num);

    const VideoSubTrack* tr = &kBuiltinSubTracks[track];
    int cue_idx = -1;
    for (int i = 0; i < tr->cue_count; i++) {
        if (time_ms >= tr->cues[i].start_ms && time_ms <= tr->cues[i].end_ms) {
            cue_idx = i;
            break;
        }
    }
    if (cue_idx < 0) return ret;

    EnterCriticalSection(&g_cs);
    if (g_cache_track != track || g_cache_cue != cue_idx ||
        g_cache_fw != (int)srcw || g_cache_fh != (int)srch) {
        rasterize_cue_to_bmp(track, cue_idx, (int)srcw, (int)srch);
    }
    blend_cached_sub_onto_buffer(dest, destpitch, destheight, destx, desty, srcw, srch, flags);
    LeaveCriticalSection(&g_cs);
    return ret;
}

static void WINAPI Hook_BinkClose(void* bink) {
    if (bink && bink == g_sub_bink) {
        EnterCriticalSection(&g_cs);
        g_sub_bink      = NULL;
        g_sub_track_idx = -1;
        LeaveCriticalSection(&g_cs);
    }
    g_orig_BinkClose(bink);
}

static int install_trampoline_hook(void* func_addr, const uint8_t* expected, size_t nbytes,
                                   uint8_t* tramp_buf, void* hook_fn, void** orig_out) {
    if (!func_addr) return 0;
    const uint8_t* p = (const uint8_t*)func_addr;
    if (memcmp(p, expected, nbytes) != 0) {
        log_msg("WARN: Bink prologue mismatch at %p: %02X %02X %02X %02X %02X %02X\n",
                func_addr, p[0], p[1], p[2], p[3], p[4], p[5]);
        return 0;
    }
    DWORD old_prot = 0;
    VirtualProtect(tramp_buf, 32, PAGE_EXECUTE_READWRITE, &old_prot);
    memcpy(tramp_buf, p, nbytes);
    tramp_buf[nbytes] = 0xE9;
    int32_t back_rel = (int32_t)(((uintptr_t)func_addr + nbytes) - ((uintptr_t)tramp_buf + nbytes + 5));
    memcpy(tramp_buf + nbytes + 1, &back_rel, 4);
    FlushInstructionCache(GetCurrentProcess(), tramp_buf, 32);
    *orig_out = (void*)tramp_buf;
    patch_jmp((uint32_t)(uintptr_t)func_addr, hook_fn);
    return 1;
}

static void install_bink_hooks(void) {
    if (g_bink_hooks_installed) return;
    HMODULE hBink = GetModuleHandleA("binkw32.dll");
    if (!hBink) return;
    if (InterlockedExchange(&g_bink_hooks_installed, 1) != 0) return;

    static const uint8_t kOpenPro[6]     = { 0x81, 0xEC, 0x40, 0x04, 0x00, 0x00 };
    static const uint8_t kCopyRectPro[8] = { 0x83, 0xEC, 0x08, 0x56, 0x8B, 0x74, 0x24, 0x10 };
    static const uint8_t kClosePro[6]    = { 0x56, 0x8B, 0x74, 0x24, 0x08, 0x57 };

    int ok = 0;
    ok += install_trampoline_hook(GetProcAddress(hBink, "_BinkOpen@8"),              kOpenPro,     6, g_bink_open_tramp,     (void*)Hook_BinkOpen,             (void**)&g_orig_BinkOpen);
    ok += install_trampoline_hook(GetProcAddress(hBink, "_BinkCopyToBufferRect@44"), kCopyRectPro, 8, g_bink_copyrect_tramp, (void*)Hook_BinkCopyToBufferRect, (void**)&g_orig_BinkCopyToBufferRect);
    ok += install_trampoline_hook(GetProcAddress(hBink, "_BinkClose@4"),             kClosePro,    6, g_bink_close_tramp,    (void*)Hook_BinkClose,            (void**)&g_orig_BinkClose);
    log_msg("Installed binkw32.dll CPU subtitle hooks (%d/3 active, %d tracks)\n", ok, BUILTIN_SUB_TRACK_COUNT);
}

/* ---------------- D3D9 COM VTable Hooks ---------------- */
typedef HRESULT (STDMETHODCALLTYPE *PFN_CreateDevice)(
    IDirect3D9*, UINT, D3DDEVTYPE, HWND, DWORD, D3DPRESENT_PARAMETERS*, IDirect3DDevice9**);
typedef HRESULT (STDMETHODCALLTYPE *PFN_CreateTexture)(
    IDirect3DDevice9*, UINT, UINT, UINT, DWORD, D3DFORMAT, D3DPOOL, IDirect3DTexture9**, HANDLE*);
typedef HRESULT (STDMETHODCALLTYPE *PFN_D3DSetTexture)(
    IDirect3DDevice9*, DWORD, IDirect3DBaseTexture9*);
typedef HRESULT (STDMETHODCALLTYPE *PFN_Reset)(
    IDirect3DDevice9*, D3DPRESENT_PARAMETERS*);

static PFN_CreateDevice  g_orig_CreateDevice  = NULL;
static PFN_CreateTexture g_orig_CreateTexture = NULL;
static PFN_D3DSetTexture g_orig_SetTexture    = NULL;
static PFN_Reset         g_orig_Reset         = NULL;

static void hook_vtable_slot(void** vtbl, size_t idx, void* hook_fn, void** orig_out) {
    if (vtbl[idx] == hook_fn) return;
    DWORD old_prot = 0;
    VirtualProtect(&vtbl[idx], sizeof(void*), PAGE_READWRITE, &old_prot);
    if (orig_out && !*orig_out) *orig_out = vtbl[idx];
    vtbl[idx] = hook_fn;
    VirtualProtect(&vtbl[idx], sizeof(void*), old_prot, &old_prot);
}

static HRESULT STDMETHODCALLTYPE Hook_CreateTexture(
    IDirect3DDevice9* dev, UINT w, UINT h, UINT levels, DWORD usage,
    D3DFORMAT fmt, D3DPOOL pool, IDirect3DTexture9** ppTex, HANDLE* pShared)
{
    HRESULT hr = g_orig_CreateTexture(dev, w, h, levels, usage, fmt, pool, ppTex, pShared);
    if (SUCCEEDED(hr) && ppTex && *ppTex) {
        EnterCriticalSection(&g_cs);
        if (g_num_created_tex < MAX_TRACKED_TEX) {
            g_created_tex[g_num_created_tex]     = *ppTex;
            g_created_tex_dev[g_num_created_tex] = dev;
            g_num_created_tex++;
        }
        LeaveCriticalSection(&g_cs);
    }
    return hr;
}

static HRESULT STDMETHODCALLTYPE Hook_SetTexture(
    IDirect3DDevice9* dev, DWORD stage, IDirect3DBaseTexture9* pTex)
{
    if (stage == 0 && pTex && is_font_orig_tex((IDirect3DTexture9*)pTex)) {
        if (g_atlas_tex && dev == g_atlas_device) {
            if (!g_logged_swap) {
                g_logged_swap = 1;
                log_msg("SetTexture SWAPPED orig %p -> CJK atlas %p (dev=%p)!\n",
                        (void*)pTex, (void*)g_atlas_tex, (void*)dev);
            }
            pTex = (IDirect3DBaseTexture9*)g_atlas_tex;
        }
    }
    return g_orig_SetTexture(dev, stage, pTex);
}

static HRESULT STDMETHODCALLTYPE Hook_Reset(
    IDirect3DDevice9* dev, D3DPRESENT_PARAMETERS* pp)
{
    log_msg("IDirect3DDevice9::Reset called (dev=%p)\n", (void*)dev);
    return g_orig_Reset(dev, pp);
}

static HRESULT STDMETHODCALLTYPE Hook_CreateDevice(
    IDirect3D9* d3d, UINT adapter, D3DDEVTYPE devtype, HWND hwnd,
    DWORD behavior, D3DPRESENT_PARAMETERS* pp, IDirect3DDevice9** ppDev)
{
    HRESULT hr = g_orig_CreateDevice(d3d, adapter, devtype, hwnd, behavior, pp, ppDev);
    if (SUCCEEDED(hr) && ppDev && *ppDev) {
        IDirect3DDevice9* new_dev = *ppDev;
        void** vtbl = *(void***)new_dev;
        hook_vtable_slot(vtbl, offsetof(IDirect3DDevice9Vtbl, CreateTexture) / sizeof(void*),
                         (void*)Hook_CreateTexture, (void**)&g_orig_CreateTexture);
        hook_vtable_slot(vtbl, offsetof(IDirect3DDevice9Vtbl, SetTexture) / sizeof(void*),
                         (void*)Hook_SetTexture, (void**)&g_orig_SetTexture);
        hook_vtable_slot(vtbl, offsetof(IDirect3DDevice9Vtbl, Reset) / sizeof(void*),
                         (void*)Hook_Reset, (void**)&g_orig_Reset);
        if (!g_device) {
            g_device = new_dev;
            ensure_atlas();
        }
        install_bink_hooks();
        log_msg("Hooked IDirect3DDevice9=%p (primary=%p, %ux%u)\n", (void*)new_dev, (void*)g_device,
                pp ? pp->BackBufferWidth : 0, pp ? pp->BackBufferHeight : 0);
    }
    return hr;
}

/* ---------------- d3d9.dll Export Proxy ---------------- */
typedef IDirect3D9* (WINAPI *PFN_Direct3DCreate9)(UINT SDKVersion);
static HMODULE g_real_d3d9 = NULL;
static PFN_Direct3DCreate9 g_real_Direct3DCreate9 = NULL;

IDirect3D9* WINAPI Direct3DCreate9(UINT SDKVersion) {
    if (!g_real_d3d9) {
        char sysdir[MAX_PATH], path[MAX_PATH];
        GetSystemDirectoryA(sysdir, MAX_PATH);
        snprintf(path, sizeof(path), "%s\\d3d9.dll", sysdir);
        g_real_d3d9 = LoadLibraryA(path);
        if (g_real_d3d9) {
            g_real_Direct3DCreate9 = (PFN_Direct3DCreate9)GetProcAddress(g_real_d3d9, "Direct3DCreate9");
        }
    }
    install_engine_hooks();
    install_bink_hooks();
    if (!g_real_Direct3DCreate9) return NULL;
    IDirect3D9* d3d = g_real_Direct3DCreate9(SDKVersion);
    if (d3d) {
        void** vtbl = *(void***)d3d;
        hook_vtable_slot(vtbl, offsetof(IDirect3D9Vtbl, CreateDevice) / sizeof(void*),
                         (void*)Hook_CreateDevice, (void**)&g_orig_CreateDevice);
    }
    return d3d;
}

BOOL WINAPI DllMain(HINSTANCE hinst, DWORD reason, LPVOID reserved) {
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(hinst);
        InitializeCriticalSection(&g_cs);
        /* Enable optional debug log if PA_ZH_LOG env var or pa_zh_debug.flag exists */
        if (GetEnvironmentVariableA("PA_ZH_LOG", NULL, 0) > 0 ||
            GetFileAttributesA("pa_zh_debug.flag") != INVALID_FILE_ATTRIBUTES) {
            g_log = fopen("pa_zh.log", "w");
            log_msg("=== Planet Alcatraz ZH CJK Hook v1.0 ===\n");
        }
    } else if (reason == DLL_PROCESS_DETACH) {
        if (g_log) { fclose(g_log); g_log = NULL; }
    }
    return TRUE;
}
