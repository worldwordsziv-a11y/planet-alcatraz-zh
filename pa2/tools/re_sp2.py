"""Offline x86 analysis of the mapped SP2.exe image."""

import argparse
import hashlib
import json
import re
import struct
from collections import defaultdict, deque
from functools import cached_property
from pathlib import Path

import pefile
from capstone import CS_ARCH_X86, CS_GRP_CALL, CS_GRP_JUMP, CS_MODE_32, Cs
from capstone.x86 import X86_OP_IMM, X86_OP_MEM


ROOT = Path(__file__).resolve().parents[1]
IMAGE = ROOT / "work" / "sp2_mem.bin"
ANCHORS = (
    "media*.bm", "*.pak", "tables.pak", "dialogs.pak", "scripts.pak", "gui.pak",
    "data.pak", "Verdana", "Franklin Gothic", ".efn", "font%d.dds", "1c.ogm",
    "death_dogs.ogm", "theora", r"res\video\%s.mp3", ".ogm", "psYUV2RGB",
)
TEXT_SHA256 = "89221ed9a583f01e2d6a94675acfe05d899cff037f443b434134bff1d0696a89"


def va(value):
    return f"0x{value:08X}"


def asm(ins):
    return f"{va(ins.address)}  {ins.bytes.hex(' ').upper():<32} {ins.mnemonic} {ins.op_str}".rstrip()


def hits(data, pattern):
    start = 0
    while (pos := data.find(pattern, start)) >= 0:
        yield pos
        start = pos + 1


class Image:
    def __init__(self, path):
        self.data = path.read_bytes()
        pe = pefile.PE(data=self.data, fast_load=True)
        self.base = pe.OPTIONAL_HEADER.ImageBase
        if pe.FILE_HEADER.Machine != 0x14C or self.base != 0x400000:
            raise ValueError("expected the mapped SP2 x86 image based at 0x00400000")
        if len(self.data) != pe.OPTIONAL_HEADER.SizeOfImage:
            raise ValueError("image length differs from SizeOfImage")
        self.sections = {
            s.Name.rstrip(b"\0").decode(): (self.base + s.VirtualAddress, s.Misc_VirtualSize)
            for s in pe.sections
        }
        self.start, size = self.sections[".text"]
        self.end = self.start + size
        self.code = self.read(self.start, size)
        self.cs = Cs(CS_ARCH_X86, CS_MODE_32)
        self.cs.detail = True

    def read(self, address, size):
        offset = address - self.base
        if offset < 0 or size < 0 or offset + size > len(self.data):
            raise ValueError(f"image read outside mapped data at {va(address)}")
        return self.data[offset:offset + size]

    def u32(self, address):
        return struct.unpack("<I", self.read(address, 4))[0]

    def dis(self, address, size):
        return self.cs.disasm(self.read(address, size), address)

    def cstring(self, address):
        return self.read(address, min(256, self.base + len(self.data) - address)).split(b"\0", 1)[0]

    def xrefs(self, target):
        """Find candidate absolute operands and verify with Capstone."""
        found = {}
        for offset in hits(self.code, struct.pack("<I", target)):
            field = self.start + offset
            for address in range(max(self.start, field - 7), field):
                ins = next(self.dis(address, min(15, self.end - address)), None)
                if not ins:
                    continue
                if ins.imm_size == 4 and address + ins.imm_offset == field:
                    if ins.operands[-1].type == X86_OP_IMM and ins.operands[-1].imm & 0xffffffff == target:
                        found[address] = ins
                if ins.disp_size == 4 and address + ins.disp_offset == field:
                    if any(op.type == X86_OP_MEM and op.mem.disp & 0xffffffff == target for op in ins.operands):
                        found[address] = ins
        decoded = [i for i in found.values() if i.address in self.boundaries]
        return sorted(decoded, key=lambda ins: ins.address)

    @cached_property
    def boundaries(self):
        scan = Cs(CS_ARCH_X86, CS_MODE_32)
        scan.skipdata = True
        return {
            address for address, _, mnemonic, _ in scan.disasm_lite(self.code, self.start)
            if mnemonic != ".byte"
        }

    @cached_property
    def edges(self):
        found = defaultdict(list)
        for match in re.finditer(b"[\xe8\xe9]", self.code[:-4]):
            offset = match.start()
            source = self.start + offset
            target = source + 5 + struct.unpack_from("<i", self.code, offset + 1)[0]
            if self.start <= target < self.end:
                found[target].append(source)
        return found

    def strings(self, query):
        pattern = query.encode("ascii").lower()
        for section in (".rdata", ".data", ".text"):
            start, size = self.sections[section]
            data = self.read(start, size)
            for offset in hits(data.lower(), pattern):
                left = offset
                right = offset + len(pattern)
                while left and 32 <= data[left - 1] <= 126 and offset - left < 160:
                    left -= 1
                while right < size and 32 <= data[right] <= 126 and right - offset < 160:
                    right += 1
                if right == size or data[right] != 0:
                    continue
                yield start + left, data[left:right].decode("ascii")
                # In this image a semicolon byte abuts some aligned literals.
                # Let the instruction operand distinguish the two starts.
                if data[left:left + 1] == b";" and (left + 1) % 4 == 0:
                    yield start + left + 1, data[left + 1:right].decode("ascii")

    def cfg(self, entry, upper=None):
        """Follow intraprocedural direct branches; indirect branches end a block."""
        if upper is None:
            upper = min(entry + 0x5000, self.end)
            for ins in self.dis(entry, upper - entry):
                if ins.mnemonic == "int3":
                    upper = ins.address
                    break
        seen = {}
        todo = deque([entry])
        while todo:
            address = todo.popleft()
            while entry <= address < upper and address not in seen:
                ins = next(self.dis(address, min(15, self.end - address)), None)
                if not ins or ins.mnemonic in {"int3", "ud2"}:
                    break
                seen[address] = ins
                address += ins.size
                if ins.mnemonic.startswith("ret") or ins.mnemonic in {"int", "hlt"}:
                    break
                if ins.mnemonic.startswith(("j", "loop")):
                    if ins.operands[0].type == X86_OP_IMM:
                        todo.append(ins.operands[0].imm)
                    if ins.mnemonic == "jmp":
                        break
        return sorted(seen.values(), key=lambda ins: ins.address)

    def instruction(self, address):
        if address not in self.boundaries:
            raise ValueError(f"{va(address)} is outside the decoded instruction boundaries")
        return next(self.dis(address, min(15, self.end - address)))

    def references(self, entry):
        direct = []
        for address in self.edges[entry]:
            if address not in self.boundaries:
                continue
            ins = self.instruction(address)
            if ins.mnemonic in {"call", "jmp"} and ins.op_str == hex(entry):
                direct.append(ins)
        pointers = []
        for section in (".rdata", ".data"):
            start, size = self.sections[section]
            for offset in hits(self.read(start, size), struct.pack("<I", entry)):
                pointers.append({"va": va(start + offset), "section": section, "aligned": offset % 4 == 0})
        return {
            "direct_calls": [va(i.address) for i in direct if i.mnemonic == "call"],
            "direct_tail_jumps": [va(i.address) for i in direct if i.mnemonic == "jmp"],
            "absolute_operands": [asm(i) for i in self.xrefs(entry)],
            "data_pointer_candidates": pointers,
        }

    def likely_entries(self, address, window=0x1000):
        """Nearby aligned boundary and relative-call candidates for exploration."""
        candidates = []
        for entry in range(max(self.start, address - window), address + 1):
            pre = self.read(entry - 1, 1)
            first = self.read(entry, 1)
            if entry % 16 == 0 and first not in (b"\xcc", b"\x90", b"\x00"):
                if pre in (b"\xcc", b"\x90", b"\xc3") or entry in self.edges:
                    candidates.append(entry)
        return candidates


