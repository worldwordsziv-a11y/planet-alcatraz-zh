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

/* Expected Steam AppID 389250 SP2.exe SHA-256 */
static const char* kExpectedRuExeSha256 =
    "427D9D3749777D7F4CC023DF681547F2CD0A3E3AD81D395C6A7E8CDBF49DF031";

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

static int sha256_handle_hex(HANDLE file, char out_hex[65]) {
    Sha256Ctx ctx;
    sha256_init(&ctx);
    uint8_t buf[65536];
    DWORD nr = 0;
    BOOL ok;
    while ((ok = ReadFile(file, buf, sizeof(buf), &nr, NULL)) && nr > 0) {
        sha256_update(&ctx, buf, nr);
    }
    if (!ok) return 0;
    sha256_final_hex(&ctx, out_hex);
    return 1;
}

static int sha256_file_hex(const WCHAR* path, char out_hex[65]) {
    HANDLE file = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE,
                              NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) return 0;
    int ok = sha256_handle_hex(file, out_hex);
    CloseHandle(file);
    return ok;
}

/* ---------------- Filesystem & Game Detection Helpers ---------------- */
static int file_exists_w(const WCHAR* path) {
    DWORD a = GetFileAttributesW(path);
    return (a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY));
}

static int is_game_running(void) {
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (snap == INVALID_HANDLE_VALUE) return 0;
    PROCESSENTRY32W pe;
    pe.dwSize = sizeof(pe);
    int running = 0;
    if (Process32FirstW(snap, &pe)) {
        do {
            if (_wcsicmp(pe.szExeFile, L"SP2.exe") == 0) {
                running = 1;
                break;
            }
        } while (Process32NextW(snap, &pe));
    }
    CloseHandle(snap);
    return running;
}

#define GAME_TITLE L"《地牢清洁工 2：猎捕黑方块》简体中文汉化补丁 v1.0.1"
#define APP_MANIFEST L"steamapps\\appmanifest_389250.acf"
#define DEFAULT_STEAM_DIR L"steamapps\\common\\PlanetAlcatraz2"
#define PATH_EDIT 100
#define BROWSE 101
#define INSTALL 102
#define UNINSTALL 103
#define EXIT_INSTALLER 104

static HWND path_edit, status_label;
static HFONT ui_font, title_font;

typedef struct {
    const WCHAR* name;
    const uint8_t* begin;
    const uint8_t* end;
    const char* old_hash;
} Payload;

static const Payload files[] = {
    {L"d3d9.dll", payload_d3d9_start, payload_d3d9_end,
     "DF8FA0285D50AE2956D1DBF193F52A665D130CB728BADC6A4C8A8C48D879A949"},
    {L"media99.bm", payload_media_start, payload_media_end,
     "8F2C7CB885CCCDF2C1C7A493EE6CC827E25A903683F74EB357F36570EAAB5E50"},
};

/* Win32 also defines FILE_CURRENT as a file-pointer origin; use FILE_BEGIN for seeks here. */
#undef FILE_CURRENT
typedef enum {
    FILE_ABSENT, FILE_CURRENT, FILE_OLD_PATCH, FILE_THIRD_PARTY, FILE_ERROR
} FileState;

enum { DLL_FILE, MEDIA_FILE, FILE_COUNT = ARRAYSIZE(files) };

static void normalize_path(WCHAR* path) {
    size_t len = 0;
    for (; path[len]; ++len) {
        if (path[len] == L'/') path[len] = L'\\';
    }
    size_t root = 1;
    if (len >= 2 && path[1] == L':') root = 3;
    if (len >= 6 && !wcsncmp(path, L"\\\\?\\", 4) && path[5] == L':') root = 7;
    while (len > root && path[len - 1] == L'\\') path[--len] = 0;
}

static int join_path(WCHAR out[MAX_PATH], const WCHAR* dir, const WCHAR* name) {
    size_t length = wcslen(dir);
    if (!length) return 0;
    const WCHAR* separator = dir[length - 1] == L'\\' ? L"" : L"\\";
    if (length + wcslen(separator) + wcslen(name) >= MAX_PATH) return 0;
    _snwprintf(out, MAX_PATH, L"%ls%ls%ls", dir, separator, name);
    return 1;
}

static int game_hash(const WCHAR* dir, char hash[65]) {
    WCHAR path[MAX_PATH];
    return join_path(path, dir, L"SP2.exe") && sha256_file_hex(path, hash);
}

static int game_present(const WCHAR* dir) {
    WCHAR path[MAX_PATH];
    return join_path(path, dir, L"SP2.exe") && file_exists_w(path);
}

static char* read_vdf(const WCHAR* path) {
    HANDLE file = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE,
                              NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) return NULL;
    DWORD size = GetFileSize(file, NULL), read = 0;
    char* data = size && size <= 4u * 1024u * 1024u ? malloc((size_t)size + 1) : NULL;
    if (data && (!ReadFile(file, data, size, &read, NULL) || read != size)) {
        free(data);
        data = NULL;
    }
    CloseHandle(file);
    if (data) data[read] = '\0';
    return data;
}

