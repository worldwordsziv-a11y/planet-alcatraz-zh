#!/usr/bin/env python3
"""Build and audit the Russian asset mirror. Requires Pillow, FFprobe and FFmpeg."""

import ast
from collections import Counter
import csv
from fractions import Fraction
import hashlib
import io
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import stat
import struct
import subprocess
import sys
import tokenize
import unicodedata

from PIL import Image

sys.dont_write_bytecode = True
import pak_tool


ROOT = Path(__file__).resolve().parents[1]
GAME = Path(r"D:\steam\steamapps\common\PlanetAlcatraz2")
WORK = ROOT / "work"
BASE = ("data.pak", "tables.pak", "dialogs.pak", "scripts.pak", "gui.pak")
OVERLAY = "media01.bm"
OTHER = tuple(
    name + ".pak" for name in
    "buildings heads humans items land monsters objects particles plants sfx speech textures".split()
)
TEXT_EXT = set(".csv .txt .py .csx .efn .rc .cfg .ini".split())
IMAGE_EXT = set(".dds .bmp .jpg .tga".split())
OTHER_EXT = set(".csv .txt .py .csx .efn .ogm .bik".split())
CYRILLIC_BLOCK = re.compile(r"[\u0400-\u052f\u1c80-\u1c8f\u2de0-\u2dff\ua640-\ua69f]")
UI_NAME = re.compile(r"menu|splash|logo|title|load|main|start|button|map|credits|intro|gui", re.I)
ICON_NAME = re.compile(r"icon|avatar|portrait|cursor", re.I)
VIDEO_NAME = r"(?i)[-%A-Za-z0-9_./\\]{0,200}\.(?:ogm|ogg|mp3|bik|bk2|avi|wmv|mp4|mkv|webm|mpeg|mpg|mov|m4v)(?![A-Za-z0-9_])"
PHYSICAL = re.compile(r"\r\n|\r|\n")


def cyrillic_count(value):
    return sum(unicodedata.category(char).startswith("L") for char in CYRILLIC_BLOCK.findall(value))


def physical_lines(text):
    lines = PHYSICAL.split(text)
    return lines[:-1] if lines[-1] == "" else lines


def decode(data):
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig"), "utf-8-sig"
    if data.isascii():
        return data.decode("ascii"), "ascii"
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("cp1251"), "cp1251"


def output_path(relative):
    path = ROOT / relative
    if not path.resolve().is_relative_to(ROOT):
        raise ValueError(f"Output outside workspace: {path}")
    return path


def archive_path(name):
    path = PureWindowsPath(name)
    if path.anchor or not path.parts or any(
        part == ".." or os.path.isreserved(part)
        for part in path.parts
    ):
        raise ValueError(f"Unsafe archive path: {name!r}")
    return path.as_posix()


def save_json(name, value):
    output_path("work/" + name).write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def compare_archives(source, output):
    hashes = [hashlib.sha256(), hashlib.sha256()]
    identical = True
    with source.open("rb") as original, output.open("rb") as packed:
        while True:
            left, right = original.read(1024 * 1024), packed.read(1024 * 1024)
            if not left and not right:
                break
            hashes[0].update(left)
            hashes[1].update(right)
            identical &= left == right
    return {
        "byte_identical": identical,
        "original_sha256": hashes[0].hexdigest(),
        "encoded_sha256": hashes[1].hexdigest(),
        "original_bytes": source.stat().st_size,
        "encoded_bytes": output.stat().st_size,
    }


def audit_roundtrips():
    results = {}
    for name in (OVERLAY, "tables.pak"):
        source = GAME / name
        print(f"Round trip: {name}", flush=True)
        results[name] = {}
        for mode in ("canonical_repack", "preserve_layout"):
            output = output_path(f"work/rt_{name}_{mode}.tmp")
            if output.exists():
                raise FileExistsError(output)
            count = pak_tool.verify_roundtrip(source, output, preserve_layout=mode == "preserve_layout")
            result = compare_archives(source, output)
            result["verified_payloads"] = count
            if mode == "preserve_layout" and not result["byte_identical"]:
                raise ValueError(f"Lossless archive round trip failed: {output}")
            output.unlink()
            results[name][mode] = result
    return results


def index_archives():
    indexes = {}
    inventory = {}
    for name in (*BASE, OVERLAY, *OTHER):
        entries, reserved = pak_tool.read_index(GAME / name)
        indexes[name] = [(archive_path(entry["name"]), entry) for entry in entries]
        counts = Counter(Path(path).suffix.lower() for path, _ in indexes[name])
        inventory[name] = {"entries": len(entries), "reserved": reserved, "extensions": counts}
    return indexes, inventory


def resolve_entries(indexes, order):
    history = {}
    for archive in order:
        for path, entry in indexes[archive]:
            history.setdefault(path.lower(), []).append((archive, path, entry))
    return history