# Names without a diagnostic string or symbol are descriptive labels.
# Stack cleanup is independently checked against reachable RET instructions.
FUNCTIONS = {
    "archives": (
        ("Startup", 0x439E30, "__cdecl", "启动初始化入口", 0),
        ("AttachBase", 0x5A4480, "__cdecl", "bool(path)", 0),
        ("AttachPatches", 0x5A4850, "__cdecl", "bool()", 0),
        ("EnumerateAndMount", 0x5A4660, "__cdecl", "bool(pattern, registerEntry)", 0),
        ("SortedInsertName", 0x5A44B0, "__thiscall", "void(name, scratch)", 8),
        ("MountArchive", 0x5A4320, "__cdecl", "bool(path, registerEntry)", 0),
        ("RegisterMediaEntry", 0x5A3770, "__cdecl", "bool(entry*)", 0),
        ("RegisterAddonEntry", 0x5A4080, "__cdecl", "bool(entry*)", 0),
        ("DisableOldEntry", 0x6C4B90, "__cdecl", "void(entry*)，尾调用 0x006C0AF0", 0),
        ("SwitchAddonView", 0x6C6160, "__cdecl", "void(bool enable)", 0),
    ),
    "font": (
        ("CBMFont::Load", 0x541CD0, "__thiscall", "int32(const char* name, int32 size, int32 bold)", 12),
        ("CBMFont::CalcRect", 0x541AC0, "__thiscall", "void(RECT* inOut, const char* text, uint32 flags)", 12),
        ("CBMFont::DrawStringSimple", 0x542450, "__thiscall", "void(int32 x, int32 y, uint32 argb, const char* text, uint32 flags, uint32 shadowArgb, uint32 braceArgb)", 28),
        ("CBMFont::DrawTextRect", 0x5428A0, "__thiscall", "void(RECT* rect, uint32 argb, const char* text, uint32 flags, uint32 shadowArgb, uint32 braceArgb)", 24),
        ("CBMFont::PushBatchVert", 0x542070, "__thiscall", "void(float x, float y, float z)", 12),
        ("CBMFont::DrawGlyph", 0x5420B0, "__thiscall", "void(int32 x, int32 y, uint8 glyph)，glyph 占 4 字节栈槽", 12),
        ("CBMFont::DrawLine", 0x542680, "__thiscall", "void(int32 x, int32 y, uint32 argb, const char* text, uint32 flags, uint32 braceArgb)", 24),
        ("CBMFont::DrawLineSpaced", 0x542750, "__thiscall", "void(int32 x, int32 y, const char* begin, const char* end, int32 gapsPlusOne, int32 extraWidth, uint32 flags, uint32 argb, uint32 braceArgb)", 36),
        ("CBMFont::Ctor", 0x541FD0, "__thiscall", "CBMFont*()", 0),
        ("CBMFont::DeletingDtor", 0x542010, "__thiscall", "CBMFont*(uint32 flags)", 4),
        ("GrowBatchVertices", 0x541EB0, "__thiscall", "void(int32 capacity)", 4),
        ("AppendBatchVertex", 0x541F60, "__thiscall", "int32(const Vertex24*)", 4),
        ("LoadFiveSlots", 0x51E040, "__thiscall", "void()", 0),
        ("Font_c::Select", 0x6AC780, "__thiscall", "void()", 0),
        ("Font_c::MeasureLine", 0x6AC4A0, "__thiscall", "float(const char* text, float widthArg, int32 limit, uint32 arg4, uint32 arg5)，末两槽语义待确认", 20),
        ("Font_c::DrawLine", 0x6AC840, "__thiscall", "void(float x, float y, const char* text, float baselineOffset, float boundsPad, uint32 packedSpacing, const uint32* argb, bool snapToPixels, uint32 drawControl)，末槽完整语义待确认", 36),
        ("FontSet_c::Select", 0x6AD060, "__thiscall", "Font_c*，调用后从 EAX 取对象", 0),
        ("FontSet_c::DrawWrapped", 0x6AD2D0, "__thiscall", "float(float x, float y, uint32 argb, const char* text, uint32 flags, float widthArg, float lineGap)", 28),
        ("FontSet_c::Load", 0x6AD8A0, "__thiscall", "bool(const char* name)，格式 %s.fnt", 4),
        ("DrawFontSetText", 0x6AD560, "__cdecl", "全局 FontSet 格式化文字包装，变参", 0),
        ("DrawFontSetRect", 0x6AD610, "__cdecl", "全局 FontSet 格式化矩形文字包装，变参", 0),
        ("GuiTextPaint", 0x5430C0, "__thiscall", "void(int32 event)，event 5 进入 DrawTextRect", 4),
    ),
    "renderer": (
        ("DrawSetTexture", 0x60E8B0, "__cdecl", "void(RenderTexture_c*)", 0),
        ("DrawTextureCombine", 0x60E910, "__cdecl", "void(int32 mode)", 0),
        ("DrawSetTextureFilter", 0x60EFA0, "__cdecl", "void(bool enable)", 0),
        ("DrawSetBlendOp", 0x60E970, "__cdecl", "void(int32 op)，转发状态 0xAB", 0),
        ("DrawSetBlend", 0x60E9D0, "__cdecl", "void(int32 src, int32 dst)，末尾跳转至 SetRenderState", 0),
        ("SetRenderState", 0x606A40, "__cdecl", "void(uint32 state, uint32 value)", 0),
        ("DrawColor", 0x60FA70, "__cdecl", "void(const uint32* argb)", 0),
        ("DrawBegin", 0x60FC20, "__cdecl", "void(int32 primitiveMode)", 0),
        ("DrawTexCoord0", 0x60F9D0, "__cdecl", "void(float u, float v)", 0),
        ("DrawPosition", 0x60F800, "__cdecl", "void(float x, float y, float z)", 0),
        ("DrawEnd", 0x610230, "__cdecl", "void()", 0),
        ("DrawSubmit", 0x60FDA0, "__cdecl", "void(int32 mode, const Vertex24* vertices, int32 count)", 0),
        ("RenderTexture_c::SetTexture", 0x6078F0, "__thiscall", "void(int32 stage)", 4),
    ),
    "video": (
        ("OpenMovieDialog", 0x52FB50, "__thiscall", "void(const char* name)", 4),
        ("SetMovieDialogFile", 0x4E2FB0, "__thiscall", "void(const char* filename)", 4),
        ("GuiLoadImageOrMovie", 0x548AB0, "__thiscall", "void(const char* filename)", 4),
        ("LoadRenderTexture", 0x60DEC0, "__cdecl", "RenderTexture_c*(const char* filename, bool bypassLookup, uint8 loadMode)", 0),
        ("CreateTheoraTexture", 0x6B9960, "__cdecl", "RenderTheoraTexture_c*(FileEntry* source)", 0),
        ("RenderTheoraTexture_c::Ctor", 0x6B8610, "__thiscall", "RenderTheoraTexture_c*(FileEntry* source)", 4),
        ("RenderTheoraTexture_c::BufferData", 0x6B7910, "__thiscall", "int32()，读取最多 4096 字节并提交 Ogg 同步缓冲", 0),
        ("RenderTheoraTexture_c::DeviceFound", 0x6B7990, "__thiscall", "void()，建立 Y/U/V 纹理和暂存纹理", 0),
        ("RenderTheoraTexture_c::GetFrameData", 0x6B8DA0, "__thiscall", "void(bool forceUpdate)", 4),
        ("theora_decode_packetin", 0x71C3D0, "__cdecl", "int32(theora_state*, ogg_packet*)", 0),
        ("theora_decode_YUVout", 0x71C4D0, "__cdecl", "int32(theora_state*, yuv_buffer*)", 0),
        ("RenderTheoraTexture_c::SetYUV", 0x6B9740, "__thiscall", "bool(int32 firstStage)", 4),
        ("RenderVideoTexture_c::SetTexture", 0x6B8150, "__thiscall", "bool(int32 stage)，单平面分支", 4),
        ("MovieDialogPaint", 0x4E3120, "__thiscall", "void(int32 event)，0x38 时绘制/推进", 4),
        ("MovieImagePaint", 0x547820, "__thiscall", "void(int32 event)，movie_image 子控件绘制入口", 4),
        ("DrawVideoYuvQuad", 0x544040, "__cdecl", "void(const RECT* dst, const RECT* src, RenderTheoraTexture_c* texture)", 0),
        ("BindPixelShaderByIndex", 0x6111D0, "__cdecl", "void(int32 shaderIndex)，间接尾调", 0),
        ("BindD3DPixelShader", 0x610710, "__thiscall", "void()，设备 vtable +0x1AC", 0),
        ("GuiTextureQuad", 0x543B20, "__cdecl", "void(const RECT* dst, const RECT* src, RenderTexture_c* texture)", 0),
        ("RenderClock", 0x6B5180, "__cdecl", "double()，x87 ST(0)", 0),
        ("RenderTheoraTexture_c::DeletingDtor", 0x6B9CB0, "__thiscall", "析构入口，vtable slot 0", 4),
    ),
}