/* Steam VDF strings are UTF-8 and escape literal backslashes. */
static int vdf_value(const char** cursor, const char* key, WCHAR out[MAX_PATH]) {
    char quoted_key[64];
    snprintf(quoted_key, sizeof(quoted_key), "\"%s\"", key);
    const char* scan = *cursor;
    while ((scan = strstr(scan, quoted_key)) != NULL) {
        scan += strlen(quoted_key);
        while (*scan == ' ' || *scan == '\t' || *scan == '\r' || *scan == '\n') ++scan;
        if (*scan != '"') continue;
        ++scan;
        char value[MAX_PATH * 4];
        size_t len = 0;
        while (*scan && *scan != '"') {
            if (scan[0] == '\\' && (scan[1] == '\\' || scan[1] == '"')) ++scan;
            if (len < sizeof(value) - 1) value[len++] = *scan;
            ++scan;
        }
        if (*scan != '"') break;
        ++scan;
        if (len == sizeof(value) - 1) continue;
        value[len] = '\0';
        if (MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, value, -1, out, MAX_PATH)) {
            *cursor = scan;
            return 1;
        }
    }
    return 0;
}

static int find_in_library(const WCHAR* library, WCHAR out[MAX_PATH]) {
    WCHAR manifest[MAX_PATH];
    if (!join_path(manifest, library, APP_MANIFEST)) return 0;
    char* data = read_vdf(manifest);
    if (data) {
        const char* cursor = data;
        WCHAR appid[MAX_PATH], folder[MAX_PATH], common[MAX_PATH];
        int found = vdf_value(&cursor, "appid", appid) && wcscmp(appid, L"389250") == 0;
        cursor = data;
        found = found && vdf_value(&cursor, "installdir", folder)
                && folder[0] && wcscmp(folder, L".") && wcscmp(folder, L"..")
                && !wcspbrk(folder, L"\\/:")
                && join_path(common, library, L"steamapps\\common")
                && join_path(out, common, folder) && game_present(out);
        free(data);
        if (found) return 1;
    }
    return join_path(out, library, DEFAULT_STEAM_DIR) && game_present(out);
}

static int scan_steam(const WCHAR* steam, WCHAR out[MAX_PATH]) {
    if (find_in_library(steam, out)) return 1;
    WCHAR path[MAX_PATH], library[MAX_PATH];
    if (!join_path(path, steam, L"steamapps\\libraryfolders.vdf")) return 0;
    char* data = read_vdf(path);
    if (!data) return 0;
    int found = 0;
    const char* cursor = data;
    while (!found && vdf_value(&cursor, "path", library)) {
        normalize_path(library);
        found = find_in_library(library, out);
    }
    free(data);
    return found;
}

static void detect_game(WCHAR out[MAX_PATH]) {
    static const struct { HKEY hive; REGSAM view; const WCHAR* value; } keys[] = {
        {HKEY_CURRENT_USER, 0, L"SteamPath"},
        {HKEY_LOCAL_MACHINE, KEY_WOW64_32KEY, L"InstallPath"},
        {HKEY_LOCAL_MACHINE, KEY_WOW64_64KEY, L"InstallPath"},
    };
    for (size_t i = 0; i < ARRAYSIZE(keys); ++i) {
        HKEY key;
        if (RegOpenKeyExW(keys[i].hive, L"Software\\Valve\\Steam", 0,
                          KEY_QUERY_VALUE | keys[i].view, &key) != ERROR_SUCCESS) continue;
        WCHAR steam[MAX_PATH];
        DWORD size = sizeof(steam), type = 0;
        LONG rc = RegQueryValueExW(key, keys[i].value, NULL, &type, (BYTE*)steam, &size);
        RegCloseKey(key);
        if (rc != ERROR_SUCCESS || (type != REG_SZ && type != REG_EXPAND_SZ)) continue;
        steam[MAX_PATH - 1] = 0;
        if (type == REG_EXPAND_SZ) {
            WCHAR expanded[MAX_PATH];
            DWORD length = ExpandEnvironmentStringsW(steam, expanded, MAX_PATH);
            if (!length || length > MAX_PATH) continue;
            wcscpy(steam, expanded);
        }
        normalize_path(steam);
        if (scan_steam(steam, out)) {
            normalize_path(out);
            return;
        }
    }
    WCHAR own[MAX_PATH];
    DWORD length = GetModuleFileNameW(NULL, own, MAX_PATH);
    if (length && length < MAX_PATH) {
        WCHAR* slash = wcsrchr(own, L'\\');
        if (slash) {
            slash[1] = 0;
            normalize_path(own);
            if (game_present(own)) {
                wcscpy(out, own);
                return;
            }
        }
    }
    out[0] = 0;
}

static size_t payload_size(const Payload* payload) {
    return (size_t)((uintptr_t)payload->end - (uintptr_t)payload->begin);
}

static int matches_payload(const WCHAR* path, const Payload* payload) {
    char expected[65], actual[65];
    if (!sha256_file_hex(path, actual)) return 0;
    sha256_mem_hex(payload->begin, payload_size(payload), expected);
    return strcmp(actual, expected) == 0;
}