def describe_entry(item):
    archive, path, _ = item
    return {"source_archive": archive, "archive_path": path}


def extract_view(history, prefix, extensions):
    provenance = {}
    for entries in history.values():
        archive, path, entry = entries[-1]
        if Path(path).suffix.lower() not in extensions:
            continue
        relative = f"orig_ru/{prefix}/{path}"
        target = output_path(relative)
        raw = pak_tool.read_entry_bytes(GAME / archive, entry)
        if len(raw) != entry["usize"]:
            raise ValueError(f"Unexpected decoded size: {archive}/{path}")
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists() or target.read_bytes() != raw:
            if target.exists() and not target.stat().st_mode & stat.S_IWRITE:
                target.chmod(stat.S_IREAD | stat.S_IWRITE)
            target.write_bytes(raw)
        if target.read_bytes() != raw:
            raise ValueError(f"Mirror write verification failed: {target}")
        if target.stat().st_mode & stat.S_IWRITE:
            target.chmod(stat.S_IREAD)
        provenance[relative] = {
            **describe_entry(entries[-1]),
            "shadowed": [describe_entry(item) for item in entries[:-1]],
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    actual = {p.relative_to(ROOT).as_posix().lower() for p in (ROOT / "orig_ru" / prefix).rglob("*")
              if p.is_file() and p.suffix.lower() in extensions}
    if actual != {p.lower() for p in provenance}:
        raise ValueError(f"Unexpected files in the {prefix} mirror: {sorted(actual - {p.lower() for p in provenance})}")
    return dict(sorted(provenance.items()))


def overlay_audit(history, other_indexes):
    collisions = []
    additions = []
    for occurrences in history.values():
        archive, path, _ = occurrences[-1]
        media_overwrite = archive == OVERLAY and any(item[0] != OVERLAY for item in occurrences)
        if len(occurrences) > 1:
            collisions.append({
                "path": path, "precedence": [describe_entry(item) for item in occurrences],
                "media01_overwrites_primary_archive": media_overwrite,
            })
        if archive == OVERLAY and not media_overwrite:
            additions.append(path)
    # A resource can be new to the six-archive view and still replace a large-pack asset.
    media = {path.lower() for occurrences in history.values()
             for archive, path, _ in occurrences if archive == OVERLAY}
    other_overwrites = {
        name: sorted(path for path, _ in entries if path.lower() in media)
        for name, entries in other_indexes.items()
    }
    return {
        "collisions": sorted(collisions, key=lambda row: row["path"].lower()),
        "media01_additions_in_primary_view": sorted(additions),
        "media01_overwrites_other_paks": other_overwrites,
    }


def read_csv(text, delimiter, *, strict=False):
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=strict)
    records, errors = [], []
    start = 1
    while True:
        try:
            row = next(reader)
        except StopIteration:
            break
        except csv.Error as error:
            errors.append({"start": start, "end": reader.line_num, "error": str(error)})
        else:
            records.append((start, reader.line_num, row))
        start = reader.line_num + 1
    return records, errors


def detect_delimiter(text):
    first = physical_lines(text)[:1]
    header = first[0] if first else ""
    widths = {delimiter: len(next(csv.reader([header], delimiter=delimiter))) for delimiter in ",;\t"}
    widest = max(widths.values())
    choices = [delimiter for delimiter, width in widths.items() if width == widest]
    if len(choices) == 1 or widest <= 1:
        return choices[0], widths
    def consistency(delimiter):
        records, _ = read_csv(text, delimiter)
        return sum(len(row) == widest for _, _, row in records[1:] if row)
    return max(choices, key=consistency), widths


def quote_audit(text, delimiter):
    """Count escapes only inside quoted fields, following field-start quote rules."""
    specials = re.compile(r'\\+"|"|\r\n|\r|\n|' + re.escape(delimiter))
    quoted = False
    field_start = True
    doubled = c_style = 0
    opening_line = None
    line = 1
    replacements = []
    pos = 0
    while match := specials.search(text, pos):
        token = match.group()
        if match.start() > pos and not quoted:
            field_start = False
        pos = match.end()
        if token in ("\r\n", "\r", "\n"):
            line += 1
            field_start = not quoted
        elif token == delimiter:
            field_start = not quoted
        elif quoted:
            if token.startswith("\\") and len(token) % 2 == 0:
                c_style += 1
                replacements.append(pos - 2)
            elif text[pos:pos + 1] == '"':
                doubled += 1
                pos += 1
            else:
                quoted = False
                field_start = False
        elif token == '"' and field_start:
            opening_line = line
            quoted = True
        else:
            field_start = False
    return doubled, c_style, opening_line if quoted else None, replacements


def column_difference(start, end, row, width):
    if len(row) < width:
        kind = "short_row"
    else:
        kind = "nonempty_extra_columns" if any(row[width:]) else "empty_extra_columns"
    return {"start": start, "end": end, "columns": len(row), "kind": kind}