def function_record(image, name, entry, convention, signature, cleanup):
    body = image.cfg(entry, 0x6101E8 if entry == 0x60FDA0 else None)
    returns = [ins for ins in body if ins.mnemonic == "ret"]
    if returns:
        actual = {int(ins.op_str or "0", 0) for ins in returns}
        if actual != {cleanup}:
            raise ValueError(f"{name} {va(entry)} RET cleanup {actual}, expected {cleanup}")
    entry_ins = []
    for ins in image.dis(entry, 32):
        if ins.mnemonic == "int3" or ins.address >= entry + 16:
            break
        entry_ins.append(ins)
        if ins.mnemonic.startswith("ret") or ins.mnemonic == "jmp":
            break
    stolen = []
    size = 0
    for ins in entry_ins:
        stolen.append(ins)
        size += ins.size
        if size >= 5:
            break
    return {
        "name": name, "va": va(entry), "rva": va(entry - image.base),
        "calling_convention": convention, "signature": signature,
        "callee_cleanup_bytes": cleanup, "returns": [asm(ins) for ins in returns],
        "tail_jumps": [
            asm(ins) for ins in body if ins.mnemonic == "jmp" and ins.operands[0].type == X86_OP_IMM
            and ins.operands[0].imm not in {item.address for item in body}
        ],
        "first_16_bytes": image.read(entry, 16).hex(" ").upper(),
        "entry_instructions": [asm(ins) for ins in entry_ins],
        "instruction_boundaries": [ins.address + ins.size - entry for ins in entry_ins],
        "whole_instruction_prefix_for_5_bytes": size if size >= 5 else None,
        "prefix_control_transfer": [
            asm(ins) for ins in stolen if ins.group(CS_GRP_CALL) or ins.group(CS_GRP_JUMP)
        ],
        "references": image.references(entry),
    }


def evidence(image, sites):
    return [asm(image.instruction(site)) for site in sites]


def field(image, offset, meaning, *sites):
    return {"offset": f"0x{offset:X}", "meaning": meaning, "evidence": evidence(image, sites)}


def global_state(image, address, meaning, *sites):
    return {"va": va(address), "meaning": meaning, "evidence": evidence(image, sites)}


def group_evidence(image, groups):
    return {label: evidence(image, sites) for label, sites in groups.items()}


def archive_report(image):
    packages = [image.cstring(address).decode("ascii") for address in range(0xA216E0, 0xA21900, 0x20)]
    if len(packages) != 17 or any(not name.endswith(".pak") for name in packages):
        raise ValueError("invalid base PAK array")
    # Model only the proven registration rule. The synthetic paths all collide
    # with an existing package one at a time, so equal payloads cannot hide precedence.
    targets = ["tables.pak", "dialogs.pak", "scripts.pak", "gui.pak", "data.pak", "media01.bm"]
    layer_order = packages + sorted(["media99.bm", "MEDIA01.BM"], key=str.lower)
    layer_order = [name.lower() for name in layer_order]
    collisions = {}
    for archive in targets:
        path = f"probe/{archive}.txt"
        candidates = {archive: {path: f"original:{archive}"}, "media99.bm": {path: "localized"}}
        baseline = {key: value for layer in layer_order[:-1] for key, value in candidates.get(layer, {}).items()}
        with_patch = {key: value for layer in layer_order for key, value in candidates.get(layer, {}).items()}
        if baseline[path] != f"original:{archive}" or with_patch[path] != "localized":
            raise ValueError(f"archive precedence model failed for {archive}")
        collisions[archive] = {"synthetic_path": path, "winner_before": archive, "winner_after": "media99.bm"}
    return {
        "pak_table_va": va(0xA216E0), "pak_table_stride": 32, "base_order": packages,
        "wildcard_order": [image.cstring(address).decode("ascii") for address in (0x769860, 0x769854)],
        "excluded_basename": image.cstring(0x769848).decode("ascii"),
        "archive_name_order": "FindFirstFileA / FindNextFileA 枚举后逐字节转小写，再按无符号字节字典序升序；非自然数字排序。media.bm 排除在通配循环之外，另有独立加载分支。",
        "duplicate_entry_rule": "PAK 和 media*.bm 同走 0x005A3770。同一 VFS 键的旧条目先停用，再写入新条目指针；后挂载者胜出。addon*.bm 独立注册并受 0x01451BD4 控制。",
        "overlay_collision_model": collisions,
        "runtime_limits": "六项为离线索引规则验证。实际包须使用引擎认可的 BM 格式与 VFS 路径；损坏包、后续更高排序归档、启用的 addon 或不同查找模式须在运行期区分。本阶段未启动游戏，也未向游戏目录写入测试包。",
        "evidence": group_evidence(image, {
            "PAK 固定表、存在检查、挂载与通配阶段": (0x439F31, 0x439F3F, 0x439F4C, 0x439F54, 0x439F57, 0x43A03C),
            "通配组与回调": (0x5A4851, 0x5A4856, 0x5A485B, 0x5A4867, 0x5A486C, 0x5A4871, 0x5A4945, 0x5A48DF),
            "枚举、归一化、过滤、排序、按 256 字节递进挂载": (0x5A4690, 0x5A46F4, 0x5A4706, 0x5A470F, 0x5A4716, 0x5A4726, 0x5A4738, 0x5A47E6, 0x5A47F5),
            "字典序比较、二分插入和移动": (0x5A4544, 0x5A4564, 0x5A4578, 0x5A457A, 0x5A464C, 0x5A42C9, 0x5A42FA),
            "PAK 与 media 共用登记、旧条目停用与替换": (0x5A448C, 0x5A4426, 0x5A34C8, 0x5A3777, 0x5A3780, 0x5A37CE, 0x6C4C38, 0x5A37ED),
            "addon 状态和替换表": (0x6C616A, 0x6C6171, 0x6C617A, 0x6C6181, 0x6C61ED, 0x6C62B6),
        }),
    }


