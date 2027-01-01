#!/usr/bin/env python3
"""Extract the Phase 2A corpus without reserializing any source table."""

import csv
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "orig_ru/merged"
L10N = ROOT / "l10n"
CYRILLIC = re.compile(r"[\u0400-\u052f\u1c80-\u1c8f\u2de0-\u2dff\ua640-\ua69f\U0001e030-\U0001e08f]")
STAGES = ("core", "shouts", "cutscenes", "dialogs")
CORE_COLUMNS = {
    "text.csv": {"NAME2"},
    "items.csv": {"NAME2", "DESC2"},
    "quests.csv": {"NAME2", "DESC"},
    "humans.csv": {"NAME2"},
    "locations.csv": {"NAME2"},
    "buildings.csv": {"NAME2"},
    "buildings_ext.csx": {"NAME2"},
    "objects.csv": {"NAME2"},
    "monsters.csv": {"NAME2"},
    "perks.csv": {"NAME", "DESC", "DESCLEVEL1", "DESCLEVEL2", "DESCLEVEL3"},
    "attacks.csv": {"NAME2"},
    "gmzones.csv": {"NAME2"},
    "players.csv": {"NAME2"},
    "skills.csv": {"NAME2"},
    "static.csv": {"NAME2"},
}
FILE_EXCLUSIONS = {
    "anim_effects.csv": "Internal animation-effect metadata. NAME is read into an effect record at VA 0x463AF6 alongside ITEM, LENGTH and EFFECT. No player text consumer identified.",
    "check_map.csv": "Developer map checker loaded by develpment.py. EVAL is executable; DESC describes rule diagnostics. No filename literal in the mapped executable.",
    "random_encounters.csv": "globalmap.py:1911–1913 loads the table and immediately deletes DESC; the remaining columns configure encounter generation.",
    "sound.csv": "Sound resource table loaded at VA 0x45A5D2. NAME is an authoring label; action columns contain sound resource data.",
    "triggers.csv": "Single test trigger, with a legacy-encoding test label in NAME2 and no filename literal in the mapped executable.",
    "erasers.rc": "The executable references the filename in RenderMenu.cpp and instantiates IDD_CHOOSE and IDD_DIALOG_TEST. The Russian strings are in the dialogue tester or legacy Win32 panels, whose use as shipped player UI is unsubstantiated; IDD_CHOOSE is ASCII.",
}
TECH_COLUMNS = {
    "STRID": "Stable row key or dialogue node ID.",
    "NAME1": "Alternate language slot; Cyrillic lookalikes can occur in English.",
    "DESC1": "Alternate language slot; Cyrillic lookalikes can occur in English.",
    "NAME3": "Alternate language slot.",
    "NAME4": "Alternate language slot.",
    "WAVE": "Voice resource key.",
    "ID": "Technical row or voice ID.",
    "CHAR": "Script speaker key.",
    "CHARACTER": "Battle voice speaker key.",
    "PHRASE": "Phrase lookup key.",
    "EVAL": "Executable map-check expression.",
}
CELL_EXCLUSIONS = {
    ("humans.csv", 21): "Unnamed legacy metadata next to the English Hood label; active Russian name is NAME2.",
    ("items.csv", 3): "SKILL configuration. IRON_PLATE has the malformed technical value ка.",
    ("r_cannibals.csv", 13): "One misplaced Russian sentence in fun3, parsed as an integer control at VA 0x44BC4F. The phrase3 field on that same row already has its own line.",
}
TECH_TEXT = re.compile(
    r'(?:dialog\s+\S+|(?:res|data)[/\\][^\r\n]+|[^\s"<>]+\.(?:wav|ogg|mp3|csv|csx|dds|bma|bsa|py))',
    re.IGNORECASE,
)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def table_records(raw, encoding, delimiter):
    """Yield record index, 1-based physical line, cells and original field spans."""
    lines = re.findall(rb"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+$", raw)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    sep = delimiter.encode("ascii")
    escaped_sep = re.escape(sep)
    field = re.compile(rb'(?:"(?:[^"]|"")*"|[^' + escaped_sep + rb'\r\n]*)(?=[' + escaped_sep + rb'\r\n]|$)')
    reader = csv.reader(io.StringIO(raw.decode(encoding), newline=""), delimiter=delimiter, strict=True)
    previous = 0
    for idx, row in enumerate(reader):
        start = offsets[previous]
        record = raw[start:offsets[reader.line_num]]
        spans = []
        pos = 0
        for value in row:
            match = field.match(record, pos)
            if match is None:
                raise ValueError(f"Cannot locate raw field in logical record {idx}")
            token = match[0]
            quoted = token.startswith(b'"')
            decoded = (token[1:-1].replace(b'""', b'"') if quoted else token).decode(encoding)
            if decoded != value:
                raise ValueError(f"CSV value and raw field disagree in record {idx}")
            spans.append((start + pos, start + match.end(), quoted))
            pos = match.end() + 1
        yield idx, previous + 1, row, spans
        previous = reader.line_num