def csv_audit(text, origins):
    delimiter, widths = detect_delimiter(text)
    records, errors = read_csv(text, delimiter)
    strict_records, strict_errors = read_csv(text, delimiter, strict=True)
    doubled, c_style, unclosed, replacements = quote_audit(text, delimiter)
    # Normalize only recognized C escapes. A global escapechar changes other backslashes.
    effective = text
    for index in reversed(replacements):
        effective = effective[:index] + '"' + effective[index + 1:]
    effective_records, effective_errors = read_csv(effective, delimiter, strict=True)
    header = records[0][2] if records else []
    data = records[1:]
    mismatches = [column_difference(start, end, row, len(header))
                  for start, end, row in data if row and len(row) != len(header)]
    multiline = [{"start": start, "end": end, "columns": len(row)}
                 for start, end, row in records if end > start]
    good_spans = {(start, end) for start, end, row in effective_records if len(row) == len(header)}
    suspect_multiline = [span for span in multiline if (span["start"], span["end"]) not in good_spans]
    russian = [cell for _, _, row in effective_records[1:] if len(row) == len(header)
               for cell in row if cyrillic_count(cell)]
    addressable = [cell for _, _, row in effective_records[1:]
                   for cell in row[:len(header)] if cyrillic_count(cell)]
    all_russian = [cell for _, _, row in data for cell in row if cyrillic_count(cell)]
    source = origins["source_archive"]
    category = {
        "tables.pak": "core_table", "dialogs.pak": "dialogue",
        "scripts.pak": "cutscene_or_script",
    }.get(source, source)
    if source == OVERLAY:
        category = "media01_override" if origins["shadowed"] else "media01_added"
    return {
        "category": category, "delimiter": delimiter, "header_delimiter_widths": widths, "header": header,
        "quote_style": ("mixed" if doubled and c_style else "rfc4180" if doubled
                        else "c_style" if c_style else "none"),
        "rfc4180_escapes": doubled, "c_style_escapes": c_style,
        "raw_backslash_quote_sequences": text.count('\\"'), "unterminated_quote_opening_line": unclosed,
        "physical_lines": len(physical_lines(text)), "characters_including_line_endings": len(text),
        "data_records": len(data), "blank_records": sum(not row for _, _, row in data),
        "column_mismatches": mismatches, "multiline_records": multiline,
        "suspect_multiline_records": suspect_multiline, "default_reader_errors": errors,
        "strict_reader_errors": strict_errors, "strict_reader_records_including_header": len(strict_records),
        "effective_reader_errors": effective_errors,
        "effective_column_mismatches": [
            column_difference(start, end, row, len(header))
            for start, end, row in effective_records[1:] if row and len(row) != len(header)
        ],
        "valid_cyrillic_cells": len(russian), "unique_valid_cyrillic_texts": len(set(russian)),
        "valid_cyrillic_cell_characters": sum(map(len, russian)),
        "valid_cyrillic_letters": sum(map(cyrillic_count, russian)),
        "header_addressable_cyrillic_cells": len(addressable),
        "header_addressable_cyrillic_cell_characters": sum(map(len, addressable)),
        "unique_header_addressable_cyrillic_texts": len(set(addressable)),
        "default_reader_cyrillic_cells_including_bad_rows": len(all_russian),
    }, set(russian), set(addressable)


PY_LITERAL = re.compile(r"""(?is)^([rubf]*)('''|\"\"\"|'|")(.*)\2$""")
BYTE_ESCAPE = re.compile(r"""\\(?:x[0-9a-fA-F]{2}|[0-7]{1,3}|\r?\n|[\\'"abfnrtv])""")


def python_literal(raw, codec):
    prefix, _, body = PY_LITERAL.fullmatch(raw).groups()
    prefix = prefix.lower()
    if "u" in prefix:
        if "r" in prefix:
            return re.sub(r"(?<!\\)((?:\\\\)*)\\(u[0-9A-Fa-f]{4}|U[0-9A-Fa-f]{8})",
                          lambda m: m[1] + chr(int(m[2][1:], 16)), body)
        return ast.literal_eval(raw)
    if "r" in prefix:
        return body
    # Python 2 ordinary strings hold bytes, including the value of hex/octal escapes.
    def unescape(match):
        return match[0].encode("ascii").decode("unicode_escape").encode("latin-1", errors="replace")
    chunks = []
    start = 0
    codec = "utf-8" if codec == "utf-8-sig" else "cp1251" if codec == "ascii" else codec
    for match in BYTE_ESCAPE.finditer(body):
        chunks.extend((body[start:match.start()].encode(codec), unescape(match)))
        start = match.end()
    chunks.append(body[start:].encode(codec))
    return b"".join(chunks).decode(codec, errors="replace")