def check_installed_archive_indices(directory, base_order):
    """Read archive directories and test shadowing on real VFS names."""
    from pak_tool import read_index

    names = {path.name.lower(): path for path in directory.iterdir() if path.is_file()}
    media = sorted(name for name in names if re.fullmatch(r"media.*\.bm", name) and name != "media.bm")
    if "media99.bm" in media:
        raise ValueError("existing media99.bm makes the hypothetical overlay comparison ambiguous")
    ordered = [name for name in base_order if name in names] + media
    target_names = ("tables.pak", "dialogs.pak", "scripts.pak", "gui.pak", "data.pak", "media01.bm")
    selected = set(target_names)
    baseline, counts = {}, {}
    for name in ordered:
        entries, _ = read_index(str(names[name]))
        counts[name] = len(entries)
        for entry in entries:
            baseline[entry["name_bytes"]] = (name, entry["name"])
    overlay_paths = {}
    for name in target_names:
        eligible = [
            (key, label) for key, (archive, label) in baseline.items()
            if archive == name and key.isascii() and label.lower().endswith((".csv", ".py", ".dds", ".efn"))
        ]
        if not eligible:
            raise ValueError(f"no eligible current VFS path in {name}")
        key, label = min(eligible)
        overlay_paths[key] = label
    with_overlay = {
        key: ("media99.bm", overlay_paths[key])
        if key in overlay_paths and (archive in base_order or archive < "media99.bm")
        else (archive, label)
        for key, (archive, label) in baseline.items()
    }
    changed = {key for key, record in with_overlay.items() if record != baseline[key]}
    if changed != overlay_paths.keys() or {baseline[key][0] for key in changed} != selected:
        raise ValueError("unexpected overlay results on installed archive indices")
    return {
        "source": "只读检查游戏安装目录的实际归档索引，模拟新增 media99.bm 的六条同路径记录",
        "entry_counts": counts,
        "matched": [
            {"path": overlay_paths[key], "winner_before": baseline[key][0], "winner_after": with_overlay[key][0]}
            for key in sorted(changed)
        ],
        "unaffected_index_keys": len(baseline) - len(changed),
    }


def font_report(image):
    if image.u32(0x75FC2C) != 0x542010:
        raise ValueError("unexpected CBMFont deleting destructor slot")
    slots = [
        {
            "slot": index,
            "owner_offset": f"0x{0x10 + 4 * index:X}",
            "global_pointer_va": va(0xB6E830 + 4 * index),
            "name_va": va(name_pointer),
            "name": image.cstring(name_pointer).decode("ascii"),
            "bold": image.u32(0xA21C64 + 4 * index),
        }
        for index, name_pointer in enumerate(struct.unpack("<5I", image.read(0xA21C50, 20)))
    ]
    modes = []
    for address in range(0xA4E860, 0xA4E860 + 24 * 48, 48):
        width, height, refresh, *sizes = struct.unpack("<8I", image.read(address, 32))
        if width == height == 0:
            break
        label = image.cstring(address + 32).decode("ascii")
        if label != f"{width}x{height}":
            raise ValueError(f"unexpected resolution label at {va(address)}")
        modes.append({"row_va": va(address), "mode": label, "refresh_hz": refresh, "point_sizes": sizes})
    return {
        "slots": slots, "slot_name_table_va": va(0xA21C50), "bold_table_va": va(0xA21C64),
        "cbmfont_vtable_va": va(0x75FC2C),
        "resolution_table_va": va(0xA4E860), "resolution_stride": 48,
        "resolution_index_va": va(0xABC3AC), "resolution_rows": modes,
        "efn_format": image.cstring(0x75FC1C).decode("ascii"),
        "object_fields": [
            field(image, 0x004, "256 个 8 字节字形。槽内 +0/+2 为图集坐标（16 位），+4 左距 int8，+5 宽 uint8，+6 右距 int8，+7 保留/未定；步进为左距 + 宽 + 右距。", 0x541DB4, 0x541DF7, 0x541BA9, 0x541BB1, 0x541BB5, 0x542115),
            field(image, 0x804, "bold 参数原值", 0x541D3A),
            field(image, 0x808, "行高，EFN 载入的 int32，驱动测量、裁剪和换行", 0x541DA3, 0x541AD2, 0x542A99),
            field(image, 0x80C, "EFN 第二个 32 位度量字段，具体语义未定", 0x541DAB),
            field(image, 0x810, "EFN 第一段名称缓冲", 0x541D76),
            field(image, 0x910, "EFN 第二段字符串，作为图集纹理文件名", 0x541D8A, 0x541E17, 0x541E18),
            field(image, 0xA10, "RenderTexture_c* 图集", 0x541E22, 0x54252F),
            field(image, 0xA14, "float 图集宽 - 1", 0x541E54, 0x54213F),
            field(image, 0xA18, "float 图集高 - 1", 0x541E72, 0x542147),
            field(image, 0xA1C, "批处理开关，构造为 0。该字段的已识别访问只有构造写入和绘制检查", 0x541FFE, 0x542208, 0x542522, 0x54299C),
            field(image, 0xA20, "顶点数组容量；+0xA24 为数组指针；+0xA28 为数量；每顶点 24 字节", 0x54209D, 0x541F63, 0x541F8A),
            field(image, 0xA2C, "暂存顶点 xyz；+0xA38 颜色、+0xA3C u、+0xA40 v", 0x542076, 0x542086, 0x542094, 0x542555, 0x542264, 0x54226C),
            field(image, 0xA44, "批处理脏矩形 RECT", 0x54264A, 0x542656, 0x542667, 0x542C0C, 0x542C25),
        ],
        "render_texture_fields": [
            field(image, 0x24, "宽 uint32", 0x541E3C),
            field(image, 0x28, "高 uint32", 0x541E5A),
            field(image, 0x4C, "普通图集 RenderTexture_c 的 IDirect3DTexture9*，传给设备 vtable +0x104 的 SetTexture", 0x6079A2, 0x6079B2),
        ],
        "independent_font_fields": [
            field(image, 0x20, "Font_c 字形表起点，8 字节步长", 0x6ACAC4, 0x6ACAC9),
            field(image, 0x820, "Font_c 整数像素高度", 0x6ACA1E, 0x6ACAB9),
            field(image, 0x924, "Font_c 水平缩放 float；+0x928 是纵向缩放", 0x6ACB03, 0x6ACA26),
            field(image, 0x934, "Font_c 绘制偏移 float", 0x6AC84C),
            field(image, 0x938, "Font_c 已解析纹理名称/描述指针，+0x93C 为 RenderTexture_c*", 0x6AC7D7, 0x6AC7EF, 0x6AC91E),
        ],
        "brace_behavior": "braceArgb 非零时，遇到 { 先切旁白色，遇到 } 后恢复主色。flags & 0x8000 时，两侧括号均跳过绘制和字符推进，关闭括号仍恢复颜色。该切色走 DrawColor；批处理正在使用时，是否出现与普通路径相同的旁白颜色须实机核验，批暂存颜色是 this+0xA38。",
        "evidence": group_evidence(image, {
            "五槽字号与加载调用": (0x51E040, 0x51E047, 0x51E051, 0x51E059, 0x51E05F, 0x51E064, 0x51E09D, 0x51E0D6, 0x51E10D, 0x51E146),
            "EFN 文件名与 BMFN 标记": (0x541D04, 0x541D0A, 0x541D43, 0x541D4C, 0x541D56, 0x541D60),
            "外部调用实例": (0x477DA4, 0x427F22, 0x548E71, 0x543125, 0x6AD524),
            "旁白两条路径与隐藏标志": (0x54258D, 0x542597, 0x542572, 0x5425A8, 0x5425FF, 0x5426CC, 0x5427B3),
            "矩形行辅助函数的实际调用": (0x542A8E, 0x542AD8, 0x542B4B, 0x542BEF),
            "独立 .fnt 路径": (0x6AD8B4, 0x6AC7E5, 0x6AC7EF, 0x6AC91E, 0x6ACA63, 0x6ACCC7, 0x6ACED2, 0x6AD5FD, 0x6AD6C2),
        }),
        "coverage_limits": "全 .text 枚举相对 CALL/JMP 的指令边界并搜索绝对操作数和 .rdata/.data 原始指针，包括独立 Font_c 路径。数据指针候选须结合表和构造确认。统计含递归、内部辅助调用；动态生成与进程外模块的调用点需要运行期确认。",
    }