static int write_new_file(const WCHAR* path, const uint8_t* data, size_t length, int* created) {
    HANDLE file = CreateFileW(path, GENERIC_WRITE, 0, NULL, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) return 0;
    if (created) *created = 1;
    int ok = 1;
    while (length) {
        DWORD count = length > 65536u ? 65536u : (DWORD)length;
        DWORD written = 0;
        if (!WriteFile(file, data, count, &written, NULL) || !written) {
            ok = 0;
            break;
        }
        data += written;
        length -= written;
    }
    if (ok) ok = FlushFileBuffers(file);
    CloseHandle(file);
    if (!ok && !created) DeleteFileW(path);
    return ok;
}

static int temporary_path(const WCHAR* dir, WCHAR out[MAX_PATH]) {
    GUID guid;
    WCHAR name[48];
    if (FAILED(CoCreateGuid(&guid)) || !StringFromGUID2(&guid, name, ARRAYSIZE(name))) return 0;
    wcscat(name, L".tmp");
    return join_path(out, dir, name);
}

static const char patch_game_marker[] = "Planet Alcatraz 2";
static const char patch_font_marker[] = "CBMFont::DrawTextRect";

static int contains_marker(const uint8_t* bytes, size_t size, const char* marker) {
    size_t length = strlen(marker);
    for (size_t i = 0; i + length <= size; ++i) {
        if (bytes[i] == (uint8_t)marker[0] && !memcmp(bytes + i, marker, length)) return 1;
    }
    return 0;
}

static FileState classify_payload(const WCHAR* path, size_t index) {
    const Payload* payload = &files[index];
    DWORD attributes = GetFileAttributesW(path);
    if (attributes == INVALID_FILE_ATTRIBUTES)
        return GetLastError() == ERROR_FILE_NOT_FOUND ? FILE_ABSENT : FILE_ERROR;
    const DWORD unsuitable = FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT;
    if (attributes & unsuitable) return FILE_ERROR;

    HANDLE file = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ,
                              NULL, OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT, NULL);
    if (file == INVALID_HANDLE_VALUE) return FILE_ERROR;
    BY_HANDLE_FILE_INFORMATION info;
    char actual[65], expected[65];
    FileState state = FILE_ERROR;
    if (!GetFileInformationByHandle(file, &info) || (info.dwFileAttributes & unsuitable) ||
            GetFileType(file) != FILE_TYPE_DISK || !sha256_handle_hex(file, actual)) goto done;
    sha256_mem_hex(payload->begin, payload_size(payload), expected);
    if (!strcmp(actual, expected)) {
        state = FILE_CURRENT;
    } else if (!strcmp(actual, payload->old_hash)) {
        state = FILE_OLD_PATCH;
    } else {
        state = FILE_THIRD_PARTY;
        DWORD size = info.nFileSizeLow;
        if (index == DLL_FILE && !info.nFileSizeHigh && size >= 16u * 1024u && size <= 4u * 1024u * 1024u) {
            uint8_t* bytes = malloc(size);
            DWORD read = 0;
            LARGE_INTEGER start = {0};
            if (!bytes || !SetFilePointerEx(file, start, NULL, FILE_BEGIN) ||
                    !ReadFile(file, bytes, size, &read, NULL) || read != size) {
                state = FILE_ERROR;
            } else if (contains_marker(bytes, size, patch_game_marker) &&
                       contains_marker(bytes, size, patch_font_marker)) {
                state = FILE_OLD_PATCH;
            }
            free(bytes);
        }
    }
done:
    CloseHandle(file);
    return state;
}

static void inspect_payloads(const WCHAR* dir, WCHAR paths[FILE_COUNT][MAX_PATH],
                             FileState states[FILE_COUNT]) {
    for (size_t i = 0; i < FILE_COUNT; ++i) {
        states[i] = join_path(paths[i], dir, files[i].name) ? classify_payload(paths[i], i) : FILE_ERROR;
    }
}

static int has_state(const FileState states[FILE_COUNT], FileState state) {
    return states[DLL_FILE] == state || states[MEDIA_FILE] == state;
}

static int backup_path(const WCHAR* dir, const Payload* payload, WCHAR out[MAX_PATH]) {
    WCHAR name[32];
    for (int slot = 0; slot <= 99; ++slot) {
        if (slot) _snwprintf(name, ARRAYSIZE(name), L"%ls.bak.%d", payload->name, slot);
        else _snwprintf(name, ARRAYSIZE(name), L"%ls.bak", payload->name);
        if (!join_path(out, dir, name)) return 0;
        if (GetFileAttributesW(out) == INVALID_FILE_ATTRIBUTES) return GetLastError() == ERROR_FILE_NOT_FOUND;
    }
    return 0;
}

static int delete_old_copy(const WCHAR* path) {
    if (DeleteFileW(path)) return 1;
    DWORD attributes = GetFileAttributesW(path);
    if (attributes == INVALID_FILE_ATTRIBUTES || !(attributes & FILE_ATTRIBUTE_READONLY) ||
            !SetFileAttributesW(path, attributes & ~FILE_ATTRIBUTE_READONLY)) return 0;
    if (DeleteFileW(path)) return 1;
    SetFileAttributesW(path, attributes);
    return 0;
}

