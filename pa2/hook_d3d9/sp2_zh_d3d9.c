/* Planet Alcatraz 2 x86 CJK font and OGM subtitle proxy.
 * UTF-8 decoding and GDI rasterization adapted from the Phase 1 renderer for Planet Alcatraz.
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
#include <stdbool.h>
#include <stdarg.h>
#include <wchar.h>
#include <limits.h>
#include "sp2_zh_subs_gen.h"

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
    if (cp >= 0xAC00 && cp <= 0xD7A3) return 1;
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
        case '(': case '[': case '{':
            return 1;
        default:
            return 0;
    }
}

#define MAX_FONT_SLOTS   32
#define SUB_FONT_SLOT    (MAX_FONT_SLOTS - 1)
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
    IDirect3DDevice9* batch_device;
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
static IDirect3DDevice9* g_atlas_device = NULL;
static IDirect3DTexture9* g_atlas_tex = NULL;

/* Track created D3D9 textures and their owning device */
static IDirect3DTexture9* g_created_tex[MAX_TRACKED_TEX];
static IDirect3DDevice9*  g_created_tex_dev[MAX_TRACKED_TEX];
static unsigned g_next_created_tex;
static BOOL g_atlas_full;

static CRITICAL_SECTION g_cs;

static void init_gdi_font_slot(FontSlot* fs) {
    if (!g_mem_dc) {
        g_mem_dc = CreateCompatibleDC(NULL);
    }
    if (fs->hfont_latin) { DeleteObject(fs->hfont_latin); fs->hfont_latin = NULL; }
    if (fs->hfont_cjk)   { DeleteObject(fs->hfont_cjk);   fs->hfont_cjk = NULL; }

    int h = fs->height;
    if (h < 8) h = 12;
    int weight = fs->bold ? FW_BOLD : FW_NORMAL;

    /* Match the original EFN cell height for Latin and Cyrillic. */
    fs->hfont_latin = CreateFontW(
        h, 0, 0, 0, weight, FALSE, FALSE, FALSE,
        DEFAULT_CHARSET, OUT_TT_PRECIS, CLIP_DEFAULT_PRECIS,
        ANTIALIASED_QUALITY, DEFAULT_PITCH | FF_SWISS,
        fs->is_franklin ? L"Franklin Gothic Medium" : L"Verdana");

    /* Simplified Chinese font: Microsoft YaHei (crisp at 12-29px) */
    int cjk_px = (h * 86) / 100;
    if (cjk_px > h - 2) cjk_px = h - 2;
    if (cjk_px < 10) cjk_px = 10;
    fs->hfont_cjk = CreateFontW(
        -cjk_px, 0, 0, 0, fs->bold ? FW_SEMIBOLD : FW_NORMAL, FALSE, FALSE, FALSE,
        GB2312_CHARSET, OUT_TT_PRECIS, CLIP_DEFAULT_PRECIS,
        ANTIALIASED_QUALITY, DEFAULT_PITCH | FF_SWISS,
        L"Microsoft YaHei");

    fs->ascent = (h * 74 + 50) / 100;
}

