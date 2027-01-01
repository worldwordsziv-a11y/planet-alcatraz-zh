/*
 * 《地牢清洁工》（Санитары подземелий / Planet Alcatraz）
 * Steam 俄语原版简体中文汉化补丁 v1.1.4 — 单文件独立图形安装/卸载程序
 *
 * - 内嵌完整 dist/d3d9.dll 与 dist/media99.bm，无任何外部运行库依赖
 * - 自动读取 Steam 注册表与 libraryfolders.vdf 定位 PlanetAlcatraz 目录
 * - 内置纯 C SHA-256 校验俄语原版 Erasers.exe 与写入文件完整性
 * - 零破坏 DRM：不修改 Erasers.exe、data.pak 及任何 .bik 视频文件
 */

#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#define WIN32_LEAN_AND_MEAN

#include <windows.h>
#include <shlobj.h>
#include <tlhelp32.h>
#include <commctrl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

/* Embedded payloads from installer/payload.S */
extern const uint8_t payload_d3d9_start[];
extern const uint8_t payload_d3d9_end[];
extern const uint8_t payload_media_start[];
extern const uint8_t payload_media_end[];

/* Expected Russian Steam Depot 289422 Erasers.exe SHA-256 */
static const char* kExpectedRuExeSha256 =
    "A71F301A70EC5A50F5A11F624B876E1065A16C5D6AB7964E5746820D884FC415";

/* ---------------- Self-Contained SHA-256 ---------------- */
typedef struct {
    uint32_t state[8];
    uint64_t bitlen;
    uint8_t  data[64];
    uint32_t datalen;
} Sha256Ctx;

static const uint32_t kSha256K[64] = {
    0x428a2f98u,0x71374491u,0xb5c0fbcfu,0xe9b5dba5u,0x3956c25bu,0x59f111f1u,0x923f82a4u,0xab1c5ed5u,
    0xd807aa98u,0x12835b01u,0x243185beu,0x550c7dc3u,0x72be5d74u,0x80deb1feu,0x9bdc06a7u,0xc19bf174u,
    0xe49b69c1u,0xefbe4786u,0x0fc19dc6u,0x240ca1ccu,0x2de92c6fu,0x4a7484aau,0x5cb0a9dcu,0x76f988dau,
    0x983e5152u,0xa831c66du,0xb00327c8u,0xbf597fc7u,0xc6e00bf3u,0xd5a79147u,0x06ca6351u,0x14292967u,
    0x27b70a85u,0x2e1b2138u,0x4d2c6dfcu,0x53380d13u,0x650a7354u,0x766a0abbu,0x81c2c92eu,0x92722c85u,
    0xa2bfe8a1u,0xa81a664bu,0xc24b8b70u,0xc76c51a3u,0xd192e819u,0xd6990624u,0xf40e3585u,0x106aa070u,
    0x19a4c116u,0x1e376c08u,0x2748774cu,0x34b0bcb5u,0x391c0cb3u,0x4ed8aa4au,0x5b9cca4fu,0x682e6ff3u,
    0x748f82eeu,0x78a5636fu,0x84c87814u,0x8cc70208u,0x90befffau,0xa4506cebu,0xbef9a3f7u,0xc67178f2u
};

static inline uint32_t rotr32(uint32_t x, uint32_t n) { return (x >> n) | (x << (32u - n)); }

static void sha256_transform(Sha256Ctx* ctx, const uint8_t data[64]) {
    uint32_t m[64];
    for (int i = 0; i < 16; i++) {
        m[i] = ((uint32_t)data[i*4] << 24) | ((uint32_t)data[i*4+1] << 16) |
               ((uint32_t)data[i*4+2] << 8) | (uint32_t)data[i*4+3];
    }
    for (int i = 16; i < 64; i++) {
        uint32_t s0 = rotr32(m[i-15], 7) ^ rotr32(m[i-15], 18) ^ (m[i-15] >> 3);
        uint32_t s1 = rotr32(m[i-2], 17) ^ rotr32(m[i-2], 19) ^ (m[i-2] >> 10);
        m[i] = m[i-16] + s0 + m[i-7] + s1;
    }
    uint32_t a=ctx->state[0], b=ctx->state[1], c=ctx->state[2], d=ctx->state[3];
    uint32_t e=ctx->state[4], f=ctx->state[5], g=ctx->state[6], h=ctx->state[7];
    for (int i = 0; i < 64; i++) {
        uint32_t t1 = h + (rotr32(e,6)^rotr32(e,11)^rotr32(e,25)) + ((e&f)^((~e)&g)) + kSha256K[i] + m[i];
        uint32_t t2 = (rotr32(a,2)^rotr32(a,13)^rotr32(a,22)) + ((a&b)^(a&c)^(b&c));
        h=g; g=f; f=e; e=d+t1; d=c; c=b; b=a; a=t1+t2;
    }
    ctx->state[0]+=a; ctx->state[1]+=b; ctx->state[2]+=c; ctx->state[3]+=d;
    ctx->state[4]+=e; ctx->state[5]+=f; ctx->state[6]+=g; ctx->state[7]+=h;
}

