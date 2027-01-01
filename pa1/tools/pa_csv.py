#!/usr/bin/env python3
"""
Exact CSV parser/serializer for Planet Alcatraz (Санитары подземелий).
Handles BOTH C-style \" escapes (used in 191 dialogue CSVs) AND "" escapes (used in 13 CSVs),
preserving exact original delimiters (',' vs ';') and literal \\n tokens.
"""
import os, re, json

def parse_pa_csv_line(line: str, delim: str = ","):
    """Parse a single logical CSV line supporting \" and "" inside quoted fields."""
    fields = []
    i = 0
    n = len(line)
    while True:
        if i < n and line[i] == '"':
            i += 1
            buf = []
            while i < n:
                ch = line[i]
                if ch == '\\' and i + 1 < n and line[i + 1] == '"':
                    buf.append('"')
                    i += 2
                elif ch == '"':
                    if i + 1 < n and line[i + 1] == '"':
                        buf.append('"')
                        i += 2
                    else:
                        i += 1
                        break
                else:
                    buf.append(ch)
                    i += 1
            # Consume trailing whitespace or unexpected trailing chars up to delim
            while i < n and line[i] != delim:
                i += 1
            fields.append("".join(buf))
            if i < n and line[i] == delim:
                i += 1
            else:
                break
        else:
            start = i
            while i < n and line[i] != delim:
                i += 1
            fields.append(line[start:i])
            if i < n and line[i] == delim:
                i += 1
            else:
                break
    return fields


def parse_pa_csv_text(text: str, delim: str = ","):
    """Split text into logical lines (handling rare embedded newlines inside quotes) and parse fields."""
    # Check if raw lines balance quotes; Planet Alcatraz CSVs are line-oriented,
    # except rare multi-line quoted entries.
    raw_lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    # Drop trailing empty element if file ended with newline
    if raw_lines and raw_lines[-1] == "":
        raw_lines.pop()
    rows = []
    buf = None
    for ln in raw_lines:
        if buf is not None:
            buf += "\n" + ln
        else:
            buf = ln
        # Count unescaped quotes in buf
        unesc = 0
        i = 0
        while i < len(buf):
            if buf[i] == '\\' and i + 1 < len(buf) and buf[i + 1] == '"':
                i += 2
            elif buf[i] == '"':
                unesc += 1
                i += 1
            else:
                i += 1
        if unesc % 2 == 0:
            rows.append(parse_pa_csv_line(buf, delim))
            buf = None
    if buf is not None:
        rows.append(parse_pa_csv_line(buf, delim))
    return rows


def format_pa_csv_field(val: str, delim: str = ",", force_quote: bool = False, use_bs_quote: bool = True) -> str:
    need_q = force_quote or (delim in val) or ('"' in val) or ("\n" in val) or ("\r" in val)
    if not need_q:
        return val
    if use_bs_quote:
        escaped = val.replace('"', '\\"')
    else:
        escaped = val.replace('"', '""')
    return f'"{escaped}"'


if __name__ == "__main__":
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'orig_ru', 'files')
    total = 0
    multiline_rows = 0
    bad_dialogues = 0
    dlg_all = 0
    dlg_uniq = set()
    cut_all = 0
    cut_uniq = set()
    bark_all = 0
    bark_uniq = set()

    for fn in sorted(os.listdir(root)):
        if not fn.lower().endswith(".csv") or fn.lower() == "_backup.csv":
            continue
        raw = open(os.path.join(root, fn), "rb").read().decode("cp1251")
        first = raw.splitlines()[0].strip() if raw.splitlines() else ""
        delim = ";" if (";" in first and "," not in first) else ","
        rows = parse_pa_csv_text(raw, delim)
        total += 1
        for r in rows[1:]:
            for cell in r:
                if "\n" in cell:
                    multiline_rows += 1
        if first == "STRID,TEXT":
            for r in rows[1:]:
                if len(r) != 2 and any(x.strip() for x in r):
                    bad_dialogues += 1
                elif len(r) >= 2 and r[1].strip():
                    dlg_all += 1
                    dlg_uniq.add(r[1])
        elif first == "CHAR;PHRASE;TEXT":
            for r in rows[1:]:
                if len(r) >= 3 and r[2].strip():
                    cut_all += 1
                    cut_uniq.add(r[2])
        elif fn.lower().startswith("r_"):
            hdr = rows[0]
            p_idx = [i for i, c in enumerate(hdr) if c.lower().startswith("phrase")]
            for r in rows[1:]:
                for i in p_idx:
                    if i < len(r) and r[i].strip():
                        bark_all += 1
                        bark_uniq.add(r[i])

    print(f"Parsed {total} CSVs cleanly! multiline_cells={multiline_rows}, non-2-col dialogue rows={bad_dialogues}")
    print(f"Dialogues: {dlg_all} rows -> {len(dlg_uniq)} unique strings ({100*len(dlg_uniq)/max(1,dlg_all):.1f}%)")
    print(f"Cutscenes: {cut_all} rows -> {len(cut_uniq)} unique strings ({100*len(cut_uniq)/max(1,cut_all):.1f}%)")
    print(f"Barks:     {bark_all} rows -> {len(bark_uniq)} unique strings ({100*len(bark_uniq)/max(1,bark_all):.1f}%)")