static GlyphEntry* get_glyph(int slot_idx, uint32_t cp, int need_upload) {
    if (cp > 0xFFFF) cp = '?';
    uint32_t key = ((uint32_t)(slot_idx + 1) << 24) | (cp & 0xFFFFFFu);
    uint32_t h = ((key ^ (key >> 16)) * 2654435761u) & (GLYPH_HASH_SIZE - 1);

    GlyphEntry* e = NULL;
    for (int probe = 0; probe < GLYPH_HASH_SIZE; probe++) {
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
        g_atlas_full = TRUE;
        return NULL;
    }

    {
        FontSlot* fs = &g_fonts[slot_idx];
        if (!g_mem_dc || !fs->hfont_cjk || !fs->hfont_latin) return NULL;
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
        /* Both faces share a baseline. Shift ink that would cross the line cell. */
        int y_off = fs->ascent - gm.gmptGlyphOrigin.y;
        int max_y_off = fs->height - (int)e->bmp_h;
        if (y_off > max_y_off) y_off = max_y_off;
        if (y_off < 0) y_off = 0;
        e->off_y = (int16_t)y_off;

        if (!need_upload || bufsz == 0 || e->bmp_w == 0 || e->bmp_h == 0) {
            if (bufsz == 0 || e->bmp_w == 0 || e->bmp_h == 0) e->uploaded = 1;
            SelectObject(g_mem_dc, old);
            return e;
        }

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
            g_atlas_full = TRUE;
            return e;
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
                    if (FAILED(IDirect3DTexture9_UnlockRect(g_atlas_tex, 0))) {
                        if (raw != stack_buf) free(raw);
                        SelectObject(g_mem_dc, old);
                        return e;
                    }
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

#define VA_CBMFONT_PUSH_BATCH_V 0x00542070u
#define VA_ENG_SET_TEXTURE      0x0060E8B0u
#define VA_ENG_SET_COMBINE      0x0060E910u
#define VA_ENG_SET_FILTER       0x0060EFA0u
#define VA_ENG_SET_BLEND_OP     0x0060E970u
#define VA_ENG_SET_BLEND        0x0060E9D0u
#define VA_ENG_SET_COLOR        0x0060FA70u
#define VA_ENG_BEGIN            0x0060FC20u
#define VA_ENG_UV               0x0060F9D0u
#define VA_ENG_XYZ              0x0060F800u
#define VA_ENG_END              0x00610230u
#define VA_CLIP_RECT            0x00A25A50u
#define VA_Z_DEPTH_INT          0x00B6E9A8u
#define VA_Z_BIAS_FLT           0x0074E9C8u
#define VA_QUAD_COUNT           0x00B97AE4u
#define VA_D3D_DEVICE           0x00CB0C98u
#define VA_THEORA_VTABLE        0x009F8824u

#define FIELD(type, obj, offset) (*(type*)((unsigned char*)(obj) + (offset)))
#define ARRAY_COUNT(a) (sizeof(a) / sizeof((a)[0]))
#define HIDE_BRACES 0x8000u
#define MAX_WRAP_LINES 512

typedef void (__cdecl *EngTexture)(void*);
typedef void (__cdecl *EngInt)(int);
typedef void (__cdecl *EngBool)(bool);
typedef void (__cdecl *EngBlend)(int, int);
typedef void (__cdecl *EngColor)(const uint32_t*);
typedef void (__cdecl *EngUV)(float, float);
typedef void (__cdecl *EngXYZ)(float, float, float);
typedef void (__cdecl *EngEnd)(void);
typedef void (__thiscall *PushBatchVert)(void*, float, float, float);

typedef int (__thiscall *LoadFont)(void*, const char*, int, int);
typedef void (__thiscall *CalcRect)(void*, RECT*, const char*, uint32_t);
typedef void (__thiscall *DrawSimple)(void*, int, int, uint32_t, const char*, uint32_t, uint32_t, uint32_t);
typedef void (__thiscall *DrawRect)(void*, RECT*, uint32_t, const char*, uint32_t, uint32_t, uint32_t);
typedef void (__thiscall *SetMovieFile)(void*, const char*);
typedef void* (__thiscall *DeleteTheora)(void*, uint32_t);
typedef void (__cdecl *DrawYuv)(const RECT*, const RECT*, void*);

static LoadFont g_orig_load;
static CalcRect g_orig_calc;
static DrawSimple g_orig_simple;
static DrawRect g_orig_rect;
static SetMovieFile g_orig_movie;
static DeleteTheora g_orig_delete;
static DrawYuv g_orig_yuv;

typedef HRESULT (STDMETHODCALLTYPE *CreateDeviceFn)(
    IDirect3D9*, UINT, D3DDEVTYPE, HWND, DWORD, D3DPRESENT_PARAMETERS*, IDirect3DDevice9**);
typedef HRESULT (STDMETHODCALLTYPE *CreateTextureFn)(
    IDirect3DDevice9*, UINT, UINT, UINT, DWORD, D3DFORMAT, D3DPOOL, IDirect3DTexture9**, HANDLE*);
typedef HRESULT (STDMETHODCALLTYPE *SetTextureFn)(IDirect3DDevice9*, DWORD, IDirect3DBaseTexture9*);
typedef HRESULT (STDMETHODCALLTYPE *ResetFn)(IDirect3DDevice9*, D3DPRESENT_PARAMETERS*);
typedef ULONG (STDMETHODCALLTYPE *ReleaseDeviceFn)(IDirect3DDevice9*);
typedef IDirect3D9* (WINAPI *CreateD3D9Fn)(UINT);

typedef struct {
    IDirect3D9Vtbl* vtable;
    CreateDeviceFn create;
} D3DHooks;

typedef struct {
    IDirect3DDevice9Vtbl* vtable;
    CreateTextureFn create_texture;
    SetTextureFn set_texture;
    ResetFn reset;
    ReleaseDeviceFn release;
} DeviceHooks;

static D3DHooks g_d3d_hooks[16];
static DeviceHooks g_device_hooks[32];
static unsigned g_d3d_tables, g_device_tables, g_device_count;
static IDirect3DTexture9* g_draw_font_texture;
static BOOL g_original_font_draw;
static BOOL g_engine_hooks_active;
static FILE* g_log;
static BOOL g_logged_swap;
static CreateD3D9Fn g_real_create;

static const char* g_movie_name;
static void* g_movie_texture;
static IDirect3DDevice9* g_movie_device;
static BOOL g_logged_movie_frame;
static BOOL g_logged_subtitle;

static void log_msg(const char* fmt, ...) {
    if (!g_log) return;
    va_list args;
    va_start(args, fmt);
    vfprintf(g_log, fmt, args);
    va_end(args);
    fflush(g_log);
}

static void open_debug_log(void) {
    WCHAR path[MAX_PATH];
    DWORD length = GetModuleFileNameW(NULL, path, ARRAY_COUNT(path));
    if (!length || length >= ARRAY_COUNT(path)) return;
    WCHAR* basename = wcsrchr(path, L'\\');
    if (!basename || (size_t)(basename + 1 - path) + sizeof(L"sp2_zh_debug.flag") / sizeof(WCHAR) > ARRAY_COUNT(path))
        return;
    wcscpy(basename + 1, L"sp2_zh_debug.flag");
    DWORD attributes = GetFileAttributesW(path);
    if (attributes == INVALID_FILE_ATTRIBUTES || (attributes & FILE_ATTRIBUTE_DIRECTORY)) return;
    wcscpy(basename + 1, L"sp2_zh.log");
    g_log = _wfopen(path, L"w");
    log_msg("Planet Alcatraz 2 Phase 1B\n");
}

static DeviceHooks* device_hooks(IDirect3DDevice9* dev) {
    if (!dev) return NULL;
    for (unsigned i = 0; i < g_device_tables; ++i)
        if (g_device_hooks[i].vtable == dev->lpVtbl) return &g_device_hooks[i];
    return NULL;
}

static void forget_movie(void) {
    g_movie_name = NULL;
    g_movie_texture = NULL;
    g_movie_device = NULL;
    g_logged_movie_frame = FALSE;
    g_logged_subtitle = FALSE;
}

static void discard_atlas(void) {
    IDirect3DTexture9* old = g_atlas_tex;
    g_atlas_tex = NULL;
    g_atlas_device = NULL;
    memset(g_glyphs, 0, sizeof(g_glyphs));
    g_shelf_x = g_shelf_y = 1;
    g_shelf_h = 0;
    g_atlas_full = FALSE;
    g_logged_swap = FALSE;
    for (int i = 0; i < g_num_fonts; ++i) g_fonts[i].batch_device = NULL;
    if (old) IDirect3DTexture9_Release(old);
}

static BOOL ensure_atlas(IDirect3DDevice9* dev) {
    DeviceHooks* hooks = device_hooks(dev);
    if (!hooks) return FALSE;
    if (g_atlas_device == dev && g_atlas_tex) return TRUE;
    if (g_atlas_tex) discard_atlas();

    IDirect3DTexture9* tex = NULL;
    HRESULT hr = hooks->create_texture(dev, ATLAS_SIZE, ATLAS_SIZE, 1, 0,
                                      D3DFMT_A8R8G8B8, D3DPOOL_MANAGED, &tex, NULL);
    if (FAILED(hr) || !tex) {
        log_msg("Atlas CreateTexture dev=%p hr=%08lX\n", (void*)dev, (unsigned long)hr);
        return FALSE;
    }
    D3DLOCKED_RECT lock;
    hr = IDirect3DTexture9_LockRect(tex, 0, &lock, NULL, 0);
    if (SUCCEEDED(hr)) {
        for (int y = 0; y < ATLAS_SIZE; ++y) {
            uint32_t* row = (uint32_t*)((char*)lock.pBits + y * lock.Pitch);
            for (int x = 0; x < ATLAS_SIZE; ++x) row[x] = 0x00ffffffu;
        }
        hr = IDirect3DTexture9_UnlockRect(tex, 0);
    }
    if (FAILED(hr)) {
        IDirect3DTexture9_Release(tex);
        return FALSE;
    }
    g_atlas_tex = tex;
    g_atlas_device = dev;
    log_msg("Atlas %dx%d dev=%p\n", ATLAS_SIZE, ATLAS_SIZE, (void*)dev);
    return TRUE;
}

static void track_texture(IDirect3DTexture9* tex, IDirect3DDevice9* dev) {
    for (unsigned i = 0; i < MAX_TRACKED_TEX; ++i) {
        if (g_created_tex[i] == tex) {
            g_created_tex_dev[i] = dev;
            return;
        }
    }
    unsigned i = g_next_created_tex++ % MAX_TRACKED_TEX;
    g_created_tex[i] = tex;
    g_created_tex_dev[i] = dev;
}

/* The tracking table is bounded and weak. Refresh ownership from the live COM object. */
static BOOL texture_belongs_to(IDirect3DTexture9* tex, IDirect3DDevice9* dev) {
    if (!tex || !dev) return FALSE;
    IDirect3DDevice9* owner = NULL;
    HRESULT hr = IDirect3DTexture9_GetDevice(tex, &owner);
    BOOL matches = SUCCEEDED(hr) && owner == dev;
    if (SUCCEEDED(hr) && owner) {
        track_texture(tex, owner);
        IDirect3DDevice9_Release(owner);
    }
    return matches;
}

static int font_slot(void* font) {
    int i = 0;
    while (i < g_num_fonts && g_fonts[i].cbm_ptr != font) ++i;
    if (i == SUB_FONT_SLOT) return -1;
    FontSlot* fs = &g_fonts[i];
    int height = FIELD(int32_t, font, 0x808);
    int bold = FIELD(int32_t, font, 0x804) != 0;
    char initial = FIELD(char, font, 0x810);
    int franklin = initial == 'F' || initial == 'f';
    if (height <= 0 || height > 128) return -1;
    if (i == g_num_fonts) {
        ++g_num_fonts;
        fs->cbm_ptr = font;
    }
    if (fs->height != height || fs->bold != bold || fs->is_franklin != franklin ||
        !fs->hfont_latin || !fs->hfont_cjk) {
        if (fs->height) discard_atlas();
        fs->height = height;
        fs->bold = bold;
        fs->is_franklin = franklin;
        init_gdi_font_slot(fs);
    }
    return g_mem_dc && fs->hfont_latin && fs->hfont_cjk ? i : -1;
}

static BOOL is_utf8(const char* text) {
    return MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text, -1, NULL, 0) != 0;
}

static uint32_t read_char(const unsigned char** p, BOOL utf8) {
    if (utf8) return next_codepoint(p);
    unsigned char byte = *(*p)++;
    return byte < 0x80 ? byte : kCP1251[byte - 0x80];
}

static BOOL hidden_brace(uint32_t cp, uint32_t flags) {
    return (flags & HIDE_BRACES) && (cp == '{' || cp == '}');
}

static int advance(int slot, uint32_t cp) {
    if (cp < 0x20 && cp != '\t') return 0;
    GlyphEntry* g = get_glyph(slot, cp == '\t' ? ' ' : cp, 0);
    int width = g ? g->advance : g_fonts[slot].height / 2;
    return cp == '\t' ? width * 4 : width;
}

typedef struct {
    const unsigned char* start;
    const unsigned char* end;
    int width;
} WrappedLine;

static int layout_text(int slot, const char* text, BOOL utf8, int max_width, BOOL wrap,
                       uint32_t flags, WrappedLine* lines, int capacity) {
    const unsigned char* p = (const unsigned char*)text;
    int count = 0;
    if (max_width < 1) max_width = 1;
    while (count < capacity) {
        const unsigned char* start = p;
        const unsigned char* last_break = NULL;
        const unsigned char* trimmed_break = NULL;
        const unsigned char* spaces = NULL;
        int width = 0, break_width = 0, spaces_width = 0;
        uint32_t prev = 0;
        BOOL has_cjk = FALSE;
        BOOL split = FALSE;
        while (*p && *p != '\n') {
            const unsigned char* at = p;
            uint32_t cp = read_char(&p, utf8);
            if (cp == '\r') continue;
            if (hidden_brace(cp, flags)) {
                /* Keep color transitions in the emitted span even after trailing blanks. */
                spaces = NULL;
                continue;
            }
            int step = advance(slot, cp);
            BOOL blank = cp == ' ' || cp == '\t';
            BOOL cjk = is_cjk_breakable(cp);
            BOOL prev_cjk = is_cjk_breakable(prev);
            BOOL legal = prev && !is_no_line_start(cp) && !is_no_line_end(prev);
            if (wrap && width <= max_width && legal && (blank || spaces || cjk || prev_cjk)) {
                last_break = at;
                trimmed_break = spaces ? spaces : at;
                break_width = spaces ? spaces_width : width;
            }
            if (wrap && !blank && width + step > max_width && prev &&
                (last_break || has_cjk || cjk || prev_cjk)) {
                if (last_break) {
                    lines[count++] = (WrappedLine){start, trimmed_break, break_width};
                    p = last_break;
                } else {
                    /* prev guarantees at > start, even in a box narrower than one glyph. */
                    lines[count++] = (WrappedLine){start, spaces ? spaces : at,
                                                   spaces ? spaces_width : width};
                    p = at;
                }
                while (*p == ' ' || *p == '\t') ++p;
                split = TRUE;
                break;
            }
            if (blank) {
                if (!spaces) {
                    spaces = at;
                    spaces_width = width;
                }
            } else {
                spaces = NULL;
            }
            width += step;
            prev = cp;
            has_cjk = has_cjk || cjk;
        }
        if (split) continue;
        if (wrap && width > max_width && spaces)
            lines[count++] = (WrappedLine){start, spaces, spaces_width};
        else
            lines[count++] = (WrappedLine){start, p, width};
        if (!*p) break;
        ++p;
    }
    return count;
}

static BOOL prepare_glyphs(int slot, const char* text, BOOL utf8, uint32_t flags) {
    const unsigned char* p = (const unsigned char*)text;
    while (*p) {
        uint32_t cp = read_char(&p, utf8);
        if (cp <= 0x20 || hidden_brace(cp, flags)) continue;
        GlyphEntry* g = get_glyph(slot, cp, 1);
        if (!g || !g->uploaded) return FALSE;
    }
    return TRUE;
}

static BOOL prepare_atlas(IDirect3DDevice9* dev, int slot, const char* text, BOOL utf8, uint32_t flags) {
    if (!ensure_atlas(dev)) return FALSE;
    if (prepare_glyphs(slot, text, utf8, flags)) return TRUE;
    if (!g_atlas_full) return FALSE;
    for (int i = 0; i < g_num_fonts; ++i)
        if (g_fonts[i].batch_device == dev) return FALSE;
    discard_atlas();
    return ensure_atlas(dev) && prepare_glyphs(slot, text, utf8, flags);
}
typedef struct {
    void* font;
    IDirect3DDevice9* device;
    IDirect3DTexture9* texture;
    int slot;
    BOOL batch;
    uint32_t color;
} FontDraw;

static void font_color(FontDraw* draw, uint32_t color) {
    draw->color = color;
    if (draw->batch) FIELD(uint32_t, draw->font, 0xA38) = color;
    else ((EngColor)VA_ENG_SET_COLOR)(&color);
}

static void flush_font(const FontDraw* draw) {
    if (!*(const int32_t*)VA_QUAD_COUNT) {
        ((EngEnd)VA_ENG_END)();
        return;
    }
    DeviceHooks* hooks = device_hooks(draw->device);
    IDirect3DTexture9* previous = g_draw_font_texture;
    g_draw_font_texture = draw->texture;
    /* RenderTexture_c may skip an identical cached wrapper. Bind explicitly for this submission. */
    IDirect3DDevice9_SetTexture(draw->device, 0, (IDirect3DBaseTexture9*)draw->texture);
    ((EngEnd)VA_ENG_END)();
    hooks->set_texture(draw->device, 0, (IDirect3DBaseTexture9*)draw->texture);
    g_draw_font_texture = previous;
}

static void emit_glyph(FontDraw* draw, int x, int y, uint32_t cp) {
    GlyphEntry* g = get_glyph(draw->slot, cp, 0);
    if (!g || !g->uploaded || !g->bmp_w || !g->bmp_h) return;
    int left = x + g->off_x, top = y + g->off_y;
    int right = left + g->bmp_w, bottom = top + g->bmp_h;
    const RECT* clip = (const RECT*)VA_CLIP_RECT;
    RECT glyph = {left, top, right, bottom};
    RECT clipped;
    if (!IntersectRect(&clipped, &glyph, clip)) return;

    float du = (g->u1 - g->u0) / g->bmp_w;
    float dv = (g->v1 - g->v0) / g->bmp_h;
    float u0 = g->u0 + (clipped.left - left) * du;
    float v0 = g->v0 + (clipped.top - top) * dv;
    float u1 = g->u1 - (right - clipped.right) * du;
    float v1 = g->v1 - (bottom - clipped.bottom) * dv;
    float z = (float)*(const int32_t*)VA_Z_DEPTH_INT - *(const float*)VA_Z_BIAS_FLT;
    float xs[] = {clipped.left, clipped.left, clipped.right, clipped.right, clipped.right, clipped.left};
    float ys[] = {clipped.bottom, clipped.top, clipped.top, clipped.top, clipped.bottom, clipped.bottom};
    float us[] = {u0, u0, u1, u1, u1, u0};
    float vs[] = {v1, v0, v0, v0, v1, v1};

    int32_t* count = (int32_t*)VA_QUAD_COUNT;
    if (!draw->batch && *count >= 0x2AA) {
        flush_font(draw);
        ((EngInt)VA_ENG_BEGIN)(4);
        font_color(draw, draw->color);
        *count = 0;
    }
    for (unsigned i = 0; i < ARRAY_COUNT(xs); ++i) {
        if (draw->batch) {
            FIELD(float, draw->font, 0xA3C) = us[i];
            FIELD(float, draw->font, 0xA40) = vs[i];
            ((PushBatchVert)VA_CBMFONT_PUSH_BATCH_V)(draw->font, xs[i], ys[i], z);
        } else {
            ((EngUV)VA_ENG_UV)(us[i], vs[i]);
            ((EngXYZ)VA_ENG_XYZ)(xs[i], ys[i], z);
        }
    }
    ++*count;
}

static void draw_font_pass(FontDraw* draw, const WrappedLine* lines, int count, const RECT* box,
                           BOOL utf8, uint32_t flags, uint32_t main, uint32_t narration,
                           BOOL rect_mode, int dx, int dy) {
    if (!draw->batch) {
        ((EngTexture)VA_ENG_SET_TEXTURE)(FIELD(void*, draw->font, 0xA10));
        if (rect_mode) {
            ((EngInt)VA_ENG_SET_COMBINE)(2);
            ((EngBool)VA_ENG_SET_FILTER)(false);
            ((EngInt)VA_ENG_SET_BLEND_OP)(1);
            ((EngBlend)VA_ENG_SET_BLEND)(5, 6);
        }
    }
    font_color(draw, main);
    if (!draw->batch) ((EngInt)VA_ENG_BEGIN)(4);
    *(int32_t*)VA_QUAD_COUNT = 0;

    for (int i = 0; i < count; ++i) {
        int x = box->left + dx;
        int y = box->top + dy + i * g_fonts[draw->slot].height;
        if (rect_mode && (flags & 2)) x = box->right + dx - lines[i].width;
        else if (rect_mode && (flags & 1))
            x += (box->right - box->left - lines[i].width) / 2;

        const unsigned char* p = lines[i].start;
        while (p < lines[i].end) {
            uint32_t cp = read_char(&p, utf8);
            if (narration && cp == '{') font_color(draw, narration);
            if (!hidden_brace(cp, flags)) {
                if (cp > 0x20) emit_glyph(draw, x, y, cp);
                x += advance(draw->slot, cp);
            }
            if (narration && cp == '}') font_color(draw, main);
        }
    }
    if (!draw->batch) {
        flush_font(draw);
    } else {
        RECT bounds = *box;
        OffsetRect(&bounds, dx, dy);
        RECT* batch_bounds = &FIELD(RECT, draw->font, 0xA44);
        UnionRect(batch_bounds, batch_bounds, &bounds);
    }
}

static void measure_rect(RECT* rect, const WrappedLine* lines, int count, int height, uint32_t flags) {
    int width = 0;
    for (int i = 0; i < count; ++i)
        if (width < lines[i].width) width = lines[i].width;
    if (flags & 2) {
        if (rect->right - rect->left < width) rect->left = rect->right - width;
    } else if (flags & 1) {
        rect->left = (rect->left + rect->right - width) / 2;
        rect->right = rect->left + width;
    } else if (!(flags & 0x4000) || width > rect->right - rect->left) {
        rect->right = rect->left + width;
    }
    height *= count;
    if (flags & 8) rect->top = rect->bottom - height;
    else if (flags & 4) {
        rect->top = (rect->top + rect->bottom - height) / 2;
        rect->bottom = rect->top + height;
    } else rect->bottom = rect->top + height;
}

static int __fastcall HookLoad(void* font, void* edx, const char* name, int size, int bold) {
    (void)edx;
    int result = g_orig_load(font, name, size, bold);
    if (result) {
        EnterCriticalSection(&g_cs);
        int slot = font_slot(font);
        if (slot >= 0) {
            void* render = FIELD(void*, font, 0xA10);
            g_fonts[slot].orig_d3d_tex = render ? FIELD(IDirect3DTexture9*, render, 0x4C) : NULL;
            g_fonts[slot].batch_device = NULL;
            log_msg("CBMFont::Load slot=%d font=%p name=%.255s requested=%d height=%d bold=%d texture=%p\n",
                    slot, font, name ? name : "", size, g_fonts[slot].height, bold,
                    (void*)g_fonts[slot].orig_d3d_tex);
        }
        LeaveCriticalSection(&g_cs);
    }
    return result;
}

static void __fastcall HookCalc(void* font, void* edx, RECT* rect, const char* text, uint32_t flags) {
    (void)edx;
    if (!rect || !text) return;
    EnterCriticalSection(&g_cs);
    int slot = g_original_font_draw ? -1 : font_slot(font);
    if (slot >= 0 && device_hooks(*(IDirect3DDevice9**)VA_D3D_DEVICE)) {
        WrappedLine lines[MAX_WRAP_LINES];
        int count = layout_text(slot, text, is_utf8(text), rect->right - rect->left,
                                (flags & 0x10) != 0, flags, lines, MAX_WRAP_LINES);
        measure_rect(rect, lines, count, g_fonts[slot].height, flags);
    } else {
        g_orig_calc(font, rect, text, flags);
    }
    LeaveCriticalSection(&g_cs);
}

static BOOL draw_font(void* font, RECT* rect, uint32_t color, const char* text, uint32_t flags,
                      uint32_t shadow, uint32_t narration, BOOL rect_mode) {
    IDirect3DDevice9* dev = *(IDirect3DDevice9**)VA_D3D_DEVICE;
    if (g_original_font_draw || !device_hooks(dev)) return FALSE;
    int slot = font_slot(font);
    void* wrapper = FIELD(void*, font, 0xA10);
    IDirect3DTexture9* tex = wrapper ? FIELD(IDirect3DTexture9*, wrapper, 0x4C) : NULL;
    if (slot < 0 || !texture_belongs_to(tex, dev)) return FALSE;
    BOOL batch = FIELD(int32_t, font, 0xA1C) != 0;
    FontSlot* fs = &g_fonts[slot];
    if (!batch || !FIELD(int32_t, font, 0xA28)) fs->batch_device = NULL;
    BOOL utf8 = is_utf8(text);
    BOOL ready = prepare_atlas(dev, slot, text, utf8, flags);
    /* A queued batch must retain its UV convention even if a later glyph cannot be uploaded. */
    if (!ready && !(batch && fs->batch_device == dev && g_atlas_device == dev)) return FALSE;
    if (batch) {
        fs->batch_device = dev;
        fs->orig_d3d_tex = tex;
    }

    WrappedLine lines[MAX_WRAP_LINES];
    int count = layout_text(slot, text, utf8, rect->right - rect->left,
                            rect_mode, flags, lines, MAX_WRAP_LINES);
    if (flags & 0x400) {
        measure_rect(rect, lines, count, fs->height, flags);
        if (rect_mode)
            count = layout_text(slot, text, utf8, rect->right - rect->left, TRUE,
                                flags, lines, MAX_WRAP_LINES);
    } else if (!rect_mode) {
        measure_rect(rect, lines, count, fs->height, 0);
    }

    FontDraw draw = {font, dev, tex, slot, batch, color};
    if (shadow && shadow == narration) {
        for (int dy = -1; dy <= 1; ++dy)
            for (int dx = -1; dx <= 1; ++dx)
                if (dx && dy) draw_font_pass(&draw, lines, count, rect, utf8, flags, shadow, 0, rect_mode, dx, dy);
    } else if (shadow) {
        draw_font_pass(&draw, lines, count, rect, utf8, flags, shadow, 0, rect_mode, 1, 1);
    }
    draw_font_pass(&draw, lines, count, rect, utf8, flags, color, narration, rect_mode, 0, 0);
    return TRUE;
}

static void __fastcall HookSimple(void* font, void* edx, int x, int y, uint32_t color,
                                  const char* text, uint32_t flags, uint32_t shadow, uint32_t narration) {
    (void)edx;
    if (!text || !*text) return;
    EnterCriticalSection(&g_cs);
    RECT rect = {x, y, x, y};
    if (!draw_font(font, &rect, color, text, flags, shadow, narration, FALSE)) {
        BOOL previous = g_original_font_draw;
        g_original_font_draw = TRUE;
        g_orig_simple(font, x, y, color, text, flags, shadow, narration);
        g_original_font_draw = previous;
    }
    LeaveCriticalSection(&g_cs);
}

static void __fastcall HookRect(void* font, void* edx, RECT* rect, uint32_t color, const char* text,
                                uint32_t flags, uint32_t shadow, uint32_t narration) {
    (void)edx;
    if (!rect || !text || !*text) return;
    EnterCriticalSection(&g_cs);
    if (!draw_font(font, rect, color, text, flags, shadow, narration, TRUE)) {
        BOOL previous = g_original_font_draw;
        g_original_font_draw = TRUE;
        g_orig_rect(font, rect, color, text, flags, shadow, narration);
        g_original_font_draw = previous;
    }
    LeaveCriticalSection(&g_cs);
}
typedef struct {
    float x, y, z, rhw;
    D3DCOLOR color;
    float u, v;
} OverlayVertex;

typedef struct {
    IDirect3DDevice9* device;
    unsigned count;
    OverlayVertex vertices[384];
} OverlayBatch;

static HRESULT submit_overlay(OverlayBatch* batch) {
    if (!batch->count) return D3D_OK;
    HRESULT hr = IDirect3DDevice9_DrawPrimitiveUP(batch->device, D3DPT_TRIANGLELIST,
                                                 batch->count / 3, batch->vertices, sizeof(OverlayVertex));
    batch->count = 0;
    return hr;
}

static HRESULT overlay_quad(OverlayBatch* batch, float x, float y, float width, float height,
                            D3DCOLOR color, float u0, float v0, float u1, float v1) {
    /* XYZRHW uses D3D9's pixel-center convention. */
    x -= 0.5f;
    y -= 0.5f;
    OverlayVertex vertices[] = {
        {x,         y,          0, 1, color, u0, v0},
        {x + width, y,          0, 1, color, u1, v0},
        {x,         y + height, 0, 1, color, u0, v1},
        {x,         y + height, 0, 1, color, u0, v1},
        {x + width, y,          0, 1, color, u1, v0},
        {x + width, y + height, 0, 1, color, u1, v1}
    };
    if (batch->count + ARRAY_COUNT(vertices) > ARRAY_COUNT(batch->vertices)) {
        HRESULT hr = submit_overlay(batch);
        if (FAILED(hr)) return hr;
    }
    memcpy(batch->vertices + batch->count, vertices, sizeof(vertices));
    batch->count += ARRAY_COUNT(vertices);
    return D3D_OK;
}

static HRESULT overlay_text(OverlayBatch* batch, const WrappedLine* line, int x, int y,
                            int dx, int dy, D3DCOLOR color) {
    const unsigned char* p = line->start;
    while (p < line->end) {
        uint32_t cp = read_char(&p, TRUE);
        GlyphEntry* g = cp > 0x20 ? get_glyph(SUB_FONT_SLOT, cp, 0) : NULL;
        if (g && g->uploaded && g->bmp_w && g->bmp_h) {
            HRESULT hr = overlay_quad(batch, x + dx + g->off_x, y + dy + g->off_y,
                                      g->bmp_w, g->bmp_h, color, g->u0, g->v0, g->u1, g->v1);
            if (FAILED(hr)) return hr;
        }
        x += advance(SUB_FONT_SLOT, cp);
    }
    return D3D_OK;
}

static HRESULT draw_subtitle(IDirect3DDevice9* dev, const RECT* dst, const Sp2SubtitleCue* cue,
                             HRESULT* restore_result) {
    *restore_result = D3D_OK;
    D3DVIEWPORT9 viewport;
    RECT scissor, clip;
    DWORD scissor_enabled;
    HRESULT hr = IDirect3DDevice9_GetViewport(dev, &viewport);
    if (FAILED(hr)) return hr;
    hr = IDirect3DDevice9_GetScissorRect(dev, &scissor);
    if (FAILED(hr)) return hr;
    hr = IDirect3DDevice9_GetRenderState(dev, D3DRS_SCISSORTESTENABLE, &scissor_enabled);
    if (FAILED(hr)) return hr;
    RECT visible = {viewport.X, viewport.Y, viewport.X + viewport.Width, viewport.Y + viewport.Height};
    if (!IntersectRect(&clip, &visible, dst) ||
        (scissor_enabled && !IntersectRect(&clip, &clip, &scissor)) ||
        clip.right - clip.left < 24 || clip.bottom - clip.top < 24)
        return S_FALSE;

    int width = clip.right - clip.left, height = clip.bottom - clip.top;
    int font_height = height / 22;
    if (font_height < 14) font_height = 14;
    if (font_height > 48) font_height = 48;
    FontSlot* font = &g_fonts[SUB_FONT_SLOT];
    if (font->height != font_height || !font->hfont_cjk || !font->hfont_latin) {
        if (font->height && font->height != font_height) {
            for (int i = 0; i < g_num_fonts; ++i)
                if (g_fonts[i].batch_device == dev) return S_FALSE;
            discard_atlas();
        }
        font->height = font_height;
        font->bold = 1;
        init_gdi_font_slot(font);
    }
    if (!prepare_atlas(dev, SUB_FONT_SLOT, cue->utf8, TRUE, 0)) return E_FAIL;

    int pad = font_height / 4, margin = font_height / 2;
    int leading = font_height + 3;
    WrappedLine lines[32];
    int count = layout_text(SUB_FONT_SLOT, cue->utf8, TRUE, width - 2 * (pad + margin),
                            TRUE, 0, lines, ARRAY_COUNT(lines));
    int content_width = 0;
    for (int i = 0; i < count; ++i)
        if (lines[i].width > content_width) content_width = lines[i].width;
    int bar_width = content_width + 2 * pad;
    if (bar_width > width - 2 * margin) bar_width = width - 2 * margin;
    int bar_height = count * leading + 2 * pad;
    if (bar_width <= 0 || bar_height > height - 2 * margin) return S_FALSE;
    int x = clip.left + (width - bar_width) / 2;
    int y = clip.top + height * 94 / 100 - bar_height;
    if (cue->placement == SP2_SUB_TOP_RIGHT) {
        x = clip.left + width * 95 / 100 - bar_width;
        y = clip.top + height * 18 / 100;
    } else if (cue->placement == SP2_SUB_ABOVE_LEFT) {
        x = clip.left + width * 35 / 1000;
        y = clip.top + height * 81 / 100 - bar_height;
    }
    if (x < clip.left) x = clip.left;
    if (x > clip.right - bar_width) x = clip.right - bar_width;
    if (y < clip.top) y = clip.top;
    if (y > clip.bottom - bar_height) y = clip.bottom - bar_height;

    IDirect3DStateBlock9* state = NULL;
    IDirect3DVertexBuffer9* stream = NULL;
    UINT stream_frequency, stream_offset = 0, stream_stride = 0;
    hr = IDirect3DDevice9_GetStreamSourceFreq(dev, 0, &stream_frequency);
    if (FAILED(hr)) return hr;
    hr = IDirect3DDevice9_GetStreamSource(dev, 0, &stream, &stream_offset, &stream_stride);
    if (FAILED(hr)) return hr;
    hr = IDirect3DDevice9_CreateStateBlock(dev, D3DSBT_ALL, &state);
    if (SUCCEEDED(hr)) hr = IDirect3DStateBlock9_Capture(state);
    if (FAILED(hr)) {
        if (state) IDirect3DStateBlock9_Release(state);
        if (stream) IDirect3DVertexBuffer9_Release(stream);
        return hr;
    }
    OverlayBatch batch;
    batch.device = dev;
    batch.count = 0;

#define D3D_CALL(call) do { hr = (call); if (FAILED(hr)) goto restore; } while (0)
#define RS(state_id, value) D3D_CALL(IDirect3DDevice9_SetRenderState(dev, state_id, value))
#define TSS(stage, state_id, value) D3D_CALL(IDirect3DDevice9_SetTextureStageState(dev, stage, state_id, value))
#define SS(state_id, value) D3D_CALL(IDirect3DDevice9_SetSamplerState(dev, 0, state_id, value))

    D3D_CALL(IDirect3DDevice9_SetPixelShader(dev, NULL));
    D3D_CALL(IDirect3DDevice9_SetVertexShader(dev, NULL));
    D3D_CALL(IDirect3DDevice9_SetFVF(dev, D3DFVF_XYZRHW | D3DFVF_DIFFUSE | D3DFVF_TEX1));
    D3D_CALL(IDirect3DDevice9_SetStreamSourceFreq(dev, 0, 1));
    D3D_CALL(IDirect3DDevice9_SetScissorRect(dev, &clip));
    RS(D3DRS_SCISSORTESTENABLE, TRUE);
    RS(D3DRS_ZENABLE, D3DZB_FALSE);
    RS(D3DRS_ZWRITEENABLE, FALSE);
    RS(D3DRS_STENCILENABLE, FALSE);
    RS(D3DRS_CULLMODE, D3DCULL_NONE);
    RS(D3DRS_FILLMODE, D3DFILL_SOLID);
    RS(D3DRS_FOGENABLE, FALSE);
    RS(D3DRS_LIGHTING, FALSE);
    RS(D3DRS_CLIPPLANEENABLE, 0);
    RS(D3DRS_ALPHATESTENABLE, FALSE);
    RS(D3DRS_ALPHABLENDENABLE, TRUE);
    RS(D3DRS_SEPARATEALPHABLENDENABLE, FALSE);
    RS(D3DRS_BLENDOP, D3DBLENDOP_ADD);
    RS(D3DRS_SRCBLEND, D3DBLEND_SRCALPHA);
    RS(D3DRS_DESTBLEND, D3DBLEND_INVSRCALPHA);
    RS(D3DRS_COLORWRITEENABLE, 0x0f);
    RS(D3DRS_SRGBWRITEENABLE, FALSE);
    RS(D3DRS_WRAP0, 0);
    TSS(1, D3DTSS_COLOROP, D3DTOP_DISABLE);
    TSS(1, D3DTSS_ALPHAOP, D3DTOP_DISABLE);
    TSS(0, D3DTSS_TEXCOORDINDEX, 0);
    TSS(0, D3DTSS_TEXTURETRANSFORMFLAGS, D3DTTFF_DISABLE);
    TSS(0, D3DTSS_RESULTARG, D3DTA_CURRENT);
    TSS(0, D3DTSS_COLORARG1, D3DTA_DIFFUSE);
    TSS(0, D3DTSS_ALPHAARG1, D3DTA_DIFFUSE);
    TSS(0, D3DTSS_COLOROP, D3DTOP_SELECTARG1);
    TSS(0, D3DTSS_ALPHAOP, D3DTOP_SELECTARG1);
    D3D_CALL(IDirect3DDevice9_SetTexture(dev, 0, NULL));
    D3D_CALL(overlay_quad(&batch, x, y, bar_width, bar_height, 0xa8181820u, 0, 0, 0, 0));
    D3D_CALL(submit_overlay(&batch));

    D3D_CALL(IDirect3DDevice9_SetTexture(dev, 0, (IDirect3DBaseTexture9*)g_atlas_tex));
    SS(D3DSAMP_ADDRESSU, D3DTADDRESS_CLAMP);
    SS(D3DSAMP_ADDRESSV, D3DTADDRESS_CLAMP);
    SS(D3DSAMP_MINFILTER, D3DTEXF_LINEAR);
    SS(D3DSAMP_MAGFILTER, D3DTEXF_LINEAR);
    SS(D3DSAMP_MIPFILTER, D3DTEXF_NONE);
    SS(D3DSAMP_SRGBTEXTURE, FALSE);
    TSS(0, D3DTSS_COLORARG2, D3DTA_TEXTURE);
    TSS(0, D3DTSS_ALPHAARG2, D3DTA_TEXTURE);
    TSS(0, D3DTSS_COLOROP, D3DTOP_MODULATE);
    TSS(0, D3DTSS_ALPHAOP, D3DTOP_MODULATE);
    for (int i = 0; i < count; ++i) {
        int line_x = x + (bar_width - lines[i].width) / 2;
        int line_y = y + pad + i * leading;
        for (int dy = -1; dy <= 1; ++dy)
            for (int dx = -1; dx <= 1; ++dx)
                if (dx || dy) D3D_CALL(overlay_text(&batch, &lines[i], line_x, line_y, dx, dy, 0xe0000000u));
        D3D_CALL(overlay_text(&batch, &lines[i], line_x, line_y, 0, 0, 0xffffffffu));
    }
    D3D_CALL(submit_overlay(&batch));

restore:
    *restore_result = IDirect3DStateBlock9_Apply(state);
    /* DrawPrimitiveUP clears stream 0. Explicitly restore it even on a failed draw. */
    HRESULT stream_hr = IDirect3DDevice9_SetStreamSource(dev, 0, stream, stream_offset, stream_stride);
    HRESULT frequency_hr = IDirect3DDevice9_SetStreamSourceFreq(dev, 0, stream_frequency);
    HRESULT viewport_hr = IDirect3DDevice9_SetViewport(dev, &viewport);
    HRESULT scissor_hr = IDirect3DDevice9_SetScissorRect(dev, &scissor);
    if (SUCCEEDED(*restore_result)) {
        if (FAILED(stream_hr)) *restore_result = stream_hr;
        else if (FAILED(frequency_hr)) *restore_result = frequency_hr;
        else if (FAILED(viewport_hr)) *restore_result = viewport_hr;
        else if (FAILED(scissor_hr)) *restore_result = scissor_hr;
    }
    IDirect3DStateBlock9_Release(state);
    if (stream) IDirect3DVertexBuffer9_Release(stream);
    return hr;
#undef SS
#undef TSS
#undef RS
#undef D3D_CALL
}

static BOOL same_basename(const char* filename, const char* expected) {
    if (!filename) return FALSE;
    const char* last = filename;
    for (const char* p = filename; *p; ++p)
        if (*p == '/' || *p == '\\') last = p + 1;
    while (*last && *expected) {
        unsigned char cp = (unsigned char)*last++;
        if (cp >= 'A' && cp <= 'Z') cp += 'a' - 'A';
        if (cp != (unsigned char)*expected++) return FALSE;
    }
    return !*last && !*expected;
}

static const char* movie_basename(const char* filename) {
    for (unsigned i = 0; i < ARRAY_COUNT(kSubtitleCues); ++i)
        if (same_basename(filename, kSubtitleCues[i].basename)) return kSubtitleCues[i].basename;
    if (same_basename(filename, "death_dogs.ogm")) return "death_dogs.ogm";
    return NULL;
}

static void __fastcall HookMovieFile(void* dialog, void* edx, const char* filename) {
    (void)edx;
    const char* name = movie_basename(filename);
    g_orig_movie(dialog, filename);
    void* control = FIELD(void*, dialog, 0x94);
    void* tex = control ? FIELD(void*, control, 0x94) : NULL;
    EnterCriticalSection(&g_cs);
    forget_movie();
    if (name) {
        BOOL theora = tex && FIELD(uintptr_t, tex, 0) == VA_THEORA_VTABLE;
        log_msg("OGM file=%s texture=%p theora=%d\n", name, tex, theora);
        if (theora) {
            g_movie_name = name;
            g_movie_texture = tex;
        }
    }
    LeaveCriticalSection(&g_cs);
}

static void* __fastcall HookTheoraDelete(void* texture, void* edx, uint32_t flags) {
    (void)edx;
    EnterCriticalSection(&g_cs);
    if (texture == g_movie_texture) forget_movie();
    LeaveCriticalSection(&g_cs);
    return g_orig_delete(texture, flags);
}

static void __cdecl HookDrawYuv(const RECT* dst, const RECT* src, void* texture) {
    g_orig_yuv(dst, src, texture);
    EnterCriticalSection(&g_cs);
    if (!dst || !g_movie_name || texture != g_movie_texture) goto done;
    IDirect3DDevice9* dev = *(IDirect3DDevice9**)VA_D3D_DEVICE;
    if (!device_hooks(dev) || (g_movie_device && g_movie_device != dev)) goto done;
    int slot = FIELD(int32_t, texture, 0x58);
    float fps = FIELD(float, texture, 0x7C);
    int frame = slot >= 0 && slot <= 1 ? FIELD(int32_t, texture, 0x5C + 4 * slot) : -1;
    double t = slot >= 0 && slot <= 1 && fps > 0.1f ? (double)frame / fps : -1.0;
    if (t < 0) goto done;

    IDirect3DTexture9* y_plane = FIELD(IDirect3DTexture9*, texture, 0x4C + 4 * slot);
    if (!texture_belongs_to(y_plane, dev)) goto done;
    g_movie_device = dev;
    if (!g_logged_movie_frame) {
        g_logged_movie_frame = TRUE;
        log_msg("OGM YUV file=%s dev=%p slot=%d fps=%.3f frame=%d t=%.3f dst=(%ld,%ld,%ld,%ld)\n",
                g_movie_name, (void*)dev, slot, fps, frame, t, dst->left, dst->top, dst->right, dst->bottom);
    }

    for (unsigned i = 0; i < ARRAY_COUNT(kSubtitleCues); ++i) {
        const Sp2SubtitleCue* cue = &kSubtitleCues[i];
        if (strcmp(cue->basename, g_movie_name) || !(t >= cue->t0 && t < cue->t1)) continue;
        HRESULT restored;
        HRESULT hr = draw_subtitle(dev, dst, cue, &restored);
        if (!g_logged_subtitle || FAILED(restored)) {
            g_logged_subtitle = TRUE;
            log_msg("OGM subtitle file=%s frame=%d t=%.3f draw=%08lX restore=%08lX\n",
                    g_movie_name, frame, t, (unsigned long)hr, (unsigned long)restored);
        }
        if (FAILED(restored)) forget_movie();
        break;
    }
done:
    LeaveCriticalSection(&g_cs);
}
typedef struct {
    const char* name;
    uintptr_t va;
    size_t length;
    int relative_offset;   /* Offset of a rel32 CALL/JMP opcode, or -1. */
    unsigned char expected[16];
    void* replacement;
    void* original_out;
} EngineHook;

#define HOOK(name, va, length, rel, replacement, original, ...) \
    {name, va, length, rel, {__VA_ARGS__}, (void*)replacement, &original}

static const EngineHook kEngineHooks[] = {
    HOOK("CBMFont::Load", 0x00541CD0u, 6, -1, HookLoad, g_orig_load,
         0x81,0xEC,0x08,0x01,0x00,0x00,0xA1,0xD0,0xCD,0xA2,0x00,0x33,0xC4,0x56,0x57,0x8B),
    HOOK("CBMFont::CalcRect", 0x00541AC0u, 7, -1, HookCalc, g_orig_calc,
         0x83,0xEC,0x10,0x8B,0x54,0x24,0x18,0x55,0x8B,0x6C,0x24,0x18,0x56,0x57,0x89,0x4C),
    HOOK("CBMFont::DrawStringSimple", 0x00542450u, 7, -1, HookSimple, g_orig_simple,
         0x83,0xEC,0x20,0x8B,0x44,0x24,0x28,0x53,0x8B,0x5C,0x24,0x34,0x55,0x56,0x8B,0x74),
    HOOK("CBMFont::DrawTextRect", 0x005428A0u, 7, -1, HookRect, g_orig_rect,
         0x8B,0x44,0x24,0x10,0x83,0xEC,0x1C,0xF6,0xC4,0x04,0x53,0x8B,0x5C,0x24,0x2C,0x55),
    HOOK("SetMovieDialogFile", 0x004E2FB0u, 9, -1, HookMovieFile, g_orig_movie,
         0x56,0x8B,0xF1,0x8B,0x8E,0x94,0x00,0x00,0x00,0x85,0xC9,0x74,0x6C,0x8B,0x44,0x24),
    HOOK("RenderTheoraTexture_c::DeletingDtor", 0x006B9CB0u, 8, 3, HookTheoraDelete, g_orig_delete,
         0x56,0x8B,0xF1,0xE8,0xC8,0xEF,0xFF,0xFF,0xF6,0x44,0x24,0x08,0x01,0x74,0x09,0x56),
    HOOK("DrawVideoYuvQuad", 0x00544040u, 7, -1, HookDrawYuv, g_orig_yuv,
         0x8B,0x4C,0x24,0x0C,0x83,0xEC,0x10,0x85,0xC9,0x0F,0x84,0xE6,0x02,0x00,0x00,0x8B),
};
#undef HOOK

typedef struct {
    const char* name;
    uintptr_t va;
    unsigned char expected[16];
} EngineEntry;

#define ENTRY(name, va, ...) {name, va, {__VA_ARGS__}}
static const EngineEntry kRendererEntries[] = {
    ENTRY("CBMFont::PushBatchVert", VA_CBMFONT_PUSH_BATCH_V,
          0xF3,0x0F,0x10,0x44,0x24,0x04,0x8D,0x81,0x2C,0x0A,0x00,0x00,0xF3,0x0F,0x11,0x00),
    ENTRY("DrawSetTexture", VA_ENG_SET_TEXTURE,
          0xE8,0xAB,0x69,0x0A,0x00,0x80,0x78,0x08,0x00,0x75,0x3F,0x68,0xB3,0x00,0x00,0x00),
    ENTRY("DrawTextureCombine", VA_ENG_SET_COMBINE,
          0xE8,0x4B,0x69,0x0A,0x00,0x80,0x78,0x08,0x00,0x75,0x3F,0x68,0xBC,0x00,0x00,0x00),
    ENTRY("DrawSetTextureFilter", VA_ENG_SET_FILTER,
          0xE8,0xBB,0x62,0x0A,0x00,0x80,0x78,0x08,0x00,0x75,0x3F,0x68,0x36,0x01,0x00,0x00),
    ENTRY("DrawSetBlendOp", VA_ENG_SET_BLEND_OP,
          0xE8,0xEB,0x68,0x0A,0x00,0x80,0x78,0x08,0x00,0x75,0x35,0x68,0xC5,0x00,0x00,0x00),
    ENTRY("DrawSetBlend", VA_ENG_SET_BLEND,
          0xE8,0x8B,0x68,0x0A,0x00,0x80,0x78,0x08,0x00,0x75,0x35,0x68,0xCE,0x00,0x00,0x00),
    ENTRY("DrawColor", VA_ENG_SET_COLOR,
          0xE8,0xEB,0x57,0x0A,0x00,0x80,0x78,0x08,0x00,0x75,0x42,0x68,0xB9,0x01,0x00,0x00),
    ENTRY("DrawBegin", VA_ENG_BEGIN,
          0xE8,0x3B,0x56,0x0A,0x00,0x80,0x78,0x08,0x00,0x75,0x35,0x68,0xDD,0x01,0x00,0x00),
    ENTRY("DrawTexCoord0", VA_ENG_UV,
          0xE8,0x8B,0x58,0x0A,0x00,0x80,0x78,0x08,0x00,0x75,0x35,0x68,0xA6,0x01,0x00,0x00),
    ENTRY("DrawPosition", VA_ENG_XYZ,
          0xE8,0x5B,0x5A,0x0A,0x00,0x80,0x78,0x08,0x00,0x75,0x35,0x68,0x90,0x01,0x00,0x00),
    ENTRY("DrawEnd", VA_ENG_END,
          0xE8,0x2B,0x50,0x0A,0x00,0x80,0x78,0x08,0x00,0x75,0x35,0x68,0xC4,0x02,0x00,0x00),
};
#undef ENTRY

typedef struct {
    void* address;
    size_t length;
    DWORD protection;
} WriteRegion;

static void restore_regions(WriteRegion* regions, size_t count) {
    while (count) {
        WriteRegion* region = &regions[--count];
        DWORD unused;
        if (!VirtualProtect(region->address, region->length, region->protection, &unused))
            log_msg("VirtualProtect restore failed at %p error=%lu\n", region->address, GetLastError());
    }
}

static BOOL unlock_regions(WriteRegion* regions, size_t count, DWORD protection) {
    for (size_t i = 0; i < count; ++i) {
        WriteRegion* region = &regions[i];
        if (!VirtualProtect(region->address, region->length, protection, &region->protection)) {
            log_msg("VirtualProtect failed at %p error=%lu\n", region->address, GetLastError());
            restore_regions(regions, i);
            return FALSE;
        }
    }
    return TRUE;
}

static BOOL matches_entry(const char* name, uintptr_t address, const unsigned char expected[16]) {
    MEMORY_BASIC_INFORMATION info;
    const void* p = (const void*)address;
    if (!VirtualQuery(p, &info, sizeof(info)) || info.AllocationBase != (void*)0x00400000u ||
        info.State != MEM_COMMIT ||
        !(info.Protect & (PAGE_EXECUTE_READ | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY)) ||
        (info.Protect & PAGE_GUARD) ||
        address + 16 > (uintptr_t)info.BaseAddress + info.RegionSize ||
        memcmp(p, expected, 16) != 0) {
        log_msg("Entry mismatch %s VA=%08lX, engine hooks disabled\n", name, (unsigned long)address);
        return FALSE;
    }
    return TRUE;
}

static void put_rel32(unsigned char* insn, unsigned char opcode, uintptr_t target) {
    uint32_t displacement = (uint32_t)(target - ((uintptr_t)insn + 5));
    insn[0] = opcode;
    memcpy(insn + 1, &displacement, sizeof(displacement));
}

static BOOL build_trampoline(const EngineHook* hook, unsigned char* dst) {
    memcpy(dst, (const void*)hook->va, hook->length);
    if (hook->relative_offset >= 0) {
        unsigned offset = (unsigned)hook->relative_offset;
        if (offset + 5 > hook->length || (dst[offset] != 0xE8 && dst[offset] != 0xE9)) return FALSE;
        uint32_t displacement;
        memcpy(&displacement, dst + offset + 1, sizeof(displacement));
        uintptr_t target = hook->va + offset + 5 + displacement;
        if (target >= hook->va && target < hook->va + hook->length)
            target = (uintptr_t)dst + (target - hook->va);
        put_rel32(dst + offset, dst[offset], target);
    }
    put_rel32(dst + hook->length, 0xE9, hook->va + hook->length);
    return TRUE;
}

static BOOL install_engine_hooks(void) {
    enum { TRAMPOLINE_STRIDE = 32 };
    const HMODULE image = GetModuleHandleW(NULL);
    if ((uintptr_t)image != 0x00400000u) {
        log_msg("SP2 fixed base mismatch, engine hooks disabled\n");
        return FALSE;
    }
    const IMAGE_DOS_HEADER* dos = (const IMAGE_DOS_HEADER*)image;
    if (dos->e_magic != IMAGE_DOS_SIGNATURE || dos->e_lfanew <= 0 || dos->e_lfanew > 0x800)
        return FALSE;
    const IMAGE_NT_HEADERS32* nt = (const IMAGE_NT_HEADERS32*)((const char*)image + dos->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE || nt->FileHeader.Machine != IMAGE_FILE_MACHINE_I386 ||
        nt->OptionalHeader.Magic != IMAGE_NT_OPTIONAL_HDR32_MAGIC || nt->OptionalHeader.SizeOfImage != 0x0149A000u) {
        log_msg("SP2 image header mismatch, engine hooks disabled\n");
        return FALSE;
    }
    WriteRegion regions[ARRAY_COUNT(kEngineHooks)];
    for (unsigned i = 0; i < ARRAY_COUNT(kEngineHooks); ++i) {
        const EngineHook* hook = &kEngineHooks[i];
        if (!matches_entry(hook->name, hook->va, hook->expected)) return FALSE;
        regions[i] = (WriteRegion){(void*)hook->va, hook->length, 0};
    }
    for (unsigned i = 0; i < ARRAY_COUNT(kRendererEntries); ++i) {
        const EngineEntry* entry = &kRendererEntries[i];
        if (!matches_entry(entry->name, entry->va, entry->expected)) return FALSE;
    }

    size_t size = TRAMPOLINE_STRIDE * ARRAY_COUNT(kEngineHooks);
    unsigned char* trampolines = VirtualAlloc(NULL, size, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (!trampolines) return FALSE;
    for (unsigned i = 0; i < ARRAY_COUNT(kEngineHooks); ++i) {
        if (!build_trampoline(&kEngineHooks[i], trampolines + i * TRAMPOLINE_STRIDE)) {
            VirtualFree(trampolines, 0, MEM_RELEASE);
            return FALSE;
        }
    }
    DWORD old;
    if (!VirtualProtect(trampolines, size, PAGE_EXECUTE_READ, &old) ||
        !FlushInstructionCache(GetCurrentProcess(), trampolines, size) ||
        !unlock_regions(regions, ARRAY_COUNT(regions), PAGE_EXECUTE_READWRITE)) {
        VirtualFree(trampolines, 0, MEM_RELEASE);
        return FALSE;
    }
    for (unsigned i = 0; i < ARRAY_COUNT(kEngineHooks); ++i) {
        const EngineHook* hook = &kEngineHooks[i];
        unsigned char* trampoline = trampolines + i * TRAMPOLINE_STRIDE;
        memcpy(hook->original_out, &trampoline, sizeof(trampoline));
    }
    /* Direct3DCreate9 initializes this set before SP2 creates its rendering device. */
    for (unsigned i = 0; i < ARRAY_COUNT(kEngineHooks); ++i) {
        const EngineHook* hook = &kEngineHooks[i];
        unsigned char* entry = (unsigned char*)hook->va;
        put_rel32(entry, 0xE9, (uintptr_t)hook->replacement);
        memset(entry + 5, 0x90, hook->length - 5);
        FlushInstructionCache(GetCurrentProcess(), entry, hook->length);
        log_msg("Hook %s VA=%08lX trampoline=%u bytes\n",
                hook->name, (unsigned long)hook->va, (unsigned)hook->length);
    }
    restore_regions(regions, ARRAY_COUNT(regions));
    return TRUE;
}

static HRESULT STDMETHODCALLTYPE HookCreateTexture(IDirect3DDevice9* dev, UINT width, UINT height,
                                                    UINT levels, DWORD usage, D3DFORMAT format,
                                                    D3DPOOL pool, IDirect3DTexture9** out, HANDLE* shared) {
    EnterCriticalSection(&g_cs);
    CreateTextureFn create = device_hooks(dev)->create_texture;
    LeaveCriticalSection(&g_cs);
    HRESULT hr = create(dev, width, height, levels, usage, format, pool, out, shared);
    if (SUCCEEDED(hr) && out && *out) {
        EnterCriticalSection(&g_cs);
        /* A COM allocation can reuse the address of a destroyed font texture. */
        for (int i = 0; i < g_num_fonts; ++i) {
            if (g_fonts[i].orig_d3d_tex != *out) continue;
            g_fonts[i].orig_d3d_tex = NULL;
            g_fonts[i].batch_device = NULL;
        }
        track_texture(*out, dev);
        LeaveCriticalSection(&g_cs);
    }
    return hr;
}

static HRESULT STDMETHODCALLTYPE HookSetTexture(IDirect3DDevice9* dev, DWORD stage, IDirect3DBaseTexture9* tex) {
    EnterCriticalSection(&g_cs);
    SetTextureFn set = device_hooks(dev)->set_texture;
    if (stage == 0 && tex && dev == g_atlas_device && g_atlas_tex && !g_original_font_draw) {
        IDirect3DTexture9* candidate = (IDirect3DTexture9*)tex;
        BOOL font_texture = g_draw_font_texture == candidate;
        for (int i = 0; !font_texture && i < g_num_fonts; ++i)
            font_texture = g_fonts[i].batch_device == dev && g_fonts[i].orig_d3d_tex == candidate;
        if (font_texture) {
            for (unsigned i = 0; i < MAX_TRACKED_TEX; ++i) {
                if (g_created_tex[i] != candidate || g_created_tex_dev[i] != dev) continue;
                if (!g_logged_swap) {
                    g_logged_swap = TRUE;
                    log_msg("SetTexture font=%p atlas=%p dev=%p stage=%lu\n",
                            (void*)tex, (void*)g_atlas_tex, (void*)dev, stage);
                }
                tex = (IDirect3DBaseTexture9*)g_atlas_tex;
                break;
            }
        }
    }
    HRESULT hr = set(dev, stage, tex);
    LeaveCriticalSection(&g_cs);
    return hr;
}

static void forget_device_textures(IDirect3DDevice9* dev) {
    for (unsigned i = 0; i < MAX_TRACKED_TEX; ++i) {
        if (g_created_tex_dev[i] != dev) continue;
        g_created_tex[i] = NULL;
        g_created_tex_dev[i] = NULL;
    }
}

static ULONG STDMETHODCALLTYPE HookReleaseDevice(IDirect3DDevice9* dev) {
    EnterCriticalSection(&g_cs);
    ReleaseDeviceFn release = device_hooks(dev)->release;
    ULONG refs = release(dev);
    if (!refs) {
        if (dev == g_atlas_device) discard_atlas();
        if (dev == g_movie_device) forget_movie();
        forget_device_textures(dev);
    }
    LeaveCriticalSection(&g_cs);
    return refs;
}

static HRESULT STDMETHODCALLTYPE HookReset(IDirect3DDevice9* dev, D3DPRESENT_PARAMETERS* params) {
    EnterCriticalSection(&g_cs);
    if (dev == g_atlas_device) discard_atlas();
    if (dev == g_movie_device) {
        g_movie_device = NULL;
        g_logged_movie_frame = g_logged_subtitle = FALSE;
    }
    forget_device_textures(dev);
    HRESULT hr = device_hooks(dev)->reset(dev, params);
    log_msg("Reset dev=%p hr=%08lX backbuffer=%ux%u\n", (void*)dev, (unsigned long)hr,
            params ? params->BackBufferWidth : 0, params ? params->BackBufferHeight : 0);
    LeaveCriticalSection(&g_cs);
    return hr;
}

static void patch_vtable(void* slot, void* hook) {
    InterlockedExchangePointer((void* volatile*)slot, hook);
}

static BOOL install_device_hooks(IDirect3DDevice9* dev) {
    if (device_hooks(dev)) return TRUE;
    if (g_device_tables == ARRAY_COUNT(g_device_hooks)) return FALSE;
    IDirect3DDevice9Vtbl* vt = dev->lpVtbl;
    WriteRegion regions[] = {
        {&vt->CreateTexture, sizeof(void*), 0}, {&vt->SetTexture, sizeof(void*), 0},
        {&vt->Reset, sizeof(void*), 0}, {&vt->Release, sizeof(void*), 0}
    };
    if (!unlock_regions(regions, ARRAY_COUNT(regions), PAGE_READWRITE)) return FALSE;
    g_device_hooks[g_device_tables++] = (DeviceHooks){vt, vt->CreateTexture, vt->SetTexture, vt->Reset, vt->Release};
    patch_vtable(&vt->CreateTexture, (void*)HookCreateTexture);
    patch_vtable(&vt->SetTexture, (void*)HookSetTexture);
    patch_vtable(&vt->Reset, (void*)HookReset);
    patch_vtable(&vt->Release, (void*)HookReleaseDevice);
    restore_regions(regions, ARRAY_COUNT(regions));
    return TRUE;
}

static HRESULT STDMETHODCALLTYPE HookCreateDevice(IDirect3D9* d3d, UINT adapter, D3DDEVTYPE type,
                                                   HWND window, DWORD behavior, D3DPRESENT_PARAMETERS* params,
                                                   IDirect3DDevice9** out) {
    EnterCriticalSection(&g_cs);
    CreateDeviceFn create = NULL;
    for (unsigned i = 0; i < g_d3d_tables; ++i)
        if (g_d3d_hooks[i].vtable == d3d->lpVtbl) create = g_d3d_hooks[i].create;
    LeaveCriticalSection(&g_cs);
    if (!create) return D3DERR_INVALIDCALL;
    HRESULT hr = create(d3d, adapter, type, window, behavior, params, out);
    if (SUCCEEDED(hr) && out && *out) {
        EnterCriticalSection(&g_cs);
        BOOL hooked = install_device_hooks(*out);
        log_msg("CreateDevice #%u dev=%p hooked=%d backbuffer=%ux%u\n", ++g_device_count, (void*)*out,
                hooked, params ? params->BackBufferWidth : 0, params ? params->BackBufferHeight : 0);
        LeaveCriticalSection(&g_cs);
    }
    return hr;
}

static void install_d3d_hooks(IDirect3D9* d3d) {
    IDirect3D9Vtbl* vt = d3d->lpVtbl;
    for (unsigned i = 0; i < g_d3d_tables; ++i)
        if (g_d3d_hooks[i].vtable == vt) return;
    if (g_d3d_tables == ARRAY_COUNT(g_d3d_hooks)) return;
    WriteRegion region = {&vt->CreateDevice, sizeof(void*), 0};
    if (!unlock_regions(&region, 1, PAGE_READWRITE)) return;
    g_d3d_hooks[g_d3d_tables++] = (D3DHooks){vt, vt->CreateDevice};
    patch_vtable(&vt->CreateDevice, (void*)HookCreateDevice);
    restore_regions(&region, 1);
}

static INIT_ONCE g_init = INIT_ONCE_STATIC_INIT;

static BOOL CALLBACK initialize_proxy(PINIT_ONCE once, void* parameter, void** context) {
    (void)once;
    (void)parameter;
    (void)context;
    WCHAR path[MAX_PATH];
    UINT length = GetSystemDirectoryW(path, ARRAY_COUNT(path));
    if (length && length < ARRAY_COUNT(path) &&
        length + ARRAY_COUNT(L"\\d3d9.dll") <= ARRAY_COUNT(path)) {
        wcscpy(path + length, L"\\d3d9.dll");
        HMODULE real = LoadLibraryW(path);
        if (real) g_real_create = (CreateD3D9Fn)GetProcAddress(real, "Direct3DCreate9");
    }
    if (g_real_create) {
        open_debug_log();
        g_engine_hooks_active = install_engine_hooks();
    }
    return TRUE;
}

IDirect3D9* WINAPI Direct3DCreate9(UINT sdk_version) {
    InitOnceExecuteOnce(&g_init, initialize_proxy, NULL, NULL);
    if (!g_real_create) return NULL;
    IDirect3D9* d3d = g_real_create(sdk_version);
    if (d3d && g_engine_hooks_active) {
        EnterCriticalSection(&g_cs);
        install_d3d_hooks(d3d);
        LeaveCriticalSection(&g_cs);
    }
    return d3d;
}

BOOL WINAPI DllMain(HINSTANCE instance, DWORD reason, LPVOID reserved) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(instance);
        InitializeCriticalSection(&g_cs);
    } else if (reason == DLL_PROCESS_DETACH && !reserved) {
        if (g_log) fclose(g_log);
    }
    return TRUE;
}