def schema(file, header):
    if file.startswith("r_"):
        # r_combat uses PHRASE as a key; numbered PHRASE fields carry prose.
        return "shouts", {name for name in header if re.fullmatch(r"TEXT|PHRASE[1-5]", name.upper())}
    if file == "btl_snd.csv":
        return "shouts", {"TEXT"}
    if header == ["CHAR", "PHRASE", "TEXT"]:
        return "cutscenes", {"TEXT"}
    if header == ["STRID", "TEXT"]:
        return "dialogs", {"TEXT"}
    return "core", CORE_COLUMNS.get(file, set())


def mapped_cell(file, row_idx, line, col_idx, name, text, span, stage, context):
    start, end, quoted = span
    return {
        "file": file, "row_idx": row_idx, "col_idx": col_idx, "col_name": name,
        "ru_text": text, "line": line, "byte_start": start, "byte_end": end,
        "quoted": quoted, "stage": stage, "context": context,
    }


def human_names(phase0):
    meta = phase0[".csv"]["orig_ru/merged/humans.csv"]
    rows = iter(table_records((SOURCE / "humans.csv").read_bytes(), meta["encoding"], meta["delimiter"]))
    name_index = next(rows)[2].index("NAME2")
    return {
        re.sub(r"[^a-z0-9]", "", row[0].lower()): row[name_index]
        for _, _, row, _ in rows if len(row) > name_index and row[name_index]
    }


def speaker_context(key, names):
    label = names.get(re.sub(r"[^a-z0-9]", "", key.lower()))
    return {"speaker_key": key, **({"speaker_ru": label} if label else {})}