static void sha256_init(Sha256Ctx* ctx) {
    ctx->datalen = 0; ctx->bitlen = 0;
    ctx->state[0]=0x6a09e667u; ctx->state[1]=0xbb67ae85u; ctx->state[2]=0x3c6ef372u; ctx->state[3]=0xa54ff53au;
    ctx->state[4]=0x510e527fu; ctx->state[5]=0x9b05688cu; ctx->state[6]=0x1f83d9abu; ctx->state[7]=0x5be0cd19u;
}

static void sha256_update(Sha256Ctx* ctx, const uint8_t* data, size_t len) {
    for (size_t i = 0; i < len; i++) {
        ctx->data[ctx->datalen++] = data[i];
        if (ctx->datalen == 64) {
            sha256_transform(ctx, ctx->data);
            ctx->bitlen += 512;
            ctx->datalen = 0;
        }
    }
}

static void sha256_final_hex(Sha256Ctx* ctx, char out_hex[65]) {
    uint32_t i = ctx->datalen;
    ctx->data[i++] = 0x80;
    if (i > 56) {
        while (i < 64) ctx->data[i++] = 0;
        sha256_transform(ctx, ctx->data);
        i = 0;
    }
    while (i < 56) ctx->data[i++] = 0;
    ctx->bitlen += (uint64_t)ctx->datalen * 8ULL;
    for (int j = 7; j >= 0; j--) ctx->data[63 - j] = (uint8_t)(ctx->bitlen >> (j * 8));
    sha256_transform(ctx, ctx->data);
    static const char* hx = "0123456789ABCDEF";
    for (int k = 0; k < 8; k++) {
        uint32_t v = ctx->state[k];
        for (int b = 0; b < 4; b++) {
            uint8_t byte = (uint8_t)(v >> (24 - b * 8));
            out_hex[k * 8 + b * 2]     = hx[byte >> 4];
            out_hex[k * 8 + b * 2 + 1] = hx[byte & 0xF];
        }
    }
    out_hex[64] = '\0';
}

static void sha256_mem_hex(const uint8_t* buf, size_t len, char out_hex[65]) {
    Sha256Ctx ctx;
    sha256_init(&ctx);
    sha256_update(&ctx, buf, len);
    sha256_final_hex(&ctx, out_hex);
}

static int sha256_file_hex(const WCHAR* path, char out_hex[65]) {
    HANDLE hf = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (hf == INVALID_HANDLE_VALUE) return 0;
    Sha256Ctx ctx;
    sha256_init(&ctx);
    uint8_t buf[65536];
    DWORD nr = 0;
    while (ReadFile(hf, buf, sizeof(buf), &nr, NULL) && nr > 0) {
        sha256_update(&ctx, buf, nr);
    }
    CloseHandle(hf);
    sha256_final_hex(&ctx, out_hex);
    return 1;
}

/* ---------------- Filesystem & Game Detection Helpers ---------------- */
static int file_exists_w(const WCHAR* path) {
    DWORD a = GetFileAttributesW(path);
    return (a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY));
}

static int is_erasers_running(void) {
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (snap == INVALID_HANDLE_VALUE) return 0;
    PROCESSENTRY32W pe;
    pe.dwSize = sizeof(pe);
    int running = 0;
    if (Process32FirstW(snap, &pe)) {
        do {
            if (_wcsicmp(pe.szExeFile, L"Erasers.exe") == 0) {
                running = 1;
                break;
            }
        } while (Process32NextW(snap, &pe));
    }
    CloseHandle(snap);
    return running;
}

typedef enum {
    DETECT_NO_GAME = 0,
    DETECT_WRONG_VERSION = 1,
    DETECT_RU_VERIFIED = 2
} DetectResult;

static DetectResult inspect_game_dir(const WCHAR* dir, int* out_patch_installed, char out_exe_hash[65]) {
    if (out_patch_installed) *out_patch_installed = 0;
    if (out_exe_hash) out_exe_hash[0] = '\0';
    if (!dir || !dir[0]) return DETECT_NO_GAME;

    WCHAR exe_path[MAX_PATH], d3d_path[MAX_PATH], bm_path[MAX_PATH];
    _snwprintf(exe_path, MAX_PATH, L"%ls\\Erasers.exe", dir);
    _snwprintf(d3d_path, MAX_PATH, L"%ls\\d3d9.dll", dir);
    _snwprintf(bm_path,  MAX_PATH, L"%ls\\media99.bm", dir);
    exe_path[MAX_PATH-1] = d3d_path[MAX_PATH-1] = bm_path[MAX_PATH-1] = 0;

    if (!file_exists_w(exe_path)) return DETECT_NO_GAME;
    if (out_patch_installed && file_exists_w(d3d_path) && file_exists_w(bm_path)) {
        *out_patch_installed = 1;
    }

    char hex[65];
    if (!sha256_file_hex(exe_path, hex)) return DETECT_WRONG_VERSION;
    if (out_exe_hash) memcpy(out_exe_hash, hex, 65);
    if (strcmp(hex, kExpectedRuExeSha256) == 0) return DETECT_RU_VERIFIED;
    return DETECT_WRONG_VERSION;
}