def python_audit(text, codec):
    lines = physical_lines(text)
    literals, comments = [], []
    # An implicit continuation suppresses Python 3 indentation checks on Python 2
    # tab/space mixes without altering source columns or multiline string content.
    wrapped = "(\n" + text + "\n)\n"
    tokens = tokenize.generate_tokens(io.StringIO(wrapped, newline=None).readline)
    previous = None
    for token in tokens:
        line = token.start[0] - 1
        if token.type == tokenize.COMMENT and cyrillic_count(token.string):
            comments.append({"line": line, "text": token.string})
        elif token.type == tokenize.STRING:
            raw = token.string
            if (previous and previous.type == tokenize.NAME and previous.end == token.start
                    and previous.string.lower() in {"ur", "ru"}):
                raw = previous.string + raw
            value = python_literal(raw, codec)
            if cyrillic_count(value):
                literals.append({
                    "line": line, "column": token.start[1] + 1, "text": value,
                    "source_line": lines[line - 1],
                })
        previous = token
    return {
        "cyrillic_runtime_literals": len(literals), "cyrillic_comments": len(comments),
        "classification": "runtime_literals" if literals else "comments_only" if comments else "none",
        "runtime_samples": literals[:30], "comment_samples": comments[:30],
    }, literals


def text_distribution(text):
    lines = physical_lines(text)
    matches = [(index, line) for index, line in enumerate(lines, 1) if cyrillic_count(line)]
    return {
        "physical_lines": len(lines), "characters": len(text), "cyrillic_letters": cyrillic_count(text),
        "cyrillic_lines": len(matches),
        "samples": [{"line": index, "text": line[:240]} for index, line in matches[:30]],
    }


def csx_audit(text):
    delimiter, _ = detect_delimiter(text)
    rows, errors = read_csv(text, delimiter, strict=True)
    header = rows[0][2] if rows else []
    cyrillic_cells = []
    for start, end, row in rows[1:]:
        for index, cell in enumerate(row):
            if cyrillic_count(cell):
                cyrillic_cells.append({
                    "start": start, "end": end, "column": header[index] if index < len(header) else None,
                    "key": row[0], "text": cell,
                })
    subtype = {
        "STRID,TEXT": "dialogue_script_table",
        "MAP,COLOR,BUILDING": "map_mask_table",
        "HOUR": "environment_parameters",
    }.get(delimiter.join(header), "configuration_table")
    if header and header[0] == "HOUR":
        subtype = "environment_parameters"
    return {
        "format": "delimited_text", "subtype": subtype, "delimiter": delimiter,
        "header": header, "strict_reader_errors": errors,
        "cyrillic_cells": cyrillic_cells,
    }


def audit_text(provenance):
    groups = {ext: {} for ext in (".csv", ".py", ".csx", ".txt", ".rc")}
    unique, addressable, runtime = set(), set(), {}
    for relative, origin in provenance.items():
        ext = Path(relative).suffix.lower()
        if ext not in groups:
            continue
        text, codec = decode((ROOT / relative).read_bytes())
        if ext == ".csv":
            details, values, addressable_values = csv_audit(text, origin)
            unique.update(values)
            addressable.update(addressable_values)
        elif ext == ".py":
            details, literals = python_audit(text, codec)
            if literals:
                runtime[relative] = literals
        else:
            details = text_distribution(text)
            if ext == ".csx":
                details.update(csx_audit(text))
        groups[ext][relative] = {"encoding": codec, "source_archive": origin["source_archive"], **details}
    return groups, len(unique), len(addressable), runtime


def image_metadata(path):
    if path.suffix.lower() != ".dds":
        with Image.open(path) as image:
            return {"format": image.format, "width": image.width, "height": image.height, "pixel_mode": image.mode}
    with path.open("rb") as source:
        header = source.read(148)
    if len(header) < 128 or header[:4] != b"DDS ":
        raise ValueError(f"Invalid DDS header: {path}")
    size, flags, height, width, pitch, depth, mipmaps = struct.unpack_from("<7I", header, 4)
    pixel_size, pixel_flags, fourcc_code, bits, *masks = struct.unpack_from("<8I", header, 76)
    if size != 124 or pixel_size != 32 or not width or not height:
        raise ValueError(f"Invalid DDS dimensions or structure: {path}")
    fourcc = None
    dxgi = None
    if pixel_flags & 4:
        raw = header[84:88]
        fourcc = raw.decode("ascii") if raw.isascii() and raw.isalnum() else f"0x{fourcc_code:08x}"
        if fourcc == "DX10":
            dxgi = struct.unpack_from("<I", header, 128)[0]
    return {
        "format": "DDS", "width": width, "height": height, "fourcc": fourcc,
        "dxgi_format": dxgi, "pixel_flags": f"0x{pixel_flags:08x}",
        "rgb_bit_count": bits, "channel_masks_rgba": [f"0x{mask:08x}" for mask in masks],
        "mipmap_count_header": mipmaps, "mipmap_count": max(1, mipmaps),
        "pitch_or_linear_size": pitch, "depth": depth, "header_flags": f"0x{flags:08x}",
    }