static const WCHAR already_current[] =
    L"当前游戏目录已安装本版汉化补丁（v1.0.1），两个文件均通过 SHA-256 校验，无需重复安装。";
static const WCHAR upgrade_success[] =
    L"已成功更新至 v1.0.1。两个补丁文件均通过 SHA-256 校验。\n请从 Steam 启动游戏。";

static int install_patch(const WCHAR* dir, int backup_third_party, WCHAR* message, size_t cap) {
    WCHAR paths[FILE_COUNT][MAX_PATH], staged[FILE_COUNT][MAX_PATH], saved[FILE_COUNT][MAX_PATH];
    FileState states[FILE_COUNT];
    int written[FILE_COUNT] = {0}, moved[FILE_COUNT] = {0}, installed[FILE_COUNT] = {0};
    inspect_payloads(dir, paths, states);
    for (size_t i = 0; i < FILE_COUNT; ++i) {
        if (states[i] == FILE_ERROR) {
            _snwprintf(message, cap, L"无法安全检查 %ls。请检查目录路径长度、文件类型及读取权限。", files[i].name);
            return 0;
        }
    }
    for (size_t i = 0; i < FILE_COUNT; ++i) {
        if (states[i] == FILE_THIRD_PARTY && !backup_third_party) {
            _snwprintf(message, cap, L"%ls 属于第三方。请先同意备份该文件再安装。", files[i].name);
            return 0;
        }
    }
    if (states[DLL_FILE] == FILE_CURRENT && states[MEDIA_FILE] == FILE_CURRENT) {
        _snwprintf(message, cap, L"%ls", already_current);
        return 1;
    }

    size_t i;
    const WCHAR* failure = L"暂存或校验失败";
    for (i = 0; i < FILE_COUNT; ++i) {
        if (states[i] == FILE_CURRENT) continue;
        if (!temporary_path(dir, staged[i]) ||
                !write_new_file(staged[i], files[i].begin, payload_size(&files[i]), &written[i]) ||
                !matches_payload(staged[i], &files[i])) goto rollback;
    }
    failure = L"无法移走原文件或创建备份";
    for (i = 0; i < FILE_COUNT; ++i) {
        if (states[i] != FILE_OLD_PATCH && states[i] != FILE_THIRD_PARTY) continue;
        int have_path = states[i] == FILE_OLD_PATCH ? temporary_path(dir, saved[i])
                                                    : backup_path(dir, &files[i], saved[i]);
        if (!have_path || !MoveFileExW(paths[i], saved[i], MOVEFILE_WRITE_THROUGH)) goto rollback;
        moved[i] = 1;
    }
    failure = L"无法写入已校验的补丁文件";
    for (i = 0; i < FILE_COUNT; ++i) {
        if (states[i] == FILE_CURRENT) continue;
        if (!MoveFileExW(staged[i], paths[i], MOVEFILE_WRITE_THROUGH)) goto rollback;
        written[i] = 0;
        installed[i] = 1;
    }
    const WCHAR* leftover = NULL;
    for (i = 0; i < FILE_COUNT; ++i) {
        if (states[i] == FILE_OLD_PATCH && !delete_old_copy(saved[i])) leftover = saved[i];
    }
    const WCHAR* success = L"安装完成。两个补丁文件均通过 SHA-256 校验。\n请从 Steam 启动游戏。";
    if (has_state(states, FILE_THIRD_PARTY)) {
        success = L"安装完成。第三方原文件已备份为 .bak（重名时带数字后缀）。"
                  L"两个补丁文件均通过 SHA-256 校验。\n请从 Steam 启动游戏。";
    } else if (has_state(states, FILE_OLD_PATCH)) {
        success = upgrade_success;
    }
    if (leftover) _snwprintf(message, cap, L"%ls\n旧版临时文件清理失败：%ls", success, leftover);
    else _snwprintf(message, cap, L"%ls", success);
    return 1;

rollback: {
    const WCHAR* failed_file = files[i].name;
    const WCHAR* remaining = NULL;
    for (i = 0; i < FILE_COUNT; ++i) {
        if (written[i] && !DeleteFileW(staged[i])) remaining = staged[i];
        if (installed[i] && !DeleteFileW(paths[i])) remaining = paths[i];
    }
    for (i = 0; i < FILE_COUNT; ++i) {
        if (moved[i] && !MoveFileExW(saved[i], paths[i], MOVEFILE_WRITE_THROUGH)) remaining = saved[i];
    }
    if (remaining) {
        _snwprintf(message, cap, L"%ls 安装失败（%ls），且回滚未完成。请检查：%ls", failed_file, failure, remaining);
    } else {
        _snwprintf(message, cap, L"%ls 安装失败（%ls）。请检查目录权限，并确认游戏已关闭。", failed_file, failure);
    }
    return 0;
}
}