def inspect_table(path, meta, names):
    file = path.relative_to(SOURCE).as_posix()
    raw = path.read_bytes()
    records = iter(table_records(raw, meta["encoding"], meta["delimiter"]))
    _, _, header, _ = next(records)
    if header != meta["header"]:
        raise ValueError(f"{file}: header differs from the Phase 0 snapshot")
    stage, selected = schema(file, header)
    counts = Counter()
    exclusions = Counter()
    width_exceptions = []
    cells = []
    nrows = 0
    for row_idx, line, row, spans in records:
        nrows += 1
        if row and len(row) != len(header):
            width_exceptions.append({"row_idx": row_idx, "line": line, "columns": len(row)})
        for i, text in enumerate(row):
            if not CYRILLIC.search(text):
                continue
            name = header[i] if i < len(header) else None
            counts[i] += 1
            reason = FILE_EXCLUSIONS.get(file) or CELL_EXCLUSIONS.get((file, i)) or TECH_COLUMNS.get(name)
            if reason is None and name in selected and TECH_TEXT.fullmatch(text.strip()):
                reason = "Technical resource path or dialogue jump in a mixed-use display field."
            if reason:
                exclusions[i, reason] += 1
                continue
            if name not in selected:
                raise ValueError(f"{file}:{line}: unreviewed Cyrillic field [{i}] {name!r}: {text!r}")
            context = {"key": row[0]}
            if stage == "cutscenes":
                context = {**speaker_context(row[0], names), "phrase_key": row[1]}
            elif stage == "dialogs":
                key = path.stem
                npc = speaker_context(key, names)
                context.update(npc_context=npc.get("speaker_ru", key), npc_key=key,
                               npc_context_source="humans.csv" if "speaker_ru" in npc else "filename")
            elif file in {"btl_snd.csv", "r_npc.csv"}:
                context.update(speaker_context(row[1] if file == "btl_snd.csv" else row[0], names))
            cells.append(mapped_cell(file, row_idx, line, i, name, text, spans[i], stage, context))
    picked = Counter(cell["col_idx"] for cell in cells)
    skipped_columns = []
    for i in range(max(len(header), max(counts, default=-1) + 1)):
        name = header[i] if i < len(header) else None
        if picked[i] == counts[i] and picked[i]:
            continue
        reasons = [{"reason": reason, "cells": count} for (index, reason), count in exclusions.items() if i == index]
        if not reasons:
            reason = FILE_EXCLUSIONS.get(file) or TECH_COLUMNS.get(name)
            if not reason:
                reason = "No Cyrillic display text in this field." if name in selected else "Technical/configuration field, or no Cyrillic text."
            reasons = [{"reason": reason, "cells": 0}]
        skipped_columns.append({"col_idx": i, "col_name": name, "status": "do_not_translate", "reasons": reasons})
    return cells, {
        "header": header, "stage": stage if cells else None,
        "status": "translate" if cells else "do_not_translate",
        "reason": None if cells else FILE_EXCLUSIONS.get(file, "No Cyrillic display text."),
        "encoding": meta["encoding"], "delimiter": meta["delimiter"],
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "newlines": dict(Counter(x.decode("ascii") for x in re.findall(rb"\r\n|\r|\n", raw))),
        "quote_style": "RFC 4180", "data_records_including_blanks": nrows,
        "width_exceptions": width_exceptions, "cyrillic_cells": sum(counts.values()),
        "selected_columns": [{"col_idx": i, "col_name": header[i], "cells": picked[i]} for i in sorted(picked)],
        "skipped_columns": skipped_columns,
    }


def inspect_credits(path, meta):
    raw = path.read_bytes()
    encoding = meta["encoding"]
    cells = []
    start = 0
    for idx, line in enumerate(raw.splitlines(keepends=True)):
        body = line.rstrip(b"\r\n")
        prefix = body[:2] if body.startswith((b"h:", b"b:")) else b""
        value = body[len(prefix):].decode(encoding)
        if CYRILLIC.search(value):
            span = (start + len(prefix), start + len(body), False)
            cells.append(mapped_cell(path.name, idx, idx + 1, 0, "TEXT", value, span, "core",
                                     {"credits_prefix": prefix.decode("ascii")}))
        start += len(line)
    return cells, {
        "header": None, "stage": "core", "status": "translate", "encoding": encoding,
        "delimiter": None, "source_sha256": hashlib.sha256(raw).hexdigest(),
        "cyrillic_cells": len(cells),
        "selected_columns": [{"col_idx": 0, "col_name": "TEXT", "cells": len(cells)}],
        "skipped_columns": [{"col_idx": None, "col_name": "h:/b:", "reasons": [
            {"reason": "Credits layout prefix outside the mapped text span.", "cells": 0}]}],
    }


def binary_evidence():
    data = (ROOT / "work/sp2_mem.bin").read_bytes()
    base = 0x400000
    terms = ["erasers.rc", "IDD_CHOOSE", "IDD_DIALOG_TEST", "IDD_MENU_MAIN", "anim_effects.csv",
             "check_map.csv", "sound.csv", "random_encounters.csv", "triggers.csv", "credits.txt", "fun3"]
    evidence = {}
    for name in terms:
        found = {}
        for encoding in ("ascii", "utf-16le"):
            found[encoding] = [hex(base + m.start()) for m in
                               re.finditer(re.escape(name.encode(encoding)), data, re.IGNORECASE)]
        evidence[name] = found
    return {
        "image": "work/sp2_mem.bin", "sha256": hashlib.sha256(data).hexdigest(),
        "filename_or_resource_string_vas": evidence,
        "verified_instruction_vas": {
            "erasers.rc": "0x5374CA (RenderMenu.cpp filename), 0x5378AC (IDD_CHOOSE), 0x53CF13 (IDD_DIALOG_TEST)",
            "anim_effects.csv": "0x463A49 (open), 0x463AF6 (NAME), 0x463B0C (ITEM), 0x463B34 (EFFECT)",
            "sound.csv": "0x45A5D2 (open), 0x45A62F (STRID), 0x45A6CA (%s_VOL)",
            "fun3": "0x44BC4A (field name), 0x44BC4F (same integer getter as animation LENGTH)",
        },
        "script_usage": {
            "check_map.csv": "develpment.py:54",
            "random_encounters.csv": "globalmap.py:1911–1913",
        },
    }