def renderer_report(image):
    return {
        "pa1_name_map": {
            "EngSetTexture": "DrawSetTexture 0x0060E8B0",
            "EngSetState1": "DrawTextureCombine 0x0060E910",
            "EngSetState2": "DrawSetTextureFilter 0x0060EFA0",
            "EngSetAlphaBlend": "DrawSetBlendOp 0x0060E970 对应原字体调用位置；实际 alpha enable 是 SetRenderState(27, value)，矩形文字序列未单独调用",
            "EngSetBlendFunc": "DrawSetBlend 0x0060E9D0",
            "EngSetColor": "DrawColor 0x0060FA70",
            "EngBeginDraw": "DrawBegin 0x0060FC20",
            "EngEmitUV": "DrawTexCoord0 0x0060F9D0",
            "EngEmitXYZ": "DrawPosition 0x0060F800",
            "EngEndDraw": "DrawEnd 0x00610230",
        },
        "globals": {
            "g_clip_rect": global_state(image, 0xA25A50, "RECT，LTRB 连续四个 int32", 0x5420C1, 0x5420ED, 0x5420FD, 0x542109),
            "g_z_depth_int": global_state(image, 0xB6E9A8, "int32 UI 深度，转成 float", 0x542237, 0x542C41),
            "g_z_bias_flt": global_state(image, 0x74E9C8, "字形 z = float(depth) - 0.95", 0x54223F),
            "g_quad_count": global_state(image, 0xB97AE4, "字形四边形计数；0x2AA 时 flush 并重开", 0x54255E, 0x54234F, 0x542360, 0x54237B),
            "g_pending_vertices": global_state(image, 0xF114C4, "待提交顶点数；每个四边形发 6 点", 0x60F87E, 0x6102AE),
            "g_d3d_device": global_state(image, 0xCB0C98, "引擎 IDirect3DDevice9* 全局", 0x6079A5, 0x61011D),
        },
        "draw_sequences": {
            "simple": "DrawSetTexture(atlas) → DrawColor(&argb) → DrawBegin(4) → glyph × N → DrawEnd()",
            "rect": "DrawSetTexture(atlas) → DrawTextureCombine(2) → DrawSetTextureFilter(false) → DrawSetBlendOp(1) → DrawSetBlend(5,6) → DrawColor(&argb) → DrawBegin(4) → 行辅助 → DrawEnd()",
            "glyph_immediate": "裁剪与 UV 修正 → (DrawTexCoord0, DrawPosition) × 6；0x2AA 四边形时先 DrawEnd/DrawBegin",
            "glyph_batch": "裁剪与 UV 修正 → (写暂存 U/V, PushBatchVert) × 6；顶点进入对象数组",
            "submit": "DrawEnd 读取引擎顶点数组和数量，调用 DrawSubmit。0x0060FF63 通过纹理 vtable +0x1C 绑定，0x0061012C 调 IDirect3DDevice9::DrawPrimitive（vtable +0x144）。",
        },
        "evidence": group_evidence(image, {
            "简单文字实际调用": (0x542536, 0x542540, 0x542547, 0x5425CE, 0x542622),
            "矩形文字实际调用": (0x5429C1, 0x5429C8, 0x5429CE, 0x5429D5, 0x5429DE, 0x5429E8, 0x5429EF, 0x542BFD),
            "两套顶点提交": (0x542274, 0x54234A, 0x54238F, 0x5423A3, 0x542429, 0x6102C3, 0x60FF63, 0x61012C),
            "混合状态映射": (0x60EA15, 0x60EA1F, 0x60EA27, 0x606A50, 0x4E3211, 0x4E3213),
        }),
    }