static int uninstall_patch(const WCHAR* dir, WCHAR* message, size_t cap) {
    WCHAR paths[FILE_COUNT][MAX_PATH];
    FileState states[FILE_COUNT];
    inspect_payloads(dir, paths, states);
    for (size_t i = 0; i < FILE_COUNT; ++i) {
        if (states[i] == FILE_THIRD_PARTY || states[i] == FILE_ERROR) {
            _snwprintf(message, cap,
                       L"无法确认 %ls 属于本汉化补丁（第三方文件、路径或权限异常）。不会删除任何补丁文件。",
                       files[i].name);
            return 0;
        }
    }
    if (states[DLL_FILE] == FILE_ABSENT && states[MEDIA_FILE] == FILE_ABSENT) {
        _snwprintf(message, cap, L"未检测到已安装的汉化补丁文件，当前即为原版状态。");
        return 1;
    }
    for (size_t i = 0; i < FILE_COUNT; ++i) {
        if (states[i] != FILE_ABSENT && !delete_old_copy(paths[i])) {
            _snwprintf(message, cap, L"无法删除 %ls。请关闭游戏、检查目录权限后重试。", files[i].name);
            return 0;
        }
    }
    _snwprintf(message, cap, L"补丁文件已清理，可以从 Steam 启动原版游戏。");
    return 1;
}

static int self_test_entries(const WCHAR* root, int cleanup) {
    WCHAR pattern[MAX_PATH], path[MAX_PATH];
    WIN32_FIND_DATAW entry;
    if (!join_path(pattern, root, L"*")) return -1;
    HANDLE find = FindFirstFileW(pattern, &entry);
    if (find == INVALID_HANDLE_VALUE) return -1;
    int count = 0, ok = 1;
    do {
        if (!wcscmp(entry.cFileName, L".") || !wcscmp(entry.cFileName, L"..")) continue;
        ++count;
        if (cleanup && (!join_path(path, root, entry.cFileName) || !DeleteFileW(path))) ok = 0;
    } while (FindNextFileW(find, &entry));
    if (GetLastError() != ERROR_NO_MORE_FILES) ok = 0;
    FindClose(find);
    return ok ? count : -1;
}

static int self_test_current(const WCHAR* dll, const WCHAR* media) {
    return matches_payload(dll, &files[DLL_FILE]) && matches_payload(media, &files[MEDIA_FILE]);
}

static int self_test_hash(const WCHAR* path, const char* expected) {
    char hash[65];
    return sha256_file_hex(path, hash) && !strcmp(hash, expected);
}