def entity_sort(cell):
    key = cell["context"].get("key", "")
    stem = re.sub(r"(?:[_.-]?\d+|[.][a-z])+$", "", key, flags=re.IGNORECASE)
    return stem.lower(), key.lower(), cell["row_idx"], cell["col_idx"]


def balanced_chunks(items, target, maximum):
    if not items:
        return
    size = len(items)
    count = max((size + maximum - 1) // maximum, (size + target // 2) // target)
    for i in range(count):
        yield items[i * size // count:(i + 1) * size // count]


def pack_dialogs(groups, maximum):
    ordered = sorted(groups, key=len, reverse=True)
    large_batches = [chunk for group in ordered if len(group) > maximum
                     for chunk in balanced_chunks(group, maximum, maximum)]
    short_segments = [batch for batch in large_batches if len(batch) < 80]
    small_batches = []
    for group in ordered:
        if len(group) > maximum:
            continue
        fillable = [batch for batch in short_segments if len(batch) < 80 and len(batch) + len(group) <= maximum]
        if not fillable:
            fillable = [batch for batch in small_batches if len(batch) + len(group) <= maximum]
        if fillable:
            max(fillable, key=len).extend(group)
        else:
            small_batches.append(group.copy())
    # Large NPC dialogues stay consecutive. Each small NPC file is assigned whole.
    return large_batches + small_batches


def build_batches(cells):
    by_stage = defaultdict(lambda: defaultdict(list))
    for cell in cells:
        by_stage[cell["stage"]][cell["file"]].append(cell)
    batches = {}
    for stage in STAGES:
        entries = {}
        groups = defaultdict(list)
        sources = by_stage[stage]
        files = sorted(sources, key=lambda f: (f != "text.csv", f))
        for file in files:
            rows = sources[file]
            if stage == "core" and file != "credits.txt":
                rows = sorted(rows, key=entity_sort)
            scope = stage if stage in {"core", "cutscenes"} else file
            for cell in rows:
                key = (scope, cell["ru_text"])
                if key not in entries:
                    identity = hashlib.sha256("\0".join(key).encode("utf-8")).hexdigest()
                    entry = {"id": f"{stage}-{identity[:24]}", "ru_text": cell["ru_text"], "contexts": []}
                    entries[key] = entry
                    groups[file].append(entry)
                entry = entries[key]
                entry["contexts"].append({"file": file, "column": cell["col_name"], **cell["context"]})
                cell["id"] = entry["id"]
        if stage == "core":
            chunks = balanced_chunks(list(entries.values()), 100, 110)
        elif stage == "cutscenes":
            chunks = balanced_chunks(list(entries.values()), 102, 115)
        elif stage == "shouts":
            chunks = balanced_chunks(list(entries.values()), 98, 110)
        else:
            chunks = pack_dialogs(groups.values(), 110)
        batches[stage] = list(chunks)
    return batches


def main():
    phase0 = read_json(ROOT / "work/phase0_report.json")["text_files"]
    paths = sorted(path for path in SOURCE.rglob("*") if path.suffix.lower() in
                   {".csv", ".csx", ".txt", ".rc", ".py", ".cfg"})
    csv_count = sum(path.suffix == ".csv" for path in paths)
    if csv_count != len(phase0[".csv"]):
        raise ValueError(f"CSV inventory changed: {csv_count} vs {len(phase0['.csv'])}")
    names = human_names(phase0)
    all_cells = []
    audit = {}
    for path in paths:
        name = path.relative_to(SOURCE).as_posix()
        suffix = path.suffix
        meta = phase0.get(suffix, {}).get(path.relative_to(ROOT).as_posix(), {})
        if suffix == ".csv" or name == "buildings_ext.csx":
            cells, record = inspect_table(path, meta, names)
        elif name == "credits.txt":
            cells, record = inspect_credits(path, meta)
        else:
            cells = []
            count = meta.get("cyrillic_lines", 0)
            if suffix == ".py":
                count = meta["cyrillic_runtime_literals"] + meta["cyrillic_comments"]
            reason = FILE_EXCLUSIONS.get(name)
            if not reason:
                reason = ("Phase 0 found only technical Python literals/comments." if count and suffix == ".py"
                          else "No Cyrillic display text in the Phase 0 inventory.")
            record = {"header": meta.get("header"), "stage": None, "status": "do_not_translate",
                      "reason": reason, "encoding": meta.get("encoding"), "cyrillic_cells": count,
                      "selected_columns": [], "skipped_columns": []}
            if suffix == ".py" and count:
                record["phase0_classification"] = meta["classification"]
            elif name == "erasers.rc":
                dialogs = Counter()
                dialog = None
                for line in path.read_bytes().decode(meta["encoding"]).splitlines():
                    match = re.match(r"^(IDD_\w+)\s+DIALOGEX\b", line)
                    if match:
                        dialog = match[1]
                        dialogs[dialog] = 0
                    if dialog and CYRILLIC.search(line):
                        dialogs[dialog] += 1
                record["dialog_cyrillic_lines"] = dialogs
        audit[name] = record
        all_cells.extend(cells)
    evidence = binary_evidence()
    batches = build_batches(all_cells)
    output = L10N / "extracted"
    stage_summary = {}
    for stage, chunks in batches.items():
        folder = L10N / f"batches_{stage}"
        files = set()
        for index, entries in enumerate(chunks, 1):
            batch_id = f"{stage}_{index:04d}"
            files.add(f"{batch_id}.json")
            for entry in entries:
                # A repeated occurrence need not repeat identical context in a prompt.
                entry["contexts"] = list({json.dumps(x, ensure_ascii=False): x for x in entry["contexts"]}.values())
            write_json(folder / f"{batch_id}.json",
                       {"batch_id": batch_id, "stage": stage, "entries": entries})
        for old in folder.glob(f"{stage}_[0-9][0-9][0-9][0-9].json"):
            if old.name not in files:
                old.unlink()
        selected = [c for c in all_cells if c["stage"] == stage]
        stage_summary[stage] = {
            "files": len({c["file"] for c in selected}), "cells": len(selected),
            "unique_entries": sum(map(len, chunks)),
            "distinct_ru_texts": len({c["ru_text"] for c in selected}),
            "batches": len(chunks), "batch_sizes": [len(chunk) for chunk in chunks],
        }
    write_json(output / "column_audit.json", {
        "source_root": "orig_ru/merged", "binary_evidence": evidence, "files": audit,
    })
    write_json(output / "cell_map.json", {
        "indexing": "Zero-based logical record (CSV header is record 0) and column. Credits use zero-based physical line.",
        "byte_spans": "Start inclusive, end exclusive, relative to original file. CSV span includes original quotes, excludes delimiters and record terminators. Credits exclude layout prefixes.",
        "cells": all_cells,
    })
    summary = {
        "total_files": len(paths), "merged_inventory_files": sum(p.is_file() for p in SOURCE.rglob("*")),
        "csv_files": csv_count,
        "translated_files": sum(entry["status"] == "translate" for entry in audit.values()),
        "width_exception_csv_files": sum(bool(x.get("width_exceptions")) for f, x in audit.items() if f.endswith(".csv")),
        "total_translatable_cells": len(all_cells),
        "total_unique_ru_texts": len({cell["ru_text"] for cell in all_cells}),
        "total_scheduled_entries": sum(x["unique_entries"] for x in stage_summary.values()),
        "stages": stage_summary,
        "skipped_files": {file: entry["reason"] for file, entry in audit.items()
                          if entry["status"] == "do_not_translate"},
    }
    write_json(output / "extract_summary.json", summary)
    concise = {k: v for k, v in summary.items() if k not in {"stages", "skipped_files"}}
    concise["stages"] = {
        stage: {k: v for k, v in counts.items() if k != "batch_sizes"}
        for stage, counts in stage_summary.items()
    }
    print(json.dumps(concise, indent=2))


if __name__ == "__main__":
    main()