def video_report(image):
    theora_vtable = 0x9F8824
    for offset, expected in {0: 0x6B9CB0, 8: 0x6B7990, 0x1C: 0x6B8150, 0x24: 0x6B9740, 0x40: 0x6B8DA0}.items():
        if image.u32(theora_vtable + offset) != expected:
            raise ValueError(f"unexpected Theora vtable slot +{offset:#x}")
    if image.u32(0x7523AC) != 0x4E3120:
        raise ValueError("unexpected MovieDialog paint slot")
    if image.u32(0x75FE9C) != 0x547820 or image.u32(0x7888A8) != 0x610710:
        raise ValueError("unexpected movie image or pixel shader virtual method")
    return {
        "open_chain": "1c.ogm 在 0x0043A206 被复制后通过 PostMessageA(0x8004) 排队，消息跳表 0x0043BAE8 的第 3 项分派至 0x0043AE8E。0x0052FB50 归一化扩展名并形成 MP3 路径，经 0x004E2FB0 → 0x00548AB0 → 0x0060DEC0 → 0x006B9960 → 0x006B8610。death_dogs.ogm 未找到可确认的硬编码 xref，使用共用 .ogm 入口追踪，需实机命中验证。",
        "theora_vtable_va": va(theora_vtable), "movie_dialog_vtable_va": va(0x7523A8),
        "movie_image_vtable_va": va(0x75FE98), "yuv_shader_index": 12,
        "yuv_shader_pointer_slot_va": va(0xF2DD08),
        "theora_slots": {f"+0x{offset:X}": va(image.u32(theora_vtable + offset)) for offset in range(0, 0x44, 4)},
        "movie_fields": [
            field(image, 0x61C, "外层对象的 MovieDialog*", 0x52FC53, 0x52FC61),
            field(image, 0x34, "MovieDialog 目标矩形，按分辨率和视频纵横比绘制上下黑边", 0x4E318B, 0x4E3197, 0x4E3258),
            field(image, 0x94, "MovieDialog 的内层控件指针；内层控件自己的 +0x94 是 RenderTexture_c*，两层分别读取", 0x4E3153, 0x4E2FC7, 0x4E2FCD, 0x547A2B),
            field(image, 0x98, "MovieDialog 音频读取量/分配长度", 0x4E2FDC, 0x4E334D),
            field(image, 0x9C, "MovieDialog 音频读取缓冲指针", 0x4E3017, 0x4E3353),
            field(image, 0xA0, "MovieDialog 启动时 GetTickCount()，用于播放期间比较时间", 0x4E301D, 0x4E3023, 0x4E3304),
        ],
        "movie_image_fields": [
            field(image, 0x34, "目标控件 RECT；YUV 分支以本矩形为基础做纵横比与横向调整，实际使用传给 0x00544040 的 dst", 0x5478BE, 0x547945, 0x547949, 0x547962),
            field(image, 0x94, "加载成功的 RenderTheoraTexture_c* 或其他 RenderTexture_c*", 0x547A2B, 0x547826, 0x5478D1),
            field(image, 0x98, "源纹理像素 RECT", 0x54795A, 0x5479CF),
        ],
        "texture_fields": [
            field(image, 0x1C, "源文件描述符指针，源对象 +0x0C 用于打开文件", 0x6B8674, 0x6B86BC, 0x6B86CC),
            field(image, 0x24, "帧宽；+0x28 帧高", 0x6B8B83, 0x6B8B86),
            field(image, 0x4C, "Y 平面 GPU 纹理双缓冲，从 +0x4C 按 index*4 取指针", 0x6B9542, 0x6B98B1),
            field(image, 0x54, "Y 平面可锁定暂存纹理", 0x6B94DC, 0x6B9533),
            field(image, 0x58, "当前纹理槽 0/1；-1 为无有效槽", 0x6B8E12, 0x6B8E3E, 0x6B98AE),
            field(image, 0x5C, "两个槽对应的帧号，即 +0x5C/+0x60", 0x6B8E19, 0x6B8E41, 0x6B96FE),
            field(image, 0x64, "已解码包/帧进度，初始化 -1", 0x6B8C47, 0x6B9211),
            field(image, 0x68, "double，调度时记录的引擎时钟参考值", 0x6B8DD8, 0x6B8E06, 0x6B9157),
            field(image, 0x74, "int32 目标帧；按 clock 差乘 fps 计算增量", 0x6B8DDB, 0x6B8DF4, 0x6B8E09),
            field(image, 0x7C, "float fps，Theora fps numerator / denominator", 0x6B8B69, 0x6B8B91, 0x6B8BB3, 0x6B8DDE),
            field(image, 0x80, "源文件打开后的读取对象", 0x6B86D6),
            field(image, 0x418, "内嵌 theora_state", 0x6B91C8, 0x6B9319),
            field(image, 0x560, "解码/时钟已启动标志；+0x561 结束标志", 0x6B914B, 0x6B9275, 0x6B8DA9),
            field(image, 0x588, "U 平面双缓冲 GPU 纹理", 0x6B95FC, 0x6B98E7),
            field(image, 0x590, "V 平面双缓冲 GPU 纹理", 0x6B96BC, 0x6B991D),
            field(image, 0x598, "可锁定的 U/V 共用暂存纹理", 0x6B9572, 0x6B9632),
        ],
        "upload": {
            "lockrect_vtable_offset": "0x4C",
            "unlockrect_vtable_offset": "0x50",
            "update_texture_vtable_offset": "0x7C",
            "set_texture_vtable_offset": "0x104",
            "planes": [
                {"plane": "Y", "lock_call": va(0x6B94ED), "row_copy": va(0x6B9519), "unlock_call": va(0x6B953B), "upload_call": va(0x6B9553)},
                {"plane": "U", "lock_call": va(0x6B9586), "row_copy": va(0x6B95CE), "unlock_call": va(0x6B95F5), "upload_call": va(0x6B9613)},
                {"plane": "V", "lock_call": va(0x6B9646), "row_copy": va(0x6B968E), "unlock_call": va(0x6B96B5), "upload_call": va(0x6B96D3)},
            ],
            "format": "0x32 = D3DFMT_L8；Y 全分辨率，U/V 半宽半高。锁输出是 {Pitch, pBits}，按行拷贝。这个解码上传函数没有 CPU RGB 帧输出。",
            "present": "MovieDialogPaint 在 0x004E336C 虚调用 movie_image 子控件 0x00547820。YUV 分支在 0x00547962 调 0x00544040，后者以 stage 0 虚调 SetYUV，绑定 0/1/2 三平面，再以 shader 索引 12 绑定 psYUV2RGB（指针表 0x00F2DCD8 + 12*4 = 0x00F2DD08）。该函数发 6 个顶点，在 0x00544316 调 DrawEnd，最终在 0x0061012C 调 D3D9 DrawPrimitive。另有通用纹理分支 0x005479DA → 0x00543B20 和 0x005479E2 → DrawEnd。两个视频实际走哪一条分支需探针记录。",
        },
        "clock": "优先读取成功绑定的槽 index=*(int32*)(this+0x58)，以 frame=*(int32*)(this+0x5C+4*index)、t=frame/fps 对字幕。目标帧 +0x74 与解码进度 +0x64 用于排查掉帧和预取。时序探针应核准首帧零点、暂停/跳过、帧重复与 MP3 同步。",
        "subtitle_plan": [
            "32 位 d3d9.dll 代理在 0x0052FB50 记录原始参数，在 0x004E2FB0 或 0x00548AB0 记录最终路径。仅匹配目标 .ogm 基名，把成功加载的 RenderTheoraTexture_c* 关联到当前设备和播放实例。重播时重置，析构/离开电影和设备 Reset 时清理。",
            "优先 Hook 0x00544040，在原函数返回后使用入口 dst 和当前纹理槽生成字幕。按已关联的 Theora 对象过滤，并验证 0x00544316 的提交发生。若运行期走单纹理分支，则改在 0x00547820 退出后叠加，限定 event=0x38、纹理对象匹配且命中调用点 0x005479E2。探针同时记录 0x006B9740/0x006B8150 与设备 DrawPrimitive、活动 shader 和 viewport。",
            "把已排版的抗锯齿中文字形图集作为独立 D3D9 覆盖层，在匹配的视频提交之后、同一 scene 内合成。保存并恢复 D3D9 状态（着色器、纹理、混合、顶点声明、viewport/scissor 等），按视频矩形定位字幕。去重以每个呈现周期为单位，重复视频帧仍需在下一次画面重绘时合成。L8 锁定缓冲只承载单平面字节。",
            "实机验收两个片名、25/30 fps、首帧与尾帧、帧丢弃、重复开关、Alt-Tab/Reset、实际纹理 stage/格式及外置音轨偏差。该阶段仅输出挂钩设计。",
        ],
        "evidence": group_evidence(image, {
            "片名、消息、扩展名、MP3、打开": (0x43A206, 0x43A234, 0x43AE78, 0x43AE87, 0x43AE94, 0x43C18A, 0x52FB63, 0x52FBBE, 0x52FC21, 0x52FC61, 0x4E2FC2, 0x548AE1, 0x60E129, 0x6B9984),
            "Theora 调度与解码": (0x6B8628, 0x6B8DC8, 0x6B8E09, 0x6B91D0, 0x6B9211, 0x6B9320, 0x6B96FE),
            "L8 创建 / LockRect / UpdateTexture": (0x6B7A27, 0x6B7A35, 0x6B94ED, 0x6B9519, 0x6B953B, 0x6B9553, 0x6B9586, 0x6B9613, 0x6B9646, 0x6B96D3),
            "纹理绑定、shader 与最终 2D COM 提交": (0x5440A4, 0x6B9751, 0x6B98C2, 0x6B98F8, 0x6B992E, 0x612AE0, 0x612AED, 0x5440AF, 0x5440B7, 0x611254, 0x61125E, 0x610799, 0x6107A0, 0x544316, 0x60FF49, 0x60FF4D, 0x61012C),
            "movie_image 虚表与绘制分支": (0x4E2F6A, 0x4E2F79, 0x5499FE, 0x4E336C, 0x547962, 0x5479DA, 0x5479E2),
            "MovieDialog 黑边/子控件": (0x4E3123, 0x4E3153, 0x4E329E, 0x4E32ED, 0x4E32F5, 0x4E3304, 0x4E3344, 0x4E336C),
        }),
    }