static int try_dir_has_game(const WCHAR* candidate, WCHAR out_dir[MAX_PATH]) {
    WCHAR exe[MAX_PATH];
    _snwprintf(exe, MAX_PATH, L"%ls\\Erasers.exe", candidate);
    exe[MAX_PATH-1] = 0;
    if (file_exists_w(exe)) {
        wcsncpy(out_dir, candidate, MAX_PATH - 1);
        out_dir[MAX_PATH - 1] = 0;
        return 1;
    }
    return 0;
}

static void normalize_slashes_w(WCHAR* s) {
    for (; *s; s++) if (*s == L'/') *s = L'\\';
}

static int scan_steam_library_vdf(const WCHAR* steam_root, WCHAR out_dir[MAX_PATH]) {
    WCHAR direct[MAX_PATH];
    _snwprintf(direct, MAX_PATH, L"%ls\\steamapps\\common\\PlanetAlcatraz", steam_root);
    direct[MAX_PATH-1] = 0;
    if (try_dir_has_game(direct, out_dir)) return 1;

    WCHAR vdf_path[MAX_PATH];
    _snwprintf(vdf_path, MAX_PATH, L"%ls\\steamapps\\libraryfolders.vdf", steam_root);
    vdf_path[MAX_PATH-1] = 0;
    HANDLE hf = CreateFileW(vdf_path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (hf == INVALID_HANDLE_VALUE) return 0;
    DWORD sz = GetFileSize(hf, NULL);
    if (sz == INVALID_FILE_SIZE || sz == 0 || sz > 2 * 1024 * 1024) { CloseHandle(hf); return 0; }
    char* buf = (char*)malloc(sz + 1);
    if (!buf) { CloseHandle(hf); return 0; }
    DWORD nr = 0;
    ReadFile(hf, buf, sz, &nr, NULL);
    buf[nr] = '\0';
    CloseHandle(hf);

    int found = 0;
    const char* p = buf;
    while ((p = strstr(p, "\"path\"")) != NULL) {
        p += 6;
        while (*p == ' ' || *p == '\t') p++;
        if (*p != '"') continue;
        p++;
        char raw_path[MAX_PATH];
        int k = 0;
        while (*p && *p != '"' && k < MAX_PATH - 1) {
            if (p[0] == '\\' && p[1] == '\\') { raw_path[k++] = '\\'; p += 2; }
            else { raw_path[k++] = *p++; }
        }
        raw_path[k] = '\0';
        WCHAR wlib[MAX_PATH];
        if (MultiByteToWideChar(CP_UTF8, 0, raw_path, -1, wlib, MAX_PATH) > 0) {
            normalize_slashes_w(wlib);
            WCHAR cand[MAX_PATH];
            _snwprintf(cand, MAX_PATH, L"%ls\\steamapps\\common\\PlanetAlcatraz", wlib);
            cand[MAX_PATH-1] = 0;
            if (try_dir_has_game(cand, out_dir)) { found = 1; break; }
        }
    }
    free(buf);
    return found;
}

static void auto_detect_game_dir(WCHAR out_dir[MAX_PATH]) {
    out_dir[0] = 0;
    /* 1. Check executable's own directory */
    WCHAR self_dir[MAX_PATH];
    if (GetModuleFileNameW(NULL, self_dir, MAX_PATH) > 0) {
        WCHAR* sl = wcsrchr(self_dir, L'\\');
        if (sl) { *sl = 0; if (try_dir_has_game(self_dir, out_dir)) return; }
    }
    /* 2. Query Steam registry keys */
    static const struct { HKEY root; const WCHAR* sub; const WCHAR* val; } kReg[] = {
        { HKEY_CURRENT_USER,  L"Software\\Valve\\Steam",                  L"SteamPath" },
        { HKEY_LOCAL_MACHINE, L"SOFTWARE\\WOW6432Node\\Valve\\Steam",     L"InstallPath" },
        { HKEY_LOCAL_MACHINE, L"SOFTWARE\\Valve\\Steam",                  L"InstallPath" },
    };
    for (int i = 0; i < 3; i++) {
        HKEY hk = NULL;
        if (RegOpenKeyExW(kReg[i].root, kReg[i].sub, 0, KEY_READ, &hk) == ERROR_SUCCESS) {
            WCHAR sroot[MAX_PATH];
            DWORD cb = sizeof(sroot);
            DWORD type = 0;
            if (RegQueryValueExW(hk, kReg[i].val, NULL, &type, (LPBYTE)sroot, &cb) == ERROR_SUCCESS &&
                (type == REG_SZ || type == REG_EXPAND_SZ)) {
                sroot[MAX_PATH - 1] = 0;
                normalize_slashes_w(sroot);
                if (scan_steam_library_vdf(sroot, out_dir)) { RegCloseKey(hk); return; }
            }
            RegCloseKey(hk);
        }
    }
    /* 3. Common Steam library fallback scan */
    static const WCHAR* kFallbacks[] = {
        L"C:\\Program Files (x86)\\Steam\\steamapps\\common\\PlanetAlcatraz",
        L"D:\\Steam\\steamapps\\common\\PlanetAlcatraz",
        L"D:\\SteamLibrary\\steamapps\\common\\PlanetAlcatraz",
        L"E:\\Steam\\steamapps\\common\\PlanetAlcatraz",
        L"E:\\SteamLibrary\\steamapps\\common\\PlanetAlcatraz",
        L"F:\\SteamLibrary\\steamapps\\common\\PlanetAlcatraz",
    };
    for (int i = 0; i < (int)(sizeof(kFallbacks) / sizeof(kFallbacks[0])); i++) {
        if (try_dir_has_game(kFallbacks[i], out_dir)) return;
    }
}

static int write_verified_file(const WCHAR* dst_path, const uint8_t* data, size_t len, WCHAR* err_buf, size_t err_cap) {
    HANDLE hf = CreateFileW(dst_path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (hf == INVALID_HANDLE_VALUE) {
        _snwprintf(err_buf, err_cap, L"无法写入文件（错误码 %lu）：%ls\n请检查目录写入权限，并确认游戏未在运行。",
                   (unsigned long)GetLastError(), dst_path);
        return 0;
    }
    size_t written_total = 0;
    while (written_total < len) {
        DWORD chunk = (len - written_total > 65536u) ? 65536u : (DWORD)(len - written_total);
        DWORD nw = 0;
        if (!WriteFile(hf, data + written_total, chunk, &nw, NULL) || nw == 0) {
            DWORD ec = GetLastError();
            CloseHandle(hf);
            _snwprintf(err_buf, err_cap, L"写入中断（错误码 %lu）：%ls", (unsigned long)ec, dst_path);
            return 0;
        }
        written_total += nw;
    }
    FlushFileBuffers(hf);
    CloseHandle(hf);

    char expected_hex[65], actual_hex[65];
    sha256_mem_hex(data, len, expected_hex);
    if (!sha256_file_hex(dst_path, actual_hex) || strcmp(expected_hex, actual_hex) != 0) {
        _snwprintf(err_buf, err_cap, L"写入后校验和不一致：%ls", dst_path);
        return 0;
    }
    return 1;
}

static int perform_install(const WCHAR* dir, WCHAR* msg, size_t msg_cap) {
    WCHAR d3d_path[MAX_PATH], bm_path[MAX_PATH];
    _snwprintf(d3d_path, MAX_PATH, L"%ls\\d3d9.dll", dir);
    _snwprintf(bm_path,  MAX_PATH, L"%ls\\media99.bm", dir);
    d3d_path[MAX_PATH-1] = bm_path[MAX_PATH-1] = 0;

    size_t d3d_len = (size_t)(payload_d3d9_end - payload_d3d9_start);
    size_t bm_len  = (size_t)(payload_media_end - payload_media_start);

    if (!write_verified_file(d3d_path, payload_d3d9_start, d3d_len, msg, msg_cap)) return 0;
    if (!write_verified_file(bm_path,  payload_media_start, bm_len, msg, msg_cap)) return 0;

    _snwprintf(msg, msg_cap,
        L"汉化补丁 v1.1.4 安装成功！\n\n"
        L"已写入并通过 SHA-256 完整校验：\n"
        L"  • d3d9.dll（%u 字节，CJK 渲染 + 9 段视频中文字幕）\n"
        L"  • media99.bm（%u 字节，840 文本 + 3 张 UI 贴图）\n\n"
        L"原版 Erasers.exe、data.pak 与 .bik 视频均未被修改。\n"
        L"请直接从 Steam 启动游戏（游玩时请将输入法切换至英文模式）。",
        (unsigned)d3d_len, (unsigned)bm_len);
    return 1;
}

static int perform_uninstall(const WCHAR* dir, WCHAR* msg, size_t msg_cap) {
    static const WCHAR* kFiles[] = { L"d3d9.dll", L"media99.bm", L"pa_zh.log", L"pa_zh_debug.flag" };
    int removed = 0;
    for (int i = 0; i < 4; i++) {
        WCHAR p[MAX_PATH];
        _snwprintf(p, MAX_PATH, L"%ls\\%ls", dir, kFiles[i]);
        p[MAX_PATH-1] = 0;
        if (file_exists_w(p)) {
            if (!DeleteFileW(p)) {
                _snwprintf(msg, msg_cap, L"无法删除文件（错误码 %lu）：%ls\n请确认游戏已彻底关闭。",
                           (unsigned long)GetLastError(), p);
                return 0;
            }
            removed++;
        }
    }
    if (removed == 0) {
        _snwprintf(msg, msg_cap, L"该目录中未检测到已安装的汉化补丁文件，无需卸载。");
    } else {
        _snwprintf(msg, msg_cap, L"汉化补丁已彻底卸载（共清理 %d 个补丁文件），游戏已恢复 Steam 俄语原版状态。", removed);
    }
    return 1;
}

/* ---------------- Win32 Native GUI ---------------- */
#define IDC_EDIT_PATH    101
#define IDC_BTN_BROWSE   102
#define IDC_LBL_STATUS   103
#define IDC_BTN_INSTALL  104
#define IDC_BTN_UNINST   105
#define IDC_BTN_EXIT     106

static HWND  g_hwnd        = NULL;
static HWND  g_edit_path   = NULL;
static HWND  g_lbl_status  = NULL;
static HWND  g_edit_feat   = NULL;
static HWND  g_edit_notice = NULL;
static HFONT g_font_title  = NULL;
static HFONT g_font_ui     = NULL;
static HFONT g_font_bold   = NULL;
static COLORREF g_status_col = RGB(40, 40, 40);
static DetectResult g_last_detect = DETECT_NO_GAME;
static int g_dpi = 96;

static int S(int px) { return MulDiv(px, g_dpi, 96); }

static void refresh_detection_ui(void) {
    WCHAR dir[MAX_PATH];
    GetWindowTextW(g_edit_path, dir, MAX_PATH);
    size_t n = wcslen(dir);
    while (n > 0 && (dir[n-1] == L'\\' || dir[n-1] == L'/' || dir[n-1] == L' ')) dir[--n] = 0;

    int installed = 0;
    char hash[65];
    g_last_detect = inspect_game_dir(dir, &installed, hash);

    WCHAR st[512];
    if (g_last_detect == DETECT_RU_VERIFIED) {
        g_status_col = RGB(18, 128, 48);
        _snwprintf(st, 512, L"状态：已检测到 Steam 俄语原版 Erasers.exe（校验匹配）  |  补丁状态：%ls",
                   installed ? L"已安装" : L"未安装");
    } else if (g_last_detect == DETECT_WRONG_VERSION) {
        g_status_col = RGB(196, 102, 0);
        _snwprintf(st, 512, L"警告：发现 Erasers.exe 但非俄语原版！请先在 Steam 属性将游戏语言切为「Русский（俄语）」！");
    } else {
        g_status_col = RGB(185, 36, 36);
        _snwprintf(st, 512, L"状态：未在该目录检测到 Erasers.exe，请点击「浏览...」选择游戏根目录。");
    }
    SetWindowTextW(g_lbl_status, st);
    InvalidateRect(g_lbl_status, NULL, TRUE);
}

static void do_browse_folder(HWND hwnd) {
    BROWSEINFOW bi;
    memset(&bi, 0, sizeof(bi));
    bi.hwndOwner = hwnd;
    bi.lpszTitle = L"请选择《Planet Alcatraz（地牢清洁工）》游戏根目录（包含 Erasers.exe）";
    bi.ulFlags   = BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE | BIF_NONEWFOLDERBUTTON;
    PIDLIST_ABSOLUTE pidl = SHBrowseForFolderW(&bi);
    if (pidl) {
        WCHAR path[MAX_PATH];
        if (SHGetPathFromIDListW(pidl, path)) {
            SetWindowTextW(g_edit_path, path);
            refresh_detection_ui();
        }
        CoTaskMemFree(pidl);
    }
}

static void handle_install_click(HWND hwnd) {
    refresh_detection_ui();
    WCHAR dir[MAX_PATH];
    GetWindowTextW(g_edit_path, dir, MAX_PATH);
    size_t n = wcslen(dir);
    while (n > 0 && (dir[n-1] == L'\\' || dir[n-1] == L'/' || dir[n-1] == L' ')) dir[--n] = 0;

    if (g_last_detect == DETECT_NO_GAME) {
        MessageBoxW(hwnd, L"未在所选目录中找到 Erasers.exe。\n请先选择正确的《Planet Alcatraz》游戏根目录！",
                    L"目录无效", MB_OK | MB_ICONERROR);
        return;
    }
    if (is_erasers_running()) {
        MessageBoxW(hwnd, L"检测到游戏主程序 Erasers.exe 正在运行！\n请先彻底关闭游戏，再执行安装。",
                    L"请先关闭游戏", MB_OK | MB_ICONWARNING);
        return;
    }
    if (g_last_detect == DETECT_WRONG_VERSION) {
        int ans = MessageBoxW(
            hwnd,
            L"当前目录的 Erasers.exe 与 Steam 俄语原版（Depot 289422）不匹配！\n\n"
            L"常见原因：Steam 中当前语言仍为 English（英文版）。\n"
            L"英文版不仅对哥布林原作台词有大量删改/和谐，而且主程序地址与俄语版不同，\n"
            L"直接安装汉化补丁将无法正常渲染中文！\n\n"
            L"正确做法：\n"
            L"1. 在 Steam 游戏库右键《Planet Alcatraz》→ 属性 → 通用 → 语言选择「Русский（俄语）」；\n"
            L"2. 等待 Steam 下载俄语版文件完成后，再运行本安装程序。\n\n"
            L"是否仍要强制写入补丁文件？（强烈建议点击「否」）",
            L"版本不匹配警告", MB_YESNO | MB_ICONWARNING | MB_DEFBUTTON2);
        if (ans != IDYES) return;
    }

    WCHAR msg[1024];
    if (perform_install(dir, msg, 1024)) {
        refresh_detection_ui();
        MessageBoxW(hwnd, msg, L"安装完成", MB_OK | MB_ICONINFORMATION);
    } else {
        MessageBoxW(hwnd, msg, L"安装失败", MB_OK | MB_ICONERROR);
    }
}

static void handle_uninstall_click(HWND hwnd) {
    WCHAR dir[MAX_PATH];
    GetWindowTextW(g_edit_path, dir, MAX_PATH);
    size_t n = wcslen(dir);
    while (n > 0 && (dir[n-1] == L'\\' || dir[n-1] == L'/' || dir[n-1] == L' ')) dir[--n] = 0;

    if (!dir[0]) {
        MessageBoxW(hwnd, L"请先选择游戏根目录。", L"提示", MB_OK | MB_ICONWARNING);
        return;
    }
    if (is_erasers_running()) {
        MessageBoxW(hwnd, L"检测到游戏主程序 Erasers.exe 正在运行！\n请先彻底关闭游戏，再执行卸载。",
                    L"请先关闭游戏", MB_OK | MB_ICONWARNING);
        return;
    }

    WCHAR msg[1024];
    if (perform_uninstall(dir, msg, 1024)) {
        refresh_detection_ui();
        MessageBoxW(hwnd, msg, L"卸载完成", MB_OK | MB_ICONINFORMATION);
    } else {
        MessageBoxW(hwnd, msg, L"卸载失败", MB_OK | MB_ICONERROR);
    }
}

static LRESULT CALLBACK WndProc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    switch (msg) {
        case WM_CREATE: {
            HDC hdc = GetDC(hwnd);
            g_dpi = GetDeviceCaps(hdc, LOGPIXELSX);
            ReleaseDC(hwnd, hdc);

            g_font_title = CreateFontW(-S(19), 0, 0, 0, FW_BOLD, FALSE, FALSE, FALSE,
                GB2312_CHARSET, OUT_TT_PRECIS, CLIP_DEFAULT_PRECIS, CLEARTYPE_QUALITY, DEFAULT_PITCH | FF_SWISS, L"Microsoft YaHei UI");
            g_font_bold  = CreateFontW(-S(13), 0, 0, 0, FW_BOLD, FALSE, FALSE, FALSE,
                GB2312_CHARSET, OUT_TT_PRECIS, CLIP_DEFAULT_PRECIS, CLEARTYPE_QUALITY, DEFAULT_PITCH | FF_SWISS, L"Microsoft YaHei UI");
            g_font_ui    = CreateFontW(-S(13), 0, 0, 0, FW_NORMAL, FALSE, FALSE, FALSE,
                GB2312_CHARSET, OUT_TT_PRECIS, CLIP_DEFAULT_PRECIS, CLEARTYPE_QUALITY, DEFAULT_PITCH | FF_SWISS, L"Microsoft YaHei UI");

            HWND h;
            h = CreateWindowW(L"STATIC", L"《地牢清洁工》（Planet Alcatraz）简体中文汉化补丁 v1.1.4",
                WS_CHILD | WS_VISIBLE, S(20), S(14), S(600), S(28), hwnd, NULL, NULL, NULL);
            SendMessageW(h, WM_SETFONT, (WPARAM)g_font_title, TRUE);

            h = CreateWindowW(L"STATIC", L"基于 Steam 俄语原版（Санитары подземелий / Depot 289422）制作 · 无损外挂方案",
                WS_CHILD | WS_VISIBLE, S(20), S(44), S(600), S(22), hwnd, NULL, NULL, NULL);
            SendMessageW(h, WM_SETFONT, (WPARAM)g_font_ui, TRUE);

            h = CreateWindowW(L"BUTTON", L"补丁内容与特性",
                WS_CHILD | WS_VISIBLE | BS_GROUPBOX, S(20), S(72), S(600), S(136), hwnd, NULL, NULL, NULL);
            SendMessageW(h, WM_SETFONT, (WPARAM)g_font_bold, TRUE);

            g_edit_feat = CreateWindowExW(0, L"EDIT",
                L"• 忠实还原哥布林（Goblin）俄语原版粗犷监狱黑话、黑色幽默与各族口音，零删改、零和谐\r\n"
                L"• 全游戏 840 份文本（核心表 / 对话 / 过场 / 战斗反射器）100% 经六轮独立双语逐行精校\r\n"
                L"• 全量 3 张俄文烘焙 UI 贴图深度美术融合 + 9 段视频同步中文字幕（含真人开场）\r\n"
                L"• 零破坏 DRM：不修改 Erasers.exe、data.pak 与原视频，随时可一键无损还原原版",
                WS_CHILD | WS_VISIBLE | WS_VSCROLL | ES_MULTILINE | ES_READONLY,
                S(32), S(96), S(576), S(102), hwnd, NULL, NULL, NULL);
            SendMessageW(g_edit_feat, WM_SETFONT, (WPARAM)g_font_ui, TRUE);

            h = CreateWindowW(L"STATIC", L"游戏根目录（包含 Erasers.exe）：",
                WS_CHILD | WS_VISIBLE, S(20), S(218), S(360), S(22), hwnd, NULL, NULL, NULL);
            SendMessageW(h, WM_SETFONT, (WPARAM)g_font_bold, TRUE);

            g_edit_path = CreateWindowExW(WS_EX_CLIENTEDGE, L"EDIT", L"",
                WS_CHILD | WS_VISIBLE | ES_AUTOHSCROLL, S(20), S(244), S(500), S(28), hwnd, (HMENU)IDC_EDIT_PATH, NULL, NULL);
            SendMessageW(g_edit_path, WM_SETFONT, (WPARAM)g_font_ui, TRUE);

            h = CreateWindowW(L"BUTTON", L"浏览...",
                WS_CHILD | WS_VISIBLE | BS_PUSHBUTTON, S(528), S(243), S(92), S(30), hwnd, (HMENU)IDC_BTN_BROWSE, NULL, NULL);
            SendMessageW(h, WM_SETFONT, (WPARAM)g_font_ui, TRUE);

            g_lbl_status = CreateWindowW(L"STATIC", L"",
                WS_CHILD | WS_VISIBLE, S(20), S(280), S(600), S(38), hwnd, (HMENU)IDC_LBL_STATUS, NULL, NULL);
            SendMessageW(g_lbl_status, WM_SETFONT, (WPARAM)g_font_bold, TRUE);

            h = CreateWindowW(L"BUTTON", L"安装与游玩必读（可上下滚动）",
                WS_CHILD | WS_VISIBLE | BS_GROUPBOX, S(20), S(324), S(600), S(142), hwnd, NULL, NULL, NULL);
            SendMessageW(h, WM_SETFONT, (WPARAM)g_font_bold, TRUE);

            g_edit_notice = CreateWindowExW(0, L"EDIT",
                L"1. 【必须切换俄语】安装前请在 Steam 右键本游戏 → 属性 → 通用 → 语言选择「Русский（俄语）」，等更新完成后再点安装。\r\n"
                L"   （英文版对哥布林原版台词与剧情存在大幅和谐删改，且主程序地址不同，须使用俄语原版）\r\n"
                L"2. 【输入法提示】游玩时请将 Windows 输入法切至英文状态（按 Shift），避免中文输入法拦截移动与战术暂停快捷键。\r\n"
                L"3. 【排障说明】如遇异常可在游戏目录新建空文件 pa_zh_debug.flag 后启动，生成 pa_zh.log 供排查。",
                WS_CHILD | WS_VISIBLE | WS_VSCROLL | ES_MULTILINE | ES_READONLY,
                S(32), S(348), S(576), S(108), hwnd, NULL, NULL, NULL);
            SendMessageW(g_edit_notice, WM_SETFONT, (WPARAM)g_font_ui, TRUE);

            h = CreateWindowW(L"BUTTON", L"安装汉化补丁",
                WS_CHILD | WS_VISIBLE | BS_DEFPUSHBUTTON, S(180), S(482), S(146), S(38), hwnd, (HMENU)IDC_BTN_INSTALL, NULL, NULL);
            SendMessageW(h, WM_SETFONT, (WPARAM)g_font_bold, TRUE);

            h = CreateWindowW(L"BUTTON", L"卸载汉化补丁",
                WS_CHILD | WS_VISIBLE | BS_PUSHBUTTON, S(340), S(482), S(146), S(38), hwnd, (HMENU)IDC_BTN_UNINST, NULL, NULL);
            SendMessageW(h, WM_SETFONT, (WPARAM)g_font_ui, TRUE);

            h = CreateWindowW(L"BUTTON", L"退出",
                WS_CHILD | WS_VISIBLE | BS_PUSHBUTTON, S(500), S(482), S(120), S(38), hwnd, (HMENU)IDC_BTN_EXIT, NULL, NULL);
            SendMessageW(h, WM_SETFONT, (WPARAM)g_font_ui, TRUE);

            WCHAR detected[MAX_PATH];
            auto_detect_game_dir(detected);
            if (detected[0]) SetWindowTextW(g_edit_path, detected);
            refresh_detection_ui();
            return 0;
        }
        case WM_CTLCOLORSTATIC: {
            HDC hdc = (HDC)wp;
            HWND ctl = (HWND)lp;
            SetBkMode(hdc, TRANSPARENT);
            if (ctl == g_lbl_status) SetTextColor(hdc, g_status_col);
            else SetTextColor(hdc, RGB(30, 30, 30));
            return (LRESULT)GetSysColorBrush(COLOR_BTNFACE);
        }
        case WM_COMMAND: {
            WORD id = LOWORD(wp);
            WORD code = HIWORD(wp);
            if (id == IDC_EDIT_PATH && code == EN_CHANGE) refresh_detection_ui();
            else if (id == IDC_BTN_BROWSE)  do_browse_folder(hwnd);
            else if (id == IDC_BTN_INSTALL) handle_install_click(hwnd);
            else if (id == IDC_BTN_UNINST)  handle_uninstall_click(hwnd);
            else if (id == IDC_BTN_EXIT)    DestroyWindow(hwnd);
            return 0;
        }
        case WM_DESTROY:
            if (g_font_title) DeleteObject(g_font_title);
            if (g_font_bold)  DeleteObject(g_font_bold);
            if (g_font_ui)    DeleteObject(g_font_ui);
            PostQuitMessage(0);
            return 0;
    }
    return DefWindowProcW(hwnd, msg, wp, lp);
}

/* Headless CLI self-test: --self-test <dir> (extracts, verifies SHA-256, then cleans up) */
static int run_self_test(const WCHAR* test_dir) {
    CreateDirectoryW(test_dir, NULL);
    WCHAR msg[1024];
    if (!perform_install(test_dir, msg, 1024)) return 10;

    WCHAR d3d_p[MAX_PATH], bm_p[MAX_PATH];
    _snwprintf(d3d_p, MAX_PATH, L"%ls\\d3d9.dll", test_dir);
    _snwprintf(bm_p,  MAX_PATH, L"%ls\\media99.bm", test_dir);
    char h1[65], h2[65], e1[65], e2[65];
    sha256_mem_hex(payload_d3d9_start, (size_t)(payload_d3d9_end - payload_d3d9_start), e1);
    sha256_mem_hex(payload_media_start, (size_t)(payload_media_end - payload_media_start), e2);
    if (!sha256_file_hex(d3d_p, h1) || strcmp(h1, e1) != 0) return 11;
    if (!sha256_file_hex(bm_p,  h2) || strcmp(h2, e2) != 0) return 12;

    if (!perform_uninstall(test_dir, msg, 1024)) return 13;
    if (file_exists_w(d3d_p) || file_exists_w(bm_p)) return 14;
    return 0;
}

int WINAPI wWinMain(HINSTANCE hInst, HINSTANCE hPrev, LPWSTR lpCmdLine, int nShow) {
    (void)hPrev;
    if (lpCmdLine && wcsncmp(lpCmdLine, L"--self-test ", 12) == 0) {
        const WCHAR* p = lpCmdLine + 12;
        while (*p == L' ' || *p == L'"') p++;
        WCHAR dir[MAX_PATH];
        wcsncpy(dir, p, MAX_PATH - 1);
        dir[MAX_PATH - 1] = 0;
        size_t n = wcslen(dir);
        while (n > 0 && (dir[n-1] == L'"' || dir[n-1] == L' ')) dir[--n] = 0;
        return run_self_test(dir);
    }

    SetProcessDPIAware();
    CoInitializeEx(NULL, COINIT_APARTMENTTHREADED);
    INITCOMMONCONTROLSEX icc = { sizeof(icc), ICC_STANDARD_CLASSES };
    InitCommonControlsEx(&icc);

    HDC hdc = GetDC(NULL);
    g_dpi = GetDeviceCaps(hdc, LOGPIXELSX);
    ReleaseDC(NULL, hdc);

    WNDCLASSEXW wc;
    memset(&wc, 0, sizeof(wc));
    wc.cbSize        = sizeof(wc);
    wc.lpfnWndProc   = WndProc;
    wc.hInstance     = hInst;
    wc.hCursor       = LoadCursorW(NULL, IDC_ARROW);
    wc.hIcon         = LoadIconW(NULL, IDI_APPLICATION);
    wc.hbrBackground = (HBRUSH)(COLOR_BTNFACE + 1);
    wc.lpszClassName = L"PA_ZH_Installer_Class";
    RegisterClassExW(&wc);

    RECT rc = { 0, 0, S(640), S(536) };
    DWORD style = WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX;
    AdjustWindowRectEx(&rc, style, FALSE, 0);
    int win_w = rc.right - rc.left;
    int win_h = rc.bottom - rc.top;
    int sx = (GetSystemMetrics(SM_CXSCREEN) - win_w) / 2;
    int sy = (GetSystemMetrics(SM_CYSCREEN) - win_h) / 2;

    g_hwnd = CreateWindowExW(0, wc.lpszClassName,
        L"《地牢清洁工》简体中文汉化补丁 v1.1.4 安装程序",
        style, sx, sy, win_w, win_h, NULL, NULL, hInst, NULL);

    ShowWindow(g_hwnd, nShow ? nShow : SW_SHOWDEFAULT);
    UpdateWindow(g_hwnd);

    MSG m;
    while (GetMessageW(&m, NULL, 0, 0) > 0) {
        TranslateMessage(&m);
        DispatchMessageW(&m);
    }
    CoUninitialize();
    return 0;
}