static int run_self_test(void) {
    WCHAR normalized[] = L"d:/steam/steamapps\\common\\PlanetAlcatraz2/";
    WCHAR drive[] = L"C:///\\";
    normalize_path(normalized);
    normalize_path(drive);
    if (wcscmp(normalized, L"d:\\steam\\steamapps\\common\\PlanetAlcatraz2") ||
            wcscmp(drive, L"C:\\")) return 10;

    WCHAR temp[MAX_PATH], root[MAX_PATH], exe[MAX_PATH], pak[MAX_PATH], ogm[MAX_PATH];
    WCHAR message[512], dll[MAX_PATH], media[MAX_PATH], backup[MAX_PATH], backup1[MAX_PATH];
    static const uint8_t sample[] = "abc";
    static const char digest[] = "BA7816BF8F01CFEA414140DE5DAE2223B00361A396177A9CB410FF61F20015AD";
    static const uint8_t third_party[] = "ReShade third-party binary";
    static const uint8_t next_third_party[] = "Another third-party binary";
    uint8_t old_dll[20 * 1024] = {0};
    char third_party_hash[65], next_hash[65], old_hash[65];
    memcpy(old_dll + 17, patch_game_marker, sizeof(patch_game_marker) - 1);
    memcpy(old_dll + sizeof(old_dll) - (sizeof(patch_font_marker) - 1),
           patch_font_marker, sizeof(patch_font_marker) - 1);
    sha256_mem_hex(old_dll, sizeof(old_dll), old_hash);
    sha256_mem_hex(third_party, sizeof(third_party) - 1, third_party_hash);
    sha256_mem_hex(next_third_party, sizeof(next_third_party) - 1, next_hash);

    char hash[65];
    DWORD length = GetTempPathW(MAX_PATH, temp);
    if (!length || length >= MAX_PATH || !temporary_path(temp, root) ||
            !join_path(exe, root, L"SP2.exe") || !join_path(pak, root, L"data.pak") ||
            !join_path(ogm, root, L"1c.ogm") || !join_path(dll, root, files[DLL_FILE].name) ||
            !join_path(media, root, files[MEDIA_FILE].name) ||
            !join_path(backup, root, L"d3d9.dll.bak") || !join_path(backup1, root, L"d3d9.dll.bak.1") ||
            !CreateDirectoryW(root, NULL)) return 11;
    int result = 11, cleaned;
    if (!write_new_file(exe, sample, sizeof(sample) - 1, NULL) ||
            !write_new_file(pak, sample, sizeof(sample) - 1, NULL) ||
            !write_new_file(ogm, sample, sizeof(sample) - 1, NULL)) goto cleanup;
    if (!game_hash(root, hash) || strcmp(hash, digest) || !strcmp(hash, kExpectedRuExeSha256)) goto cleanup;

    result = 12;
    if (!install_patch(root, 0, message, ARRAYSIZE(message)) ||
            !self_test_current(dll, media) || self_test_entries(root, 0) != 5) goto cleanup;

    result = 13;
    if (!install_patch(root, 0, message, ARRAYSIZE(message)) || wcscmp(message, already_current) ||
            !self_test_current(dll, media) || self_test_entries(root, 0) != 5) goto cleanup;

    result = 14;
    if (!DeleteFileW(dll) || !write_new_file(dll, old_dll, sizeof(old_dll), NULL) ||
            classify_payload(dll, DLL_FILE) != FILE_OLD_PATCH ||
            !install_patch(root, 0, message, ARRAYSIZE(message)) || wcscmp(message, upgrade_success) ||
            !self_test_current(dll, media) || self_test_entries(root, 0) != 5) goto cleanup;

    result = 15;
    if (!DeleteFileW(dll) || !write_new_file(dll, old_dll, sizeof(old_dll), NULL) ||
            !uninstall_patch(root, message, ARRAYSIZE(message)) ||
            classify_payload(dll, DLL_FILE) != FILE_ABSENT || classify_payload(media, MEDIA_FILE) != FILE_ABSENT ||
            !uninstall_patch(root, message, ARRAYSIZE(message)) || self_test_entries(root, 0) != 3) goto cleanup;

    result = 16;
    if (!write_new_file(dll, third_party, sizeof(third_party) - 1, NULL) ||
            install_patch(root, 0, message, ARRAYSIZE(message)) || !self_test_hash(dll, third_party_hash) ||
            uninstall_patch(root, message, ARRAYSIZE(message)) || !self_test_hash(dll, third_party_hash) ||
            self_test_entries(root, 0) != 4 ||
            !install_patch(root, 1, message, ARRAYSIZE(message)) || !self_test_hash(backup, third_party_hash) ||
            !self_test_current(dll, media) || self_test_entries(root, 0) != 6) goto cleanup;

    result = 17;
    if (!DeleteFileW(dll) || !write_new_file(dll, next_third_party, sizeof(next_third_party) - 1, NULL) ||
            !install_patch(root, 1, message, ARRAYSIZE(message)) ||
            !self_test_hash(backup, third_party_hash) || !self_test_hash(backup1, next_hash) ||
            !self_test_current(dll, media) || self_test_entries(root, 0) != 7 ||
            !DeleteFileW(backup) || !DeleteFileW(backup1) ||
            !uninstall_patch(root, message, ARRAYSIZE(message)) || self_test_entries(root, 0) != 3) goto cleanup;

    result = 18;
    if (!write_new_file(dll, old_dll, sizeof(old_dll), NULL) ||
            !write_new_file(media, third_party, sizeof(third_party) - 1, NULL) ||
            uninstall_patch(root, message, ARRAYSIZE(message)) || !self_test_hash(dll, old_hash)) goto cleanup;
    /* Let inspection read media99.bm but block its move after the DLL was moved. */
    HANDLE locked = CreateFileW(media, GENERIC_READ, FILE_SHARE_READ,
                                NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (locked == INVALID_HANDLE_VALUE) goto cleanup;
    int upgraded = install_patch(root, 1, message, ARRAYSIZE(message));
    CloseHandle(locked);
    if (upgraded || !wcsstr(message, L"media99.bm") || !self_test_hash(dll, old_hash) ||
            !self_test_hash(media, third_party_hash) || self_test_entries(root, 0) != 5) goto cleanup;

    result = 19;
    if (!self_test_hash(exe, digest) || !self_test_hash(pak, digest) || !self_test_hash(ogm, digest)) goto cleanup;
    result = 0;

cleanup:
    cleaned = self_test_entries(root, 1);
    if (!RemoveDirectoryW(root) || cleaned < 0) return 20;
    return result;
}

static void selected_path(WCHAR dir[MAX_PATH]) {
    GetWindowTextW(path_edit, dir, MAX_PATH);
    size_t len = wcslen(dir);
    while (len && dir[len - 1] == L' ') dir[--len] = 0;
    normalize_path(dir);
}

static void refresh_status(void) {
    WCHAR dir[MAX_PATH], label[256];
    char hash[65];
    selected_path(dir);
    if (!game_present(dir)) {
        SetWindowTextW(status_label, L"请选择包含 SP2.exe 的游戏目录。");
        return;
    }
    const WCHAR* game = L"已找到 SP2.exe，但无法读取或校验该文件。";
    if (game_hash(dir, hash)) {
        game = !strcmp(hash, kExpectedRuExeSha256)
                ? L"SP2.exe 已通过 Steam 俄语版校验。"
                : L"已找到 SP2.exe，版本与本补丁的测试版本不同。";
    }
    WCHAR paths[FILE_COUNT][MAX_PATH];
    FileState states[FILE_COUNT];
    inspect_payloads(dir, paths, states);
    const WCHAR* patch = L"当前状态：补丁文件不完整或权限受限，建议重新安装或检查目录权限。";
    if (states[DLL_FILE] == FILE_CURRENT && states[MEDIA_FILE] == FILE_CURRENT) {
        patch = L"当前状态：已安装本版汉化补丁（v1.0.1）。";
    } else if (has_state(states, FILE_THIRD_PARTY)) {
        patch = L"当前状态：检测到非本补丁的同名文件（安装时将提示备份）。";
    } else if (has_state(states, FILE_OLD_PATCH) && !has_state(states, FILE_ERROR)) {
        patch = L"当前状态：检测到旧版汉化补丁，点击“安装汉化”可直接覆盖升级。";
    } else if (states[DLL_FILE] == FILE_ABSENT && states[MEDIA_FILE] == FILE_ABSENT) {
        patch = L"当前状态：尚未安装汉化补丁。";
    }
    _snwprintf(label, ARRAYSIZE(label), L"%ls\n%ls", game, patch);
    SetWindowTextW(status_label, label);
}

static void browse(HWND hwnd) {
    BROWSEINFOW info = {0};
    info.hwndOwner = hwnd;
    info.lpszTitle = L"请选择包含 SP2.exe 的游戏目录";
    info.ulFlags = BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE | BIF_NONEWFOLDERBUTTON;
    PIDLIST_ABSOLUTE item = SHBrowseForFolderW(&info);
    if (!item) return;
    WCHAR path[MAX_PATH];
    if (SHGetPathFromIDListW(item, path)) {
        normalize_path(path);
        SetWindowTextW(path_edit, path);
        refresh_status();
    }
    CoTaskMemFree(item);
}

static void apply_patch(HWND hwnd, int install) {
    WCHAR dir[MAX_PATH], message[512];
    char hash[65];
    selected_path(dir);
    if (!game_hash(dir, hash)) {
        MessageBoxW(hwnd, L"无法读取 SP2.exe。请选择正确的游戏目录并检查权限。", L"请检查游戏目录", MB_ICONWARNING);
        return;
    }
    if (is_game_running()) {
        MessageBoxW(hwnd, L"请关闭 Planet Alcatraz 2 后再试。", L"游戏正在运行", MB_ICONWARNING);
        return;
    }
    if (install && strcmp(hash, kExpectedRuExeSha256) &&
            MessageBoxW(hwnd, L"当前 SP2.exe 与汉化补丁测试用的 Steam 俄语版不同，中文显示和字幕可能无法正常工作。\n\n"
                        L"可先在 Steam 检查游戏版本及文件完整性。是否继续安装？",
                        L"游戏版本不同", MB_YESNO | MB_ICONWARNING | MB_DEFBUTTON2) != IDYES) return;
    int backup_third_party = 0;
    if (install) {
        WCHAR paths[FILE_COUNT][MAX_PATH];
        FileState states[FILE_COUNT];
        inspect_payloads(dir, paths, states);
        if (!has_state(states, FILE_ERROR) && has_state(states, FILE_THIRD_PARTY)) {
            const WCHAR* names = states[DLL_FILE] != FILE_THIRD_PARTY ? L"media99.bm"
                                 : states[MEDIA_FILE] != FILE_THIRD_PARTY ? L"d3d9.dll"
                                 : L"d3d9.dll 和 media99.bm";
            _snwprintf(message, ARRAYSIZE(message),
                       L"检测到第三方文件 %ls。是否先将第三方同名文件备份为 .bak"
                       L"（若重名则使用 .bak.1 至 .bak.99），再安装本汉化补丁？", names);
            if (MessageBoxW(hwnd, message, L"备份第三方文件",
                            MB_YESNO | MB_ICONWARNING | MB_DEFBUTTON2) != IDYES) return;
            backup_third_party = 1;
        }
    }
    int ok = install ? install_patch(dir, backup_third_party, message, ARRAYSIZE(message))
                     : uninstall_patch(dir, message, ARRAYSIZE(message));
    MessageBoxW(hwnd, message, ok ? L"操作完成" : L"操作失败",
                MB_OK | (ok ? MB_ICONINFORMATION : MB_ICONERROR));
    refresh_status();
}

static int dpi = 96;

static int scale(int px) {
    return MulDiv(px, dpi, 96);
}

static HWND control(HWND window, const WCHAR* kind, const WCHAR* text,
                    DWORD style, DWORD extended, int x, int y, int w, int h, int id, HFONT font) {
    HWND child = CreateWindowExW(extended, kind, text, WS_CHILD | WS_VISIBLE | style,
                                  scale(x), scale(y), scale(w), scale(h),
                                  window, (HMENU)(INT_PTR)id, NULL, NULL);
    SendMessageW(child, WM_SETFONT, (WPARAM)font, TRUE);
    return child;
}

static LRESULT CALLBACK window_proc(HWND hwnd, UINT message, WPARAM wp, LPARAM lp) {
    switch (message) {
    case WM_CREATE: {
        ui_font = CreateFontW(-scale(15), 0, 0, 0, FW_NORMAL, 0, 0, 0, DEFAULT_CHARSET,
                              OUT_TT_PRECIS, CLIP_DEFAULT_PRECIS, CLEARTYPE_QUALITY, 0, L"Microsoft YaHei UI");
        title_font = CreateFontW(-scale(20), 0, 0, 0, FW_BOLD, 0, 0, 0, DEFAULT_CHARSET,
                                 OUT_TT_PRECIS, CLIP_DEFAULT_PRECIS, CLEARTYPE_QUALITY, 0, L"Microsoft YaHei UI");
        control(hwnd, L"STATIC", GAME_TITLE, 0, 0, 24, 22, 600, 31, 0, title_font);
        control(hwnd, L"STATIC", L"Steam 俄语原版（AppID 389250）", 0, 0, 24, 64, 600, 22, 0, ui_font);
        control(hwnd, L"STATIC", L"435 份文本、7 张中文界面贴图、开场视频 37 条中文字幕", 0, 0,
                24, 93, 600, 24, 0, ui_font);
        control(hwnd, L"STATIC", L"游戏目录（包含 SP2.exe）", 0, 0, 24, 134, 500, 23, 0, ui_font);
        path_edit = control(hwnd, L"EDIT", L"", ES_AUTOHSCROLL | WS_TABSTOP, WS_EX_CLIENTEDGE,
                            24, 162, 492, 30, PATH_EDIT, ui_font);
        SendMessageW(path_edit, EM_SETLIMITTEXT, MAX_PATH - 1, 0);
        control(hwnd, L"BUTTON", L"浏览…", WS_TABSTOP, 0, 526, 162, 98, 30, BROWSE, ui_font);
        status_label = control(hwnd, L"STATIC", L"", 0, 0, 24, 207, 600, 44, 0, ui_font);
        control(hwnd, L"BUTTON", L"安装汉化", WS_TABSTOP | BS_DEFPUSHBUTTON, 0, 264, 263, 112, 34, INSTALL, ui_font);
        control(hwnd, L"BUTTON", L"卸载汉化", WS_TABSTOP, 0, 388, 263, 112, 34, UNINSTALL, ui_font);
        control(hwnd, L"BUTTON", L"退出", WS_TABSTOP, 0, 512, 263, 112, 34, EXIT_INSTALLER, ui_font);
        WCHAR dir[MAX_PATH];
        detect_game(dir);
        SetWindowTextW(path_edit, dir);
        refresh_status();
        return 0;
    }
    case WM_COMMAND:
        switch (LOWORD(wp)) {
        case PATH_EDIT:
            if (HIWORD(wp) == EN_KILLFOCUS && status_label) refresh_status();
            break;
        case BROWSE: browse(hwnd); break;
        case INSTALL: apply_patch(hwnd, 1); break;
        case UNINSTALL: apply_patch(hwnd, 0); break;
        case EXIT_INSTALLER: DestroyWindow(hwnd); break;
        }
        return 0;
    case WM_DESTROY:
        DeleteObject(ui_font);
        DeleteObject(title_font);
        PostQuitMessage(0);
        return 0;
    default:
        return DefWindowProcW(hwnd, message, wp, lp);
    }
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, LPWSTR command, int show) {
    (void)previous;
    if (!wcscmp(command, L"--self-test")) return run_self_test();
    if (*command) return 2;

    HRESULT com = CoInitializeEx(NULL, COINIT_APARTMENTTHREADED);
    HDC screen = GetDC(NULL);
    if (screen) {
        dpi = GetDeviceCaps(screen, LOGPIXELSX);
        ReleaseDC(NULL, screen);
    }
    WNDCLASSEXW cls = {0};
    cls.cbSize = sizeof(cls);
    cls.lpfnWndProc = window_proc;
    cls.hInstance = instance;
    cls.hCursor = LoadCursorW(NULL, IDC_ARROW);
    cls.hIcon = LoadIconW(NULL, IDI_APPLICATION);
    cls.hbrBackground = GetSysColorBrush(COLOR_BTNFACE);
    cls.lpszClassName = L"SP2_ZH_Installer";
    int result = 1;
    if (RegisterClassExW(&cls)) {
        DWORD style = WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX;
        RECT rect = {0, 0, scale(648), scale(322)};
        AdjustWindowRect(&rect, style, FALSE);
        HWND window = CreateWindowExW(0, cls.lpszClassName, GAME_TITLE, style,
                        CW_USEDEFAULT, CW_USEDEFAULT, rect.right - rect.left, rect.bottom - rect.top,
                        NULL, NULL, instance, NULL);
        if (window) {
            ShowWindow(window, show);
            MSG msg;
            BOOL rc;
            while ((rc = GetMessageW(&msg, NULL, 0, 0)) > 0) {
                if (!IsDialogMessageW(window, &msg)) {
                    TranslateMessage(&msg);
                    DispatchMessageW(&msg);
                }
            }
            if (rc == 0) result = (int)msg.wParam;
        }
    }
    if (SUCCEEDED(com)) CoUninitialize();
    return result;
}