def build_report(image, archive_dir=None):
    code_hash = hashlib.sha256(image.code).hexdigest()
    if code_hash != TEXT_SHA256:
        raise ValueError(f"unexpected SP2 .text SHA-256 {code_hash}; review the address evidence for this build")
    verified_edges = {
        0x439F4C: 0x5A4480, 0x43A03C: 0x5A4850, 0x5A485B: 0x5A4660,
        0x5A4726: 0x5A44B0, 0x5A47E6: 0x5A4320, 0x5A37CE: 0x6C4B90,
        0x51E064: 0x541CD0, 0x542493: 0x541AC0, 0x5425CE: 0x5420B0,
        0x542274: 0x542070, 0x542A8E: 0x542750, 0x542BEF: 0x542680,
        0x5429C1: 0x60E8B0, 0x5429DE: 0x60E9D0, 0x542BFD: 0x610230,
        0x43AE94: 0x52FB50, 0x52FC61: 0x4E2FB0, 0x4E2FC2: 0x548AB0,
        0x548AE1: 0x60DEC0, 0x60E129: 0x6B9960, 0x6B9984: 0x6B8610,
        0x6B91D0: 0x71C3D0, 0x6B9320: 0x71C4D0, 0x547962: 0x544040,
        0x5440B7: 0x6111D0, 0x544316: 0x610230, 0x6102C3: 0x60FDA0,
    }
    for source, target in verified_edges.items():
        ins = image.instruction(source)
        if ins.mnemonic != "call" or ins.operands[0].type != X86_OP_IMM or ins.operands[0].imm != target:
            raise ValueError(f"expected CALL {va(target)} at {va(source)}")
    if image.u32(0x43BAE8 + (0x8004 - 0x8001) * 4) != 0x43AE8E:
        raise ValueError("unexpected target for the movie-open message")
    report = {
        "image": {"base": va(image.base), "size": va(len(image.data)),
                  "sha256": hashlib.sha256(image.data).hexdigest(), "text_sha256": code_hash,
                  "architecture": "x86-32", "address_rule": "VA = image_base + dump offset"},
        "method": "只读分析映射镜像，区段来自 PE 头，按 RVA 读取。Capstone 校验指令边界、调用目标、RET、vtable 槽和关键数据。人工语义标签由脚本复核定位证据。一代源码比较只作语义参考。",
        "anchors": {},
        "archives": archive_report(image),
        "font": font_report(image),
        "renderer": renderer_report(image),
        "video": video_report(image),
    }
    for query in ANCHORS:
        matches = []
        for address, value in sorted(set(image.strings(query))):
            refs = image.xrefs(address)
            if refs or value.lower() == query.lower() or query == "Franklin Gothic":
                matches.append({"va": va(address), "text": value, "code_xrefs": [asm(ins) for ins in refs]})
        report["anchors"][query] = matches
    for group, specs in FUNCTIONS.items():
        report[group]["functions"] = [function_record(image, *spec) for spec in specs]
    for record in report["font"]["functions"]:
        if record["name"].startswith("CBMFont::"):
            refs = record["references"]
            refs["direct_calls_from_outside_cbmfont"] = [
                site for site in refs["direct_calls"] if not 0x541AC0 <= int(site, 16) < 0x542C40
            ]
    if archive_dir is not None:
        report["archives"]["installed_index_check"] = check_installed_archive_indices(
            archive_dir, report["archives"]["base_order"]
        )
    return report