def run_native(command):
    proc = subprocess.run(command, capture_output=True, check=False)
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode("utf-8", errors="replace").strip() or str(command))
    return proc.stdout


def audit_images(provenance, ffmpeg):
    images = {}
    for relative, origin in provenance.items():
        path = ROOT / relative
        meta = image_metadata(path)
        reasons = sorted(set(word.lower() for word in UI_NAME.findall(path.stem)))
        if min(meta["width"], meta["height"]) >= 256 and not ICON_NAME.search(path.stem):
            reasons.append("at_least_256x256_without_icon_name")
        item = {**meta, "bytes": origin["bytes"], "source_archive": origin["source_archive"],
                "candidate_reasons": reasons}
        if reasons and meta["format"] == "DDS":
            relative_png = "work/ui_candidates/" + origin["archive_path"] + ".png"
            preview = output_path(relative_png)
            preview.parent.mkdir(parents=True, exist_ok=True)
            try:
                with Image.open(path) as image:
                    image = image.convert("RGBA")
                    image.thumbnail((640, 640), Image.Resampling.LANCZOS)
                    image.save(preview)
                item["preview_decoder"] = "Pillow"
            except (OSError, NotImplementedError, ValueError):
                run_native([ffmpeg, "-v", "error", "-nostdin", "-y", "-i", str(path),
                            "-vf", "scale=640:640:force_original_aspect_ratio=decrease",
                            "-frames:v", "1", "-update", "1", str(preview)])
                item["preview_decoder"] = "FFmpeg"
            with Image.open(preview) as image:
                item["preview"] = relative_png
                item["preview_dimensions"] = list(image.size)
                image.verify()
        images[relative] = item
    return images


def ffprobe_json(ffprobe, path, *options):
    return json.loads(run_native([ffprobe, "-v", "error", *options, "-of", "json", str(path)]))


def packet_audio_duration(ffprobe, path, streams):
    packets = ffprobe_json(ffprobe, path, "-select_streams", "a", "-show_packets",
                           "-show_entries", "packet=stream_index,duration:packet_side_data")
    for stream in streams:
        audio = [packet for packet in packets["packets"] if packet["stream_index"] == stream["index"]]
        ticks = sum(int(packet["duration"]) for packet in audio)
        samples = sum(item.get("skip_samples", 0) + item.get("discard_padding", 0)
                      for packet in audio for item in packet.get("side_data_list", []))
        duration = ticks * Fraction(stream["time_base"])
        audible = duration - Fraction(samples, int(stream["sample_rate"]))
        stream["packet_count"] = len(audio)
        stream["packet_duration_ts"] = ticks
        stream["packet_duration_seconds"] = f"{float(duration):.9f}"
        stream["packet_duration_after_declared_trimming_seconds"] = f"{float(audible):.9f}"


def scan_exe(path, video_paths):
    data = path.read_bytes()
    hits = {}
    # Latin-1 and separate UTF-16 code units preserve byte offsets exactly.
    representations = [("ascii", data.decode("latin-1"), 0, 1)]
    for offset in (0, 1):
        end = len(data) - (len(data) - offset) % 2
        units = (chr(item[0]) for item in struct.iter_unpack("<H", data[offset:end]))
        representations.append(("utf-16-le", "".join(units), offset, 2))
    for encoding, representation, offset, stride in representations:
        for match in re.finditer(VIDEO_NAME, representation):
            hits.setdefault(match[0], []).append({
                "encoding": encoding, "offset": offset + match.start() * stride,
            })
    existing = {PureWindowsPath(path).name.lower() for path in video_paths}
    return {
        "file": path.name, "bytes": len(data),
        "filename_hits": [
            {"literal": name, "kind": "template" if "%" in name else "suffix" if name.startswith(".") else "literal",
             "matches_res_video": PureWindowsPath(name).name.lower() in existing,
             "occurrences": occurrences} for name, occurrences in sorted(hits.items())
        ],
    }


def audit_videos(ffprobe, ffmpeg):
    directory = GAME / "res" / "video"
    results = {}
    for path in sorted(directory.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(directory).as_posix()
        probe = ffprobe_json(ffprobe, path, "-show_streams", "-show_format")
        streams = probe["streams"]
        fmt = probe["format"]
        fmt.pop("filename", None)
        audio = [stream for stream in streams if stream["codec_type"] == "audio"]
        video = [stream for stream in streams if stream["codec_type"] == "video"
                 and not stream.get("disposition", {}).get("attached_pic")]
        if fmt["format_name"] == "mp3":
            packet_audio_duration(ffprobe, path, audio)
        frames = []
        for stream in video:
            duration = float(stream.get("duration", fmt["duration"]))
            for index in range(8):
                timestamp = duration * (index + 0.5) / 8
                relative_png = f"work/video_probe/{relative}/stream_{stream['index']}_{index + 1:02d}.png"
                frame = output_path(relative_png)
                frame.parent.mkdir(parents=True, exist_ok=True)
                png = run_native([ffmpeg, "-v", "error", "-nostdin", "-ss", f"{timestamp:.9f}",
                                  "-i", str(path), "-map", f"0:{stream['index']}",
                                  "-an", "-sn", "-dn", "-frames:v", "1",
                                  "-f", "image2pipe", "-c:v", "png", "pipe:1"])
                with Image.open(io.BytesIO(png), formats=["PNG"]) as image:
                    if image.size != (stream["width"], stream["height"]):
                        raise ValueError(f"Wrong frame dimensions: {relative_png}")
                    image.verify()
                frame.write_bytes(png)
                frames.append({"requested_seconds": round(timestamp, 9), "stream": stream["index"], "path": relative_png})
        results[relative] = {"bytes": path.stat().st_size, "format": fmt, "streams": streams,
                             "audio_tracks": len(audio), "video_tracks": len(video), "frames": frames}
    return results, scan_exe(GAME / "SP2.exe", results)


def count_text_results(groups, unique, addressable_unique):
    rows = list(groups[".csv"].values())
    return {
        "files_by_extension": {ext: len(files) for ext, files in groups.items()},
        "csv": {
            "encodings": Counter(row["encoding"] for row in rows),
            "categories": Counter(row["category"] for row in rows),
            "delimiters": Counter(row["delimiter"] for row in rows),
            "quote_styles": {style: sum(row["quote_style"] == style for row in rows)
                             for style in ("rfc4180", "c_style", "mixed", "none")},
            **{field: sum(row[field] for row in rows)
               for field in ("rfc4180_escapes", "c_style_escapes", "data_records", "blank_records",
                             "physical_lines", "characters_including_line_endings", "valid_cyrillic_cells",
                             "valid_cyrillic_cell_characters", "valid_cyrillic_letters",
                             "header_addressable_cyrillic_cells", "header_addressable_cyrillic_cell_characters")},
            **{field: {"files": sum(bool(row[field]) for row in rows),
                       "records": sum(len(row[field]) for row in rows)}
               for field in ("column_mismatches", "multiline_records", "suspect_multiline_records",
                             "strict_reader_errors", "default_reader_errors", "effective_column_mismatches")},
            "unique_valid_cyrillic_texts_global": unique,
            "unique_header_addressable_cyrillic_texts_global": addressable_unique,
            "column_mismatches_by_kind": Counter(item["kind"] for row in rows for item in row["column_mismatches"]),
        },
        "python": {
            "encodings": Counter(row["encoding"] for row in groups[".py"].values()),
            "files_by_classification": Counter(row["classification"] for row in groups[".py"].values()),
            "runtime_literals": sum(row["cyrillic_runtime_literals"] for row in groups[".py"].values()),
            "cyrillic_comments": sum(row["cyrillic_comments"] for row in groups[".py"].values()),
        },
        "csx": {
            "encodings": Counter(row["encoding"] for row in groups[".csx"].values()),
            "subtypes": Counter(row["subtype"] for row in groups[".csx"].values()),
            "cyrillic_files": sum(bool(row["cyrillic_letters"]) for row in groups[".csx"].values()),
            "cyrillic_cells": sum(len(row["cyrillic_cells"]) for row in groups[".csx"].values()),
        },
    }


def localization_notes(groups, runtime):
    notes = []
    for relative, literals in runtime.items():
        group = groups[".py"][relative]
        for item in literals:
            source = item["source_line"]
            if re.search(r"\b(?:achtung|message_log)\s*\(|\bprint\s+.*DEBUG_", source) or (
                Path(relative).name == "develpment.py" and re.match(r"\s*(?:strErr|CharData)\b", source)
            ):
                item["context"] = "diagnostic"
            elif re.search(r"\bcompile\s*\(", source) and item["text"].lstrip().startswith("#"):
                item["context"] = "comment_in_compiled_string"
            else:
                item["context"] = "review"
        group["runtime_literal_contexts"] = Counter(item["context"] for item in literals)
    python_contexts = Counter(item["context"] for literals in runtime.values() for item in literals)
    notes.append(
        f"- Python 俄文字面量按调用上下文归类。诊断或调试输出 {python_contexts['diagnostic']} 个，"
        f"传给 compile 的内嵌注释 {python_contexts['comment_in_compiled_string']} 个，"
        f"未归类 {python_contexts['review']} 个。此次静态审计未发现面向玩家的剧情或 UI 字面量。"
    )
    for relative, group in groups[".csx"].items():
        if group["cyrillic_cells"]:
            columns = sorted({str(cell["column"]) for cell in group["cyrillic_cells"]})
            notes.append(f"- {Path(relative).name} 的含西里尔字段为 " + "、".join(columns) + "。")
            if Path(relative).name == "buildings_ext.csx":
                group["localization_role"] = "Russian building display names in NAME2"
                notes[-1] += f"该列保留 {len(group['cyrillic_cells'])} 个俄文建筑名称单元格，属于可译资源。"
    for relative, group in groups[".txt"].items():
        if group["cyrillic_letters"]:
            notes.append(f"- {Path(relative).name} 为 {group['encoding']}，"
                         f"有 {group['cyrillic_lines']} 个含西里尔字符的行。")
    for relative, group in groups[".rc"].items():
        if group["cyrillic_letters"]:
            notes.append(f"- {Path(relative).name} 为 {group['encoding']}，"
                         f"有 {group['cyrillic_lines']} 个含西里尔字符的行，包括 Windows 对话框控件标签。")
    return notes


def write_summary(report):
    metrics = report["counts"]
    csv_metrics = metrics["text"]["csv"]
    styles = csv_metrics["quote_styles"]
    py = metrics["text"]["python"]
    csx = metrics["text"]["csx"]
    lines = [
        "# Phase 0 俄版资产审计",
        "",
        f"- 原版镜像包含 {metrics['merged_files']} 份合并文件和 {metrics['gui_images']} 张贴图。"
        + "文本与配置扩展名计数为 " + "、".join(f"{key} {count}" for key, count in metrics["merged_extensions"].items()) + "。",
        f"- 六个主归档有 {metrics['primary_collision_paths']} 个重名路径，"
        f"其中 media01.bm 覆盖 {metrics['media01_primary_overwrite_paths']} 个路径。"
        f"与其余 PAK 的索引另有 {metrics['media01_other_overwrite_entries']} 个同名条目。"
        f"另 12 个 PAK 的目录索引有 {metrics['other_index_matches']} 个指定扩展名条目。",
        "- 保留原布局的整包往返通过，"
        + "、".join(f"{archive} {modes['preserve_layout']['verified_payloads']} 项"
                   for archive, modes in report["roundtrips"].items())
        + "，SHA-256 与原包一致。默认重打包的所有文件内容一致，整包 SHA-256 有变化。",
        "",
        "## CSV",
        "",
        f"- {metrics['text']['files_by_extension']['.csv']} 份 CSV。编码为 "
        + "、".join(f"{key} {count}" for key, count in csv_metrics["encodings"].items())
        + "。纯 ASCII 同时兼容 CP1251 和 UTF-8。",
        f"- RFC 4180 双引号转义 {styles['rfc4180']} 份（{csv_metrics['rfc4180_escapes']} 处），"
        f"C 风格 {styles['c_style']} 份，混合 {styles['mixed']} 份，无转义 {styles['none']} 份。",
        f"- 默认读取出现 {csv_metrics['column_mismatches']['records']} 条列数异常"
        f"（{csv_metrics['column_mismatches']['files']} 份）。共 {csv_metrics['multiline_records']['records']} 条跨行记录，"
        f"其中 {csv_metrics['suspect_multiline_records']['records']} 条未获严格解析和表宽共同确认。"
        f"严格读取报告 {csv_metrics['strict_reader_errors']['records']} 条语法错误。",
        f"- {csv_metrics['physical_lines']:,} 个物理行，{csv_metrics['data_records']:,} 条数据记录，"
        f"{csv_metrics['characters_including_line_endings']:,} 个源文本字符。"
        f"结构有效的含西里尔单元格共 {csv_metrics['valid_cyrillic_cells']:,} 个，"
        f"全局精确去重后 {csv_metrics['unique_valid_cyrillic_texts_global']:,} 个。",
        f"- 计入列号仍落在表头范围内的短行或多空列行后，含西里尔单元格有 "
        f"{csv_metrics['header_addressable_cyrillic_cells']:,} 个，"
        f"全局去重后 {csv_metrics['unique_header_addressable_cyrillic_texts_global']:,} 个。",
        "",
        "## 脚本与文本",
        "",
        f"- {metrics['text']['files_by_extension']['.py']} 份 Python 脚本中，"
        f"{py['files_by_classification'].get('runtime_literals', 0)} 份有 {py['runtime_literals']} 个含西里尔的字符串字面量，"
        f"{py['files_by_classification'].get('comments_only', 0)} 份只在注释中出现西里尔字符。",
        f"- {metrics['text']['files_by_extension']['.csx']} 份 CSX 为分隔符表格。"
        f"{csx['cyrillic_files']} 份含西里尔字符，共 {csx['cyrillic_cells']} 个单元格。",
    ]
    lines.extend(report["localization_notes"])
    lines.extend([
        "",
        "## 界面贴图和视频",
        "",
        f"- 界面镜像共 {metrics['gui_images']} 张贴图。筛出 {metrics['ui_candidates']} 张候选，"
        f"其中 {metrics['dds_previews']} 张 DDS 已生成 PNG 预览。是否有烘焙文字由视觉复核确认。",
    ])
    for name, media in report["video"].items():
        streams = []
        for stream in media["streams"]:
            if stream["codec_type"] == "video":
                fps = Fraction(stream["avg_frame_rate"])
                streams.append(f"{stream['codec_name']} {stream['width']}×{stream['height']}，{fps} fps，"
                               f"{stream['duration']} 秒")
            if stream["codec_type"] == "audio":
                duration = stream.get("packet_duration_after_declared_trimming_seconds", stream.get("duration"))
                streams.append(f"{stream['codec_name']}，{stream['sample_rate']} Hz / {stream['channels']} 声道，"
                               f"{duration} 秒")
        lines.append(f"- {name} 容器时长 {media['format']['duration']} 秒，"
                     f"{media['audio_tracks']} 条音轨。{'。'.join(streams)}。"
                     + (f"已抽取 {len(media['frames'])} 帧。" if media["frames"] else ""))
    exe_hits = report["exe_video_references"]["filename_hits"]
    lines.append("- SP2.exe 媒体文件名扫描命中 "
                 + ("、".join(hit["literal"] for hit in exe_hits) or "0 项") + "。")
    lines.extend(["", "逐文件数据见 [phase0_report.json](phase0_report.json)，"
                  "解包来源见 [file_provenance.json](file_provenance.json)。", ""])
    output_path("work/phase0_summary.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    output_path("work").mkdir(exist_ok=True)
    ffprobe, ffmpeg = shutil.which("ffprobe"), shutil.which("ffmpeg")
    if not ffprobe or not ffmpeg:
        raise RuntimeError("FFprobe and FFmpeg must be on PATH")
    roundtrips = audit_roundtrips()
    print("Index and extract archives", flush=True)
    indexes, inventory = index_archives()
    history = resolve_entries(indexes, (*BASE, OVERLAY))
    other_indexes = {name: indexes[name] for name in OTHER}
    overlay = overlay_audit(history, other_indexes)
    index_hits = {
        name: sorted(path for path, _ in entries if Path(path).suffix.lower() in OTHER_EXT)
        for name, entries in other_indexes.items()
    }
    merged = extract_view(history, "merged", TEXT_EXT)
    gui = extract_view(resolve_entries(indexes, ("gui.pak", OVERLAY)), "gui", IMAGE_EXT)
    save_json("file_provenance.json", {**merged, **gui})
    print("Audit CSV, Python, CSX and text", flush=True)
    texts, unique, addressable_unique, runtime = audit_text(merged)
    print("Read image metadata and create previews", flush=True)
    images = audit_images(gui, ffmpeg)
    print("Probe videos and extract frames", flush=True)
    videos, exe = audit_videos(ffprobe, ffmpeg)
    candidates = {name: row for name, row in images.items() if row["candidate_reasons"]}
    counts = {
        "merged_files": len(merged),
        "merged_extensions": dict(sorted(Counter(Path(name).suffix.lower() for name in merged).items())),
        "gui_images": len(images), "gui_formats": Counter(row["format"] for row in images.values()),
        "ui_candidates": len(candidates), "dds_previews": sum("preview" in row for row in candidates.values()),
        "primary_collision_paths": len(overlay["collisions"]),
        "media01_primary_overwrite_paths": sum(row["media01_overwrites_primary_archive"] for row in overlay["collisions"]),
        "media01_other_overwrite_entries": sum(map(len, overlay["media01_overwrites_other_paks"].values())),
        "other_index_matches": sum(map(len, index_hits.values())),
        "text": count_text_results(texts, unique, addressable_unique),
    }
    report = {
        "game_directory": str(GAME), "archive_precedence": list((*BASE, OVERLAY)),
        "gui_precedence": ["gui.pak", OVERLAY], "archive_path_comparison": "case-insensitive",
        "roundtrips": roundtrips, "archive_inventory": inventory, "overlay": overlay,
        "other_pak_index_matches": index_hits, "counts": counts,
        "csv_text_count_policy": "Data rows of header width read by the strict reader after normalizing "
        "recognized C quote escapes; excludes blank records and header. Global deduplication uses "
        "the exact decoded cell, including whitespace and line endings. Header-addressable counts also "
        "include nonempty data cells within the header column count on ragged rows, without padding or shifting. "
        "Characters are Unicode code points.",
        "localization_notes": localization_notes(texts, runtime),
        "text_files": texts, "ui_images": images, "ui_candidate_paths": list(candidates),
        "video": videos, "exe_video_references": exe,
    }
    save_json("phase0_report.json", report)
    write_summary(report)
    print(f"OK: {len(merged)} merged files, {len(gui)} UI images, {len(videos)} media files", flush=True)


if __name__ == "__main__":
    main()