def markdown_report(report):
    image = report["image"]
    lines = [
        "# SP2 Phase 1A 离线逆向", "",
        f"32 位 x86 映射镜像，基址 `{image['base']}`，大小 `{image['size']}`。",
        f"镜像 SHA-256 `{image['sha256']}`。", "",
        report["method"], "",
    ]

    def snippets(groups):
        for label, instructions in groups.items():
            lines.extend([f"#### {label}", "", "```asm", *instructions, "```", ""])

    def fields(label, records):
        lines.extend([f"### {label}", "", "| 偏移 | 含义 | 指令 VA |", "|---|---|---|"])
        for record in records:
            sites = ", ".join(ins.split()[0] for ins in record["evidence"])
            lines.append(f"| `+{record['offset']}` | {record['meaning']} | {sites} |")
        lines.append("")

    def funcs(records):
        lines.extend(["### 函数与入口", "",
                      "| 函数 | VA | 约定和参数 | RET 清栈 | CALL / JMP | 前 16 字节 | 指令结束偏移 | 5 字节跳转所需长度 |",
                      "|---|---|---|---:|---:|---|---|---:|"])
        for record in records:
            refs = record["references"]
            prefix = record["whole_instruction_prefix_for_5_bytes"] or "—"
            boundaries = " / ".join(str(n) for n in record["instruction_boundaries"])
            cleanup = str(record["callee_cleanup_bytes"]) if record["returns"] else "尾调或无已解析 RET"
            lines.append(f"| {record['name']} | `{record['va']}` | `{record['calling_convention']}` {record['signature']} | "
                         f"{cleanup} | {len(refs['direct_calls'])} / {len(refs['direct_tail_jumps'])} | "
                         f"`{record['first_16_bytes']}` | {boundaries} | {prefix} |")
        lines.extend(["", "结束偏移从入口起计，单位为字节，最后一条可跨过第 16 字节。极短函数的原始 16 字节可能带填充。"
                      "前缀包含相对跳转或调用时需要重定位，JSON 列出相应指令、返回点和目标引用。跨 DLL/虚调用覆盖需实机确认。", ""])

    arcs = report["archives"]
    lines.extend(["## 1. 归档加载与覆盖", "", "基础包按硬编码表顺序逐个检查，存在时挂载。顺序如下。", "",
                  " → ".join(f"`{name}`" for name in arcs["base_order"]), "",
                  arcs["archive_name_order"], "", arcs["duplicate_entry_rule"], "",
                  "`media99.bm` 在现有 `media01.bm` 之后，可覆盖六个目标归档的同路径条目。", "",
                  arcs["runtime_limits"], ""])
    if "installed_index_check" in arcs:
        check = arcs["installed_index_check"]
        lines.extend([check["source"] + f"。其余 {check['unaffected_index_keys']:,} 个索引键保持原查找结果。", "",
                      "| 实际索引路径 | 加入前 | 加入后 |", "|---|---|---|"])
        lines.extend(f"| `{row['path']}` | {row['winner_before']} | {row['winner_after']} |" for row in check["matched"])
        lines.append("")
    funcs(arcs["functions"])
    snippets(arcs["evidence"])

    font = report["font"]
    lines.extend(["## 2. 字体", "", f"加载格式为 `{font['efn_format']}`；DDS 名从 EFN 第二段字符串读取。"
                  "本镜像中未找到 `font%d.dds` 的可验证交叉引用。独立 `Font_c` / `FontSet_c` 路径使用 `%s.fnt`。",
                  "", font["brace_behavior"], "", font["coverage_limits"], "",
                  "### 槽位与分辨率", "", "| 槽位 | 宿主偏移 | 全局 | 字体 | bold |",
                  "|---:|---|---|---|---:|"])
    for slot in font["slots"]:
        lines.append(f"| {slot['slot']} | +{slot['owner_offset']} | {slot['global_pointer_va']} | {slot['name']} | {slot['bold']} |")
    lines.extend(["", f"分辨率表 `{font['resolution_table_va']}`，索引 `{font['resolution_index_va']}`，步长 48 字节。",
                  "", "| 行 VA | 分辨率 | 刷新率 | 5 槽字号 |", "|---|---|---:|---|"])
    for row in font["resolution_rows"]:
        lines.append(f"| {row['row_va']} | {row['mode']} | {row['refresh_hz']} | {', '.join(map(str, row['point_sizes']))} |")
    lines.append("")
    fields("CBMFont 对象布局", font["object_fields"])
    fields("普通图集 RenderTexture_c", font["render_texture_fields"])
    fields("独立 Font_c 布局", font["independent_font_fields"])
    funcs(font["functions"])
    snippets(font["evidence"])

    renderer = report["renderer"]
    lines.extend(["## 3. 2D 渲染", "", "| 一代标签 | 二代接口 |", "|---|---|"])
    lines.extend(f"| {name} | {value} |" for name, value in renderer["pa1_name_map"].items())
    lines.extend(["", "| 全局 | VA | 含义 |", "|---|---|---|"])
    for name, record in renderer["globals"].items():
        lines.append(f"| {name} | `{record['va']}` | {record['meaning']} |")
    lines.append("")
    lines.extend(f"- **{name}**　{value}" for name, value in renderer["draw_sequences"].items())
    lines.append("")
    funcs(renderer["functions"])
    snippets(renderer["evidence"])

    video = report["video"]
    lines.extend(["## 4. OGM 视频与外挂字幕", "", video["open_chain"], "", video["clock"], "",
                  video["upload"]["format"], "", video["upload"]["present"], "",
                  f"Theora vtable `{video['theora_vtable_va']}`，MovieDialog vtable `{video['movie_dialog_vtable_va']}`。", "",
                  "| 平面 | LockRect 调用点 | 行复制 | UnlockRect 调用点 | UpdateTexture 调用点 |",
                  "|---|---|---|---|---|"])
    for plane in video["upload"]["planes"]:
        lines.append("| " + " | ".join(plane.values()) + " |")
    lines.append("")
    fields("对话框与控件布局", video["movie_fields"])
    fields("movie_image 子控件", video["movie_image_fields"])
    fields("RenderTheoraTexture_c 布局", video["texture_fields"])
    funcs(video["functions"])
    lines.extend(["### 字幕挂钩与探针", ""])
    lines.extend(f"{index}. {step}" for index, step in enumerate(video["subtitle_plan"], 1))
    lines.append("")
    snippets(video["evidence"])
    lines.append("完整的锚点、调用点、vtable、栈平衡和指令证据见 [sp2_re_report.json](sp2_re_report.json)。")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, default=IMAGE)
    parser.add_argument("--anchors", nargs="*", help="print string xrefs")
    parser.add_argument("--dis", nargs=2, metavar=("VA", "SIZE"))
    parser.add_argument("--cfg", nargs="+", metavar="VA")
    parser.add_argument("--calls", nargs="+", metavar="VA")
    parser.add_argument("--refs", nargs="+", metavar="VA")
    parser.add_argument("--out", type=Path, default=ROOT / "work")
    parser.add_argument("--archive-dir", type=Path, help="optionally cross-check installed PAK/BM indices read-only")
    args = parser.parse_args()
    image = Image(args.image)
    if args.anchors is None and not any((args.dis, args.cfg, args.calls, args.refs)):
        if not args.out.resolve().is_relative_to(ROOT):
            parser.error("--out must be inside the project workspace")
        report = build_report(image, args.archive_dir)
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "sp2_re_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        (args.out / "sp2_re_report.md").write_text(markdown_report(report), encoding="utf-8", newline="\n")
        print(f"Reports written to {args.out}")
        return
    if args.anchors is not None:
        for query in args.anchors or ANCHORS:
            print(query)
            for address, value in sorted(set(image.strings(query))):
                refs = image.xrefs(address)
                if not refs and value.lower() != query.lower() and query != "Franklin Gothic":
                    continue
                print(f"  {va(address)} {value}")
                for ins in refs:
                    entries = image.likely_entries(ins.address, 0x150)
                    print(f"    {asm(ins)}  nearby: {' '.join(map(va, entries[-4:]))}")
    if args.dis:
        for ins in image.dis(*(int(value, 0) for value in args.dis)):
            print(asm(ins))
    for value in args.cfg or ():
        print(value)
        for ins in image.cfg(int(value, 0)):
            print(asm(ins))
    for value in args.calls or ():
        target = int(value, 0)
        print(value, " ".join(map(va, image.edges[target])))
    for value in args.refs or ():
        print(value)
        for ins in image.xrefs(int(value, 0)):
            print(asm(ins))


if __name__ == "__main__":
    main()
